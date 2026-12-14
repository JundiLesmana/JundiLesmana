#!/usr/bin/env python3
"""Generate a custom annual GitHub Wrapped SVG from GitHub GraphQL data."""

from __future__ import annotations

import json
import os
import sys
import urllib.request
import urllib.error
import calendar
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from html import escape
from pathlib import Path

USERNAME = os.environ.get("GITHUB_USERNAME", "JundiLesmana")
TOKEN = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
YEAR = int(os.environ.get("WRAPPED_YEAR", datetime.now(timezone.utc).year))
OUTPUT = Path(os.environ.get("OUTPUT_FILE", "github-wrapped.svg"))

API = "https://api.github.com/graphql"
RANKING_URLS = {
    "Worldwide": "https://committers.top/rank_only/worldwide.json",
    "Indonesia": "https://committers.top/rank_only/indonesia.json",
}
COLORS = {
    "bg": "#080808", "panel": "#101010", "white": "#F7F7F7",
    "muted": "#A1A1AA", "line": "#333333", "lime": "#D2FF35",
    "pink": "#FF48A9", "purple": "#C9A6FF", "orange": "#FF681D",
    "blue": "#303DFF", "green": "#22C55E",
}

QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!, $cursor: String) {
  user(login: $login) {
    name
    login
    avatarUrl
    contributionsCollection(from: $from, to: $to) {
      totalCommitContributions
      totalIssueContributions
      totalPullRequestContributions
      totalRepositoryContributions
      restrictedContributionsCount
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            contributionCount
            date
            contributionLevel
          }
        }
      }
    }
    repositories(
      first: 100,
      after: $cursor,
      ownerAffiliations: OWNER,
      isFork: false,
      orderBy: {field: UPDATED_AT, direction: DESC}
    ) {
      pageInfo { hasNextPage endCursor }
      nodes {
        stargazerCount
        languages(first: 20, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
  }
}
"""

def gql(from_date: str, to_date: str, cursor=None):
    if not TOKEN:
        raise SystemExit("Missing GH_TOKEN. Set it to a GitHub Personal Access Token.")

    payload = {
        "query": QUERY,
        "variables": {
            "login": USERNAME,
            "from": from_date,
            "to": to_date,
            "cursor": cursor,
        },
    }
    req = urllib.request.Request(
        API,
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "github-wrapped-generator",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as response:
            result = json.loads(response.read().decode())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")
        raise SystemExit(f"GitHub API HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise SystemExit(f"Could not reach GitHub API: {exc}") from exc

    if result.get("errors"):
        raise SystemExit("GitHub GraphQL error: " + json.dumps(result["errors"], indent=2))
    user = (result.get("data") or {}).get("user")
    if not user:
        raise SystemExit(f"GitHub user not found or inaccessible: {USERNAME}")
    return user

def parse_rank_data(payload, username):
    if not isinstance(payload, dict):
        raise ValueError("Leaderboard data must be a JSON object.")

    users = payload.get("user_public")
    if not isinstance(users, list) or not users or not all(isinstance(user, str) for user in users):
        raise ValueError("Leaderboard data is missing a valid user_public list.")

    rank = next(
        (index for index, user in enumerate(users, start=1) if user.casefold() == username.casefold()),
        None,
    )
    return {"rank": rank, "listed_count": len(users)}

def get_contribution_rankings():
    rankings = {}
    for region, url in RANKING_URLS.items():
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "github-wrapped-generator"},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")
            raise SystemExit(f"Leaderboard HTTP {exc.code} for {region}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise SystemExit(f"Could not reach the {region} leaderboard: {exc}") from exc
        except json.JSONDecodeError as exc:
            raise SystemExit(f"Invalid JSON from the {region} leaderboard: {exc}") from exc

        try:
            rankings[region] = parse_rank_data(payload, USERNAME)
        except ValueError as exc:
            raise SystemExit(f"Invalid {region} leaderboard data: {exc}") from exc

    return rankings

def get_data():
    start = date(YEAR, 1, 1)
    end = date(YEAR, 12, 31)
    # GraphQL accepts DateTime; UTC boundaries cover the requested calendar year.
    from_iso = f"{start.isoformat()}T00:00:00Z"
    to_iso = f"{end.isoformat()}T23:59:59Z"

    first = gql(from_iso, to_iso)
    user = first
    contribution = first["contributionsCollection"]
    weeks = contribution["contributionCalendar"]["weeks"]

    # Repositories are paginated separately; contribution data is returned on every query.
    repos = []
    page = first["repositories"]
    repos.extend(page["nodes"])
    cursor = page["pageInfo"]["endCursor"]
    while page["pageInfo"]["hasNextPage"]:
        page = gql(from_iso, to_iso, cursor)["repositories"]
        repos.extend(page["nodes"])
        cursor = page["pageInfo"]["endCursor"]

    stars = sum(repo["stargazerCount"] for repo in repos)
    language_bytes = defaultdict(int)
    language_colors = {}
    for repo in repos:
        for edge in repo["languages"]["edges"]:
            name = edge["node"]["name"]
            language_bytes[name] += edge["size"]
            language_colors[name] = edge["node"].get("color") or "#888888"

    days = []
    for week in weeks:
        for item in week["contributionDays"]:
            d = date.fromisoformat(item["date"])
            if d.year == YEAR:
                days.append({"date": d, "count": item["contributionCount"]})
    days.sort(key=lambda x: x["date"])

    counts = [x["count"] for x in days]
    total = sum(counts)
    active = sum(1 for n in counts if n > 0)

    month_totals = defaultdict(int)
    weekday_totals = defaultdict(int)
    for item in days:
        month_totals[item["date"].month] += item["count"]
        weekday_totals[item["date"].weekday()] += item["count"]

    best_month_num = max(month_totals, key=month_totals.get) if month_totals else None
    best_day_num = max(weekday_totals, key=weekday_totals.get) if weekday_totals else None

    longest = current = 0
    for item in days:
        if item["count"] > 0:
            current += 1
            longest = max(longest, current)
        else:
            current = 0

    # Current streak is counted backward from today, but only within this year's calendar.
    today = min(date.today(), end)
    day_map = {x["date"]: x["count"] for x in days}
    current_streak = 0
    cursor_day = today
    while cursor_day >= start and day_map.get(cursor_day, 0) > 0:
        current_streak += 1
        cursor_day -= timedelta(days=1)

    languages = sorted(language_bytes.items(), key=lambda x: x[1], reverse=True)
    lang_total = sum(language_bytes.values())

    return {
        "name": user.get("name") or user["login"],
        "login": user["login"],
        "avatar": user["avatarUrl"],
        "commits": contribution["totalCommitContributions"],
        "contributions": total,
        "active_days": active,
        "stars": stars,
        "best_month": calendar.month_name[best_month_num] if best_month_num else "—",
        "best_day": calendar.day_name[best_day_num] if best_day_num is not None else "—",
        "longest_streak": longest,
        "current_streak": current_streak,
        "days": days,
        "languages": languages,
        "language_colors": language_colors,
        "language_total": lang_total,
        "repos": len(repos),
        "weeks": weeks,
        "rankings": get_contribution_rankings(),
    }

def power_level(data):
    # Transparent, deliberately simple classification based on annual contributions.
    n = data["contributions"]
    if n >= 2000:
        return "Elite Class"
    if n >= 1000:
        return "Advanced"
    if n >= 500:
        return "Dedicated"
    if n >= 100:
        return "Rising"
    return "Getting Started"

def svg_text(x, y, value, size=20, color=None, weight=400, anchor="start", family="Arial, sans-serif"):
    return (
        f'<text x="{x}" y="{y}" fill="{color or COLORS["white"]}" '
        f'font-size="{size}" font-weight="{weight}" text-anchor="{anchor}" '
        f'font-family="{family}">{escape(str(value))}</text>'
    )

def rect(x, y, w, h, fill, rx=18, stroke=None, sw=1):
    extra = f' stroke="{stroke}" stroke-width="{sw}"' if stroke else ""
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}"{extra}/>'

def generate_svg(data):
    W, H = 1000, 1540
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
        f'<rect width="{W}" height="{H}" fill="{COLORS["bg"]}"/>',
        '<defs><clipPath id="avatarClip"><rect x="42" y="42" width="150" height="150" rx="28"/></clipPath></defs>',
    ]

    # Header
    out.append(f'<image href="{escape(data["avatar"])}" x="42" y="42" width="150" height="150" clip-path="url(#avatarClip)" preserveAspectRatio="xMidYMid slice"/>')
    out.append(svg_text(225, 112, f'My {YEAR}', 76, COLORS["white"], 800))
    out.append(svg_text(228, 158, f'@{data["login"]}', 27, COLORS["white"], 600))
    out.append(rect(535, 128, 170, 42, "#F5F5F5", 21))
    out.append(svg_text(620, 157, "GITHUB WRAPPED", 16, "#080808", 700, "middle"))
    out.append(svg_text(42, 235, data["name"], 21, COLORS["muted"], 600))

    # Main cards
    out.append(rect(40, 270, 555, 340, COLORS["lime"], 34))
    out.append(svg_text(76, 326, "COMMITS", 24, "#080808", 700))
    out.append(svg_text(76, 468, f'{data["commits"]:,}', 105, "#080808", 800))
    # Twelve monthly bars
    monthly = defaultdict(int)
    for item in data["days"]:
        monthly[item["date"].month] += item["count"]
    max_month = max(monthly.values(), default=1)
    for month in range(1, 13):
        x = 78 + (month - 1) * 39
        bar_h = max(8, int(92 * monthly[month] / max_month))
        fill = "#080808" if calendar.month_name[month] == data["best_month"] else "#87A51D"
        out.append(rect(x, 568 - bar_h, 28, bar_h, fill, 7))

    out.append(rect(620, 270, 340, 340, COLORS["pink"], 34))
    out.append(svg_text(660, 326, "STREAK", 24, "#080808", 700))
    out.append(svg_text(660, 470, str(data["longest_streak"]), 112, "#080808", 800))
    out.append(svg_text(662, 518, "days in a row", 28, "#080808", 700))
    out.append(svg_text(662, 570, f'Current: {data["current_streak"]} days', 19, "#080808", 500))

    # Small cards
    cards = [
        (40, 640, 285, 245, COLORS["purple"], "BEST MONTH", data["best_month"]),
        (345, 640, 285, 245, COLORS["orange"], "BEST DAY", data["best_day"][:3]),
        (650, 640, 310, 245, COLORS["blue"], "STARS", f'{data["stars"]:,}'),
    ]
    for x, y, w, h, color, label, value in cards:
        out.append(rect(x, y, w, h, color, 32))
        out.append(svg_text(x+34, y+58, label, 22, "#080808" if color != COLORS["blue"] else "#FFFFFF", 700))
        out.append(svg_text(x+34, y+190, value, 52, "#080808" if color != COLORS["blue"] else "#FFFFFF", 800))

    # Language distribution
    out.append(svg_text(48, 965, "LANGUAGES", 24, COLORS["white"], 700))
    top_langs = data["languages"][:5]
    x0, y0, bar_w, bar_h = 48, 1000, 904, 30
    out.append(rect(x0, y0, bar_w, bar_h, "#202020", 14))
    cursor_x = x0
    palette = [COLORS["lime"], COLORS["pink"], COLORS["purple"], COLORS["orange"], COLORS["blue"], "#22C55E", "#38BDF8"]
    for i, (name, size) in enumerate(top_langs):
        width = bar_w * size / data["language_total"] if data["language_total"] else 0
        if width > 0:
            out.append(rect(cursor_x, y0, width, bar_h, palette[i % len(palette)], 0))
            cursor_x += width
    for i, (name, size) in enumerate(top_langs):
        pct = 100 * size / data["language_total"] if data["language_total"] else 0
        col = i % 3
        row = i // 3
        x = 55 + col * 310
        y = 1078 + row * 45
        out.append(f'<circle cx="{x+8}" cy="{y-7}" r="8" fill="{palette[i % len(palette)]}"/>')
        out.append(svg_text(x+27, y, f"{name}  {pct:.1f}%", 19, COLORS["white"], 500))

    # Contribution calendar
    out.append(svg_text(48, 1205, "CONTRIBUTION ACTIVITY", 24, COLORS["white"], 700))
    # Fixed 53 x 7 grid; date-indexed to preserve weekdays.
    day_map = {x["date"]: x["count"] for x in data["days"]}
    jan1 = date(YEAR, 1, 1)
    grid_start = jan1 - timedelta(days=(jan1.weekday() + 1) % 7)  # Sunday
    max_count = max(day_map.values(), default=1)
    for week in range(53):
        for dow in range(7):
            d = grid_start + timedelta(days=week*7+dow)
            if d.year != YEAR:
                continue
            count = day_map.get(d, 0)
            if count == 0:
                fill = "#172019"
            elif count <= max(1, max_count * 0.25):
                fill = "#14532D"
            elif count <= max(2, max_count * 0.5):
                fill = "#16803D"
            elif count <= max(3, max_count * 0.75):
                fill = "#22C55E"
            else:
                fill = "#86EFAC"
            x = 48 + week * 17
            y = 1225 + dow * 17
            out.append(rect(x, y, 12, 12, fill, 3))

    # Power level panel
    out.append(rect(40, 1370, 920, 82, "none", 24, COLORS["white"], 2))
    out.append(svg_text(76, 1422, "POWER LEVEL", 23, COLORS["white"], 700))
    out.append(svg_text(920, 1425, power_level(data), 38, COLORS["white"], 800, "end"))
    for index, region in enumerate(("Worldwide", "Indonesia")):
        ranking = data["rankings"][region]
        result = (
            f'#{ranking["rank"]} of {ranking["listed_count"]} listed'
            if ranking["rank"] is not None
            else f'Not ranked among {ranking["listed_count"]} listed'
        )
        out.append(svg_text(
            48,
            1480 + index * 20,
            f'{region.upper()} PUBLIC CONTRIBUTION RANK (LAST 12 MONTHS): {result}',
            13,
            COLORS["muted"],
            500,
        ))
    out.append(svg_text(48, 1525, f'github.com/{data["login"]}', 15, COLORS["muted"], 500))
    out.append(svg_text(952, 1525, "POWERED BY GITHUB", 15, COLORS["muted"], 700, "end"))
    out.append("</svg>")
    return "\n".join(out)

def main():
    data = get_data()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(generate_svg(data), encoding="utf-8")
    print(f"Generated {OUTPUT} for {USERNAME} ({YEAR})")
    print(json.dumps({
        "commits": data["commits"],
        "contributions": data["contributions"],
        "stars": data["stars"],
        "longest_streak": data["longest_streak"],
        "best_month": data["best_month"],
        "best_day": data["best_day"],
        "rankings": data["rankings"],
    }, indent=2))

if __name__ == "__main__":
    main()
