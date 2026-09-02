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
        self.assertIn(b"DB Validation Agent", response.data)
        self.assertIn(b"Available Tables", response.data)
        self.assertIn(b"Search tables", response.data)
        self.assertIn(b"Query Check", response.data)
        self.assertIn(b"Re-validate", response.data)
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

    @patch("src.web.handle_health_check")
    def test_chat_endpoint_returns_multiple_report_links(self, mock_handle_health_check):
        mock_handle_health_check.return_value = {
            "region": "63016,63017",
            "regions": ["63016", "63017"],
            "total": 2,
            "healthy": 2,
            "unhealthy": 0,
            "unreachable": 0,
            "auto_fix": False,
            "report_paths": ["reports/region_63016_report.html", "reports/region_63017_report.html"],
            "machines": ["198.18.1.1", "198.18.1.2"],
            "unhealthy_machines": [],
        }

        response = self.client.post("/api/chat", json={"command": "/sanity 63016,63017"})

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertIn("Region 63016, 63017 sanity check complete.", payload["response"])
        self.assertEqual(payload["report_urls"], ["/reports/region_63016_report.html", "/reports/region_63017_report.html"])
        self.assertEqual(payload["machines"], ["198.18.1.1", "198.18.1.2"])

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

    @patch("src.web.describe_tables")
    def test_db_schema_endpoint_returns_dynamic_schema(self, mock_describe_tables):
        mock_describe_tables.return_value = [
            {
                "table": "ghost_mdc_domain_hits",
                "columns": [{"name": "original_host", "label": "Original Host", "input_type": "text"}],
                "primary_keys": [],
            }
        ]

        response = self.client.post("/api/db/schema", json={"tables": "ghost_mdc_domain_hits"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["schemas"][0]["table"], "ghost_mdc_domain_hits")
        mock_describe_tables.assert_called_once_with("ghost_mdc_domain_hits")

    @patch("src.web.describe_database_tables")
    def test_db_schema_endpoint_uses_posted_mysql_connection(self, mock_describe_database_tables):
        connection = {"name": "EDB1", "type": "MySQL", "host": "198.18.69.10", "database": "threads"}
        mock_describe_database_tables.return_value = [
            {
                "table": "test_affinity",
                "table_exists": True,
                "columns": [{"name": "id", "label": "Id", "input_type": "number"}],
                "primary_keys": [],
            }
        ]

        response = self.client.post("/api/db/schema", json={"tables": "test_affinity", "connection": connection})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["schemas"][0]["table"], "test_affinity")
        mock_describe_database_tables.assert_called_once_with(connection, "test_affinity")

    @patch("src.web.list_tables")
    def test_db_tables_endpoint_returns_available_tables(self, mock_list_tables):
        mock_list_tables.return_value = ["ghost_mdc_domain_hits", "machine_info_v2", "test_affinity"]

        response = self.client.get("/api/db/tables")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["tables"], ["ghost_mdc_domain_hits", "machine_info_v2", "test_affinity"])
        mock_list_tables.assert_called_once_with()

    @patch("src.web.list_database_tables")
    def test_db_tables_endpoint_uses_posted_mysql_connection(self, mock_list_database_tables):
        connection = {"name": "EDB", "type": "MySQL", "host": "198.18.69.10", "database": "threads"}
        mock_list_database_tables.return_value = ["jobs", "threads"]

        response = self.client.post("/api/db/tables", json={"connection": connection})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["tables"], ["jobs", "threads"])
        mock_list_database_tables.assert_called_once_with(connection)

    @patch("src.web.validate_tables")
    def test_db_validate_endpoint_returns_results(self, mock_validate_tables):
        mock_validate_tables.return_value = [
            {
                "table": "ghost_mdc_domain_hits",
                "generated_sql": "SELECT * FROM `ghost_mdc_domain_hits` WHERE `original_host`='www.test.com';",
                "rows": [{"original_host": "www.test.com", "served_count": "14"}],
                "result_columns": ["original_host", "served_count"],
                "expected_values": {"original_host": "www.test.com", "served_count": "15"},
                "comparison": [
                    {"field": "original_host", "label": "Original Host", "expected": "www.test.com", "actual": "www.test.com", "passed": True},
                    {"field": "served_count", "label": "Served Count", "expected": "15", "actual": "14", "passed": False},
                ],
                "row_count": 1,
                "execution_ms": 3.4,
                "passed": False,
            }
        ]
        request_payload = {
            "validations": [
                {
                    "table": "ghost_mdc_domain_hits",
                    "values": {"original_host": "www.test.com", "served_count": "15"},
                }
            ]
        }

        response = self.client.post("/api/db/validate", json=request_payload)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.get_json()["results"][0]["passed"])
        mock_validate_tables.assert_called_once_with(request_payload["validations"])

    @patch("src.web.validate_database_tables")
    def test_db_validate_endpoint_uses_posted_mysql_connection(self, mock_validate_database_tables):
        connection = {"name": "estestDB", "type": "MySQL", "host": "198.18.69.10", "database": "threads"}
        request_payload = {"validations": [{"table": "test_affinity", "values": {"id": "1"}}], "connection": connection}
        mock_validate_database_tables.return_value = [{"table": "test_affinity", "passed": True, "rows": [{"id": 1}], "result_columns": ["id"], "row_count": 1, "execution_ms": 1}]

        response = self.client.post("/api/db/validate", json=request_payload)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["results"][0]["passed"])
        mock_validate_database_tables.assert_called_once_with(connection, request_payload["validations"])

    @patch("src.web.query_tables")
    def test_db_query_endpoint_returns_results(self, mock_query_tables):
        mock_query_tables.return_value = [
            {
                "mode": "query",
                "table": "machine_info_v2",
                "generated_sql": "select * from machine_info_v2 where machineip=198.18.56.34 limit 25",
                "rows": [{"machineip": "198.18.56.34"}],
                "result_columns": ["machineip"],
                "filter_values": {"machineip": "198.18.56.34"},
                "row_count": 1,
                "execution_ms": 4.1,
            }
        ]
        request_payload = {
            "queries": [
                {
                    "table": "machine_info_v2",
                    "values": {"machineip": "198.18.56.34"},
                }
            ]
        }

        response = self.client.post("/api/db/query", json=request_payload)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["results"][0]["mode"], "query")
        mock_query_tables.assert_called_once_with(request_payload["queries"])

    @patch("src.web.query_database_tables")
    def test_db_query_endpoint_uses_posted_mysql_connection(self, mock_query_database_tables):
        connection = {"name": "estestDB", "type": "MySQL", "host": "198.18.69.10", "database": "threads"}
        request_payload = {"queries": [{"table": "test_affinity", "values": {"ghost_version": "22.6.1"}}], "connection": connection}
        mock_query_database_tables.return_value = [{"mode": "query", "table": "test_affinity", "rows": [], "result_columns": [], "row_count": 0, "execution_ms": 1}]

        response = self.client.post("/api/db/query", json=request_payload)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["results"][0]["table"], "test_affinity")
        mock_query_database_tables.assert_called_once_with(connection, request_payload["queries"])

    @patch("src.web.preview_table")
    def test_db_preview_endpoint_returns_table_preview(self, mock_preview_table):
        mock_preview_table.return_value = {"table": "machine_info_v2", "stats": {"columns": 2}, "preview": {"rows": []}}

        response = self.client.post("/api/db/preview", json={"table": "machine_info_v2"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["table"], "machine_info_v2")
        mock_preview_table.assert_called_once_with("machine_info_v2")

    @patch("src.web.preview_database_table")
    def test_db_preview_endpoint_uses_posted_mysql_connection(self, mock_preview_database_table):
        connection = {"name": "EDB1", "type": "MySQL", "host": "198.18.69.10", "database": "threads"}
        mock_preview_database_table.return_value = {"table": "test_affinity", "stats": {"columns": 1}, "preview": {"rows": []}}

        response = self.client.post("/api/db/preview", json={"table": "test_affinity", "connection": connection})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["table"], "test_affinity")
        mock_preview_database_table.assert_called_once_with(connection, "test_affinity")

    @patch("src.web.generate_ai_query")
    def test_db_ai_query_endpoint_returns_generated_sql(self, mock_generate_ai_query):
        mock_generate_ai_query.return_value = {"table": "process_rolls_v3", "generated_sql": "select * from process_rolls_v3 limit 25"}

        response = self.client.post("/api/db/ai-query", json={"table": "process_rolls_v3", "question": "show failed"})

        self.assertEqual(response.status_code, 200)
        self.assertIn("generated_sql", response.get_json())
        mock_generate_ai_query.assert_called_once_with("show failed", "process_rolls_v3")

    @patch("src.web.run_select_sql")
    def test_db_run_sql_endpoint_returns_results(self, mock_run_select_sql):
        mock_run_select_sql.return_value = {"mode": "sql", "row_count": 1, "rows": [{"id": "1"}], "result_columns": ["id"]}

        response = self.client.post("/api/db/run-sql", json={"sql": "select * from machine_info_v2 limit 1"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["mode"], "sql")
        mock_run_select_sql.assert_called_once_with("select * from machine_info_v2 limit 1")

    @patch("src.web.test_database_connection")
    def test_db_connection_test_endpoint_returns_status(self, mock_test_database_connection):
        response = self.client.post("/api/db/connection/test", json={"name": "QA Database", "type": "Akamai Query2"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "connected")
        mock_test_database_connection.assert_called_once_with({"name": "QA Database", "type": "Akamai Query2"})

    @patch("src.web.test_database_connection")
    def test_db_connection_test_endpoint_tests_mysql_connection(self, mock_test_database_connection):
        payload = {"name": "estest_db", "type": "MySQL", "host": "198.18.69.10", "port": "3306", "username": "root", "password": "secret", "database": "threads"}

        response = self.client.post("/api/db/connection/test", json=payload)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "connected")
        mock_test_database_connection.assert_called_once_with(payload)

    def test_db_connection_test_endpoint_rejects_unsupported_connection(self):
        response = self.client.post("/api/db/connection/test", json={"name": "oracle_db", "type": "Oracle"})

        self.assertEqual(response.status_code, 400)
        payload = response.get_json()
        self.assertEqual(payload["status"], "disconnected")
        self.assertIn("Only Akamai Query2, MySQL, and PostgreSQL", payload["message"])

    @patch("src.web.test_database_connection", side_effect=Exception("access denied"))
    def test_db_connection_test_endpoint_returns_real_connection_error(self, mock_test_database_connection):
        response = self.client.post("/api/db/connection/test", json={"name": "estest_db", "type": "MySQL"})

        self.assertEqual(response.status_code, 400)
        payload = response.get_json()
        self.assertEqual(payload["status"], "disconnected")
        self.assertIn("access denied", payload["message"])
        mock_test_database_connection.assert_called_once_with({"name": "estest_db", "type": "MySQL"})

    def test_db_export_endpoint_returns_html_report(self):
        response = self.client.post(
            "/api/db/export",
            json={
                "results": [
                    {
                        "table": "ghost_mdc_domain_hits",
                        "passed": True,
                        "generated_sql": "SELECT * FROM `ghost_mdc_domain_hits`;",
                        "comparison": [],
                    }
                ]
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "text/html")
        self.assertIn(b"DB Validation Report", response.data)


if __name__ == "__main__":
    unittest.main()