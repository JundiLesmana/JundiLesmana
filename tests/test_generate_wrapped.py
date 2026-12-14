import unittest

from scripts.generate_wrapped import generate_svg, parse_rank_data


class ParseRankDataTests(unittest.TestCase):
    def test_returns_case_insensitive_rank(self):
        result = parse_rank_data({"user_public": ["alice", "JundiLesmana"]}, "jundilesmana")

        self.assertEqual(result, {"rank": 2, "listed_count": 2})

    def test_returns_no_rank_when_user_is_not_listed(self):
        result = parse_rank_data({"user_public": ["alice"]}, "JundiLesmana")

        self.assertEqual(result, {"rank": None, "listed_count": 1})

    def test_rejects_missing_or_invalid_user_list(self):
        with self.assertRaises(ValueError):
            parse_rank_data({"user_public": ["alice", None]}, "JundiLesmana")

    def test_svg_labels_rank_as_a_limited_worldwide_list(self):
        data = {
            "avatar": "https://example.com/avatar.png",
            "login": "JundiLesmana",
            "name": "Jundi",
            "commits": 12,
            "contributions": 12,
            "days": [],
            "best_month": "March",
            "best_day": "Monday",
            "stars": 0,
            "longest_streak": 1,
            "current_streak": 1,
            "languages": [],
            "language_total": 0,
            "rankings": {
                "Worldwide": {"rank": 2, "listed_count": 256},
                "Indonesia": {"rank": None, "listed_count": 256},
            },
        }

        svg = generate_svg(data)

        self.assertIn(
            "WORLDWIDE PUBLIC CONTRIBUTION RANK (LAST 12 MONTHS): #2 of 256 listed",
            svg,
        )
        self.assertIn(
            "INDONESIA PUBLIC CONTRIBUTION RANK (LAST 12 MONTHS): "
            "Not ranked among 256 listed",
            svg,
        )


if __name__ == "__main__":
    unittest.main()
