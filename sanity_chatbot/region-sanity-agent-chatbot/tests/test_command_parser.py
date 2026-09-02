import unittest

from src.utils.command_parser import parse_command


class TestCommandParser(unittest.TestCase):
    def test_parse_valid_command(self):
        self.assertEqual(
            parse_command("health check 63016"),
            {"action": "health_check", "region": "63016", "regions": ["63016"], "no_fix": True, "parallel": None},
        )

    def test_parse_sanity_command_with_fix(self):
        self.assertEqual(
            parse_command("sanity 63016 --fix --parallel 20"),
            {"action": "health_check", "region": "63016", "regions": ["63016"], "no_fix": False, "parallel": 20},
        )

    def test_parse_slash_command(self):
        self.assertEqual(
            parse_command("/sanity 63016 --no-fix"),
            {"action": "health_check", "region": "63016", "regions": ["63016"], "no_fix": True, "parallel": None},
        )

    def test_parse_command_with_extra_spaces(self):
        self.assertEqual(
            parse_command("   health check   63016   "),
            {"action": "health_check", "region": "63016", "regions": ["63016"], "no_fix": True, "parallel": None},
        )

    def test_parse_comma_separated_regions(self):
        self.assertEqual(
            parse_command("/sanity 63016,63017 --no-fix"),
            {"action": "health_check", "region": "63016", "regions": ["63016", "63017"], "no_fix": True, "parallel": None},
        )

    def test_parse_space_separated_regions(self):
        self.assertEqual(
            parse_command("/sanity 63016 63017 --parallel 4"),
            {"action": "health_check", "region": "63016", "regions": ["63016", "63017"], "no_fix": True, "parallel": 4},
        )

    def test_parse_invalid_command(self):
        self.assertIn("Invalid command", parse_command("invalid command")["error"])

    def test_parse_command_without_region(self):
        self.assertEqual(parse_command("health check"), {"error": "Region number is required"})

    def test_rejects_non_numeric_region(self):
        self.assertEqual(parse_command("sanity abc"), {"error": "Region number must be numeric"})

    def test_rejects_unsupported_flag(self):
        self.assertEqual(
            parse_command("sanity 63016 --user root"),
            {"error": "Unsupported flag or argument: --user"},
        )


if __name__ == "__main__":
    unittest.main()
