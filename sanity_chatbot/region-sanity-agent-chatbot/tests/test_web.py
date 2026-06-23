import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from src.web import app


class TestWebApp(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self.client = app.test_client()

    def test_index_loads(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Region Sanity Agent", response.data)
        self.assertIn(b"Getting all IPs/machines available", response.data)

    @patch("src.web.handle_health_check")
    def test_chat_endpoint_returns_report_link(self, mock_handle_health_check):
        mock_handle_health_check.return_value = {
            "region": "63016",
            "total": 1,
            "healthy": 1,
            "unhealthy": 0,
            "unreachable": 0,
            "auto_fix": False,
            "report_path": "reports/region_63016_report.html",
            "machines": ["198.18.1.1"],
            "unhealthy_machines": [],
        }

        response = self.client.post("/api/chat", json={"command": "/sanity 63016"})

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertIn("Region 63016 sanity check complete.", payload["response"])
        self.assertEqual(payload["report_url"], "/reports/region_63016_report.html")
        self.assertEqual(payload["machines"], ["198.18.1.1"])
        mock_handle_health_check.assert_called_once()

    def test_chat_endpoint_returns_generic_invalid_command(self):
        response = self.client.post("/api/chat", json={"command": "/sanity aba"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json()["response"],
            "I could not understand that command. Use /sanity <region> or /health check <region>.",
        )

    def test_help_endpoint_response(self):
        response = self.client.post("/api/chat", json={"command": "/help"})

        self.assertEqual(response.status_code, 200)
        self.assertIn("/sanity <region>", response.get_json()["response"])

    def test_reports_endpoint_lists_clickable_reports(self):
        with TemporaryDirectory() as temp_dir:
            reports_dir = Path(temp_dir)
            older_report = reports_dir / "region_11111_report.html"
            newer_report = reports_dir / "region_22222_report.html"
            older_report.write_text("older", encoding="utf-8")
            newer_report.write_text("newer", encoding="utf-8")

            with patch("src.web.REPORTS_DIR", reports_dir):
                response = self.client.get("/api/reports")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json()["reports"],
            [
                {"name": "region_22222_report.html", "url": "/reports/region_22222_report.html"},
                {"name": "region_11111_report.html", "url": "/reports/region_11111_report.html"},
            ],
        )


if __name__ == "__main__":
    unittest.main()