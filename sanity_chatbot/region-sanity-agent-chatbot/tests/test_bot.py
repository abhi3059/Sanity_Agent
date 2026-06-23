import unittest
from unittest.mock import patch

from src.bot import process_command


class TestBot(unittest.TestCase):
    @patch("src.bot.handle_health_check")
    def test_health_check_command(self, mock_handle_health_check):
        mock_handle_health_check.return_value = {
            "region": "63016",
            "total": 1,
            "healthy": 1,
            "unhealthy": 0,
            "unreachable": 0,
            "auto_fix": False,
            "report_path": "reports/region_63016_report.html",
            "unhealthy_machines": [],
        }

        response = process_command("health check 63016")

        self.assertIn("Healthy: 1", response)
        mock_handle_health_check.assert_called_once()

    def test_invalid_command(self):
        response = process_command("invalid command")
        self.assertIn("Invalid command", response)

    @patch("src.bot.handle_health_check")
    def test_slash_health_check_command(self, mock_handle_health_check):
        mock_handle_health_check.return_value = {
            "region": "63016",
            "total": 1,
            "healthy": 1,
            "unhealthy": 0,
            "unreachable": 0,
            "auto_fix": False,
            "report_path": "reports/region_63016_report.html",
            "unhealthy_machines": [],
        }

        response = process_command("/sanity 63016")

        self.assertIn("Region 63016 sanity check complete.", response)

    def test_multiple_region_check_is_rejected(self):
        response = process_command("health check 63016 63017")
        self.assertEqual(response, "Unsupported flag or argument: 63017")

    def test_no_command(self):
        response = process_command("")
        self.assertEqual(response, "No command provided.")


if __name__ == "__main__":
    unittest.main()
