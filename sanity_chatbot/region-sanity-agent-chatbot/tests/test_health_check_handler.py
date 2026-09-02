import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from src.handlers.health_check_handler import build_sanity_command, format_health_response, handle_health_check, parse_report


class TestHealthCheckHandler(unittest.TestCase):
    def test_build_sanity_command_defaults_to_no_fix(self):
        command = build_sanity_command(
            {"action": "health_check", "region": "63016", "no_fix": True, "parallel": None}
        )

        self.assertEqual(command[-3:], ["63016", "--html", "--no-fix"])

    def test_build_sanity_command_with_fix_and_parallel(self):
        command = build_sanity_command(
            {"action": "health_check", "region": "63016", "no_fix": False, "parallel": 20}
        )

        self.assertEqual(command[-4:], ["63016", "--html", "--parallel", "20"])
        self.assertNotIn("--no-fix", command)

    def test_build_sanity_command_with_multiple_regions(self):
        command = build_sanity_command(
            {"action": "health_check", "region": "63016", "regions": ["63016", "63017"], "no_fix": True, "parallel": None}
        )

        self.assertEqual(command[-4:], ["63016", "63017", "--html", "--no-fix"])

    def test_handle_health_check_uses_runner_and_parses_stdout(self):
        calls = []

        def fake_runner(command, cwd, capture_output, text, timeout):
            calls.append(
                {
                    "command": command,
                    "cwd": cwd,
                    "capture_output": capture_output,
                    "text": text,
                    "timeout": timeout,
                }
            )
            return subprocess.CompletedProcess(
                command,
                1,
                stdout="""
REGION 999999 -- SUMMARY
Total machines   : 2
Healthy          : 1
Unhealthy        : 1
Unreachable      : 0
""",
                stderr="",
            )

        response = handle_health_check(
            {"action": "health_check", "region": "999999", "no_fix": True, "parallel": None},
            runner=fake_runner,
        )

        self.assertEqual(response["total"], 2)
        self.assertEqual(response["healthy"], 1)
        self.assertEqual(response["unhealthy"], 1)
        self.assertEqual(response["unreachable"], 0)
        self.assertEqual(response["exit_code"], 1)
        self.assertIn("--no-fix", calls[0]["command"])

    def test_parse_report_includes_machine_list(self):
        html = """
        <div class="num">2</div><div class="num">1</div><div class="num">1</div><div class="num">0</div>
        <span class="hostname">198.18.1.1</span><span class="badge">healthy</span>
        <span class="hostname">198.18.1.2</span><span class="badge">unhealthy</span>
        """

        with TemporaryDirectory() as temp_dir:
            report_path = Path(temp_dir) / "region_63016_report.html"
            report_path.write_text(html, encoding="utf-8")

            report = parse_report(report_path)

        self.assertEqual(report["machines"], ["198.18.1.1", "198.18.1.2"])
        self.assertEqual(report["unhealthy_machines"], [{"host": "198.18.1.2", "services": [], "status": "unhealthy"}])

    def test_format_health_response_lists_unhealthy_services(self):
        response = format_health_response(
            {
                "region": "63016",
                "total": 1,
                "healthy": 0,
                "unhealthy": 1,
                "unreachable": 0,
                "auto_fix": False,
                "report_path": "reports/region_63016_report.html",
                "unhealthy_machines": [
                    {
                        "host": "198.18.1.1",
                        "services": [
                            {
                                "service": "mdtagent",
                                "state": "Not running",
                                "reason": "stop reason: 123",
                            }
                        ],
                    }
                ],
            }
        )

        self.assertIn("Region 63016 sanity check complete.", response)
        self.assertIn("198.18.1.1: mdtagent not running", response)
        self.assertIn("Report: reports/region_63016_report.html", response)

    def test_format_health_response_lists_multiple_reports(self):
        response = format_health_response(
            {
                "region": "63016,63017",
                "regions": ["63016", "63017"],
                "total": 2,
                "healthy": 2,
                "unhealthy": 0,
                "unreachable": 0,
                "auto_fix": False,
                "report_paths": ["reports/region_63016_report.html", "reports/region_63017_report.html"],
                "unhealthy_machines": [],
            }
        )

        self.assertIn("Region 63016, 63017 sanity check complete.", response)
        self.assertIn("Reports:\n- reports/region_63016_report.html\n- reports/region_63017_report.html", response)

    def test_handle_health_check_rejects_unparsed_command(self):
        response = handle_health_check("health_check 63016")
        self.assertIn("error", response)


if __name__ == "__main__":
    unittest.main()
