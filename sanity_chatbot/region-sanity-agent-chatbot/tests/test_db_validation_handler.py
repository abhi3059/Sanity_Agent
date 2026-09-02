import unittest

from src.handlers.db_validation_handler import build_query_host_command, build_sql2_command, describe_tables, generate_ai_query, list_tables, parse_sql2_output, query_table, run_select_sql, validate_table


CSV_SCHEMA_OUTPUT = """
1.0
GHOST
original_host,served_count,denied_count,ttl_remaining
string,int,int,int
Original host,Served count,Denied count,TTL remaining
"""

SELECT_OUTPUT = """
original_host|served_count|denied_count|ttl_remaining
string?|int?|int?|int?
www.test.com|14|0|88
"""

PROCESS_ROLLS_OUTPUT = """
machineip|service|exit_code|rolls_ten_min|rolls_one_hour|rolls_one_day|last_roll|in_longsleep
ip?|string?|int?|int?|int?|int?|time?|int?
198.18.56.34|ghost|256|0|0|0|1661961726|-1
"""

SHOW_TABLES_OUTPUT = """
ghost_mdc_domain_hits
machine_info_v2
process_rolls_v3
test_affinity
"""


class TestDBValidationHandler(unittest.TestCase):
    def setUp(self):
        self.queries = []
        self.commands = []

    def sql_runner(self, query):
        self.queries.append(query)
        if "process_rolls_v3" in query:
            return PROCESS_ROLLS_OUTPUT
        return SELECT_OUTPUT

    def shell_runner(self, command):
        self.commands.append(command)
        if "/a/etc/query2" in command:
            return SHOW_TABLES_OUTPUT
        if "process_rolls_v3.csv" in command:
            return ""
        return CSV_SCHEMA_OUTPUT

    def test_parse_sql2_output_handles_pipe_tables(self):
        rows = parse_sql2_output(
            """
Field | Type | Null | Key | Default | Extra
------+------|------|-----|---------|------
id | int | NO | PRI | NULL | auto_increment
"""
        )

        self.assertEqual(rows[0]["Field"], "id")
        self.assertEqual(rows[0]["Key"], "PRI")

    def test_build_sql2_command_runs_on_query_host(self):
        command = build_sql2_command("select * from machine_info_v2 where physregion=63106")

        self.assertEqual(command[0], "ssh")
        self.assertIn("root@198.18.108.133", command)
        self.assertIn("/a/bin/sql2 --delimiter='|' -q agg-mega.shared.qa.akamai.com", command[-1])
        self.assertIn("select * from machine_info_v2 where physregion=63106", command[-1])

    def test_build_query_host_command_runs_on_query_host(self):
        command = build_query_host_command("find /usr/local/akamai/work/ghost_csvs -name '*.csv'")

        self.assertEqual(command[0], "ssh")
        self.assertIn("root@198.18.108.133", command)

    def test_list_tables_uses_remote_csv_directory(self):
        tables = list_tables(self.shell_runner)

        self.assertEqual(tables, ["ghost_mdc_domain_hits", "machine_info_v2", "process_rolls_v3", "test_affinity"])
        self.assertIn("/usr/local/akamai/work/ghost_csvs", self.commands[0])
        self.assertIn("/a/etc/query2", self.commands[0])

    def test_describe_tables_generates_schema_and_table_exists_flag(self):
        schemas = describe_tables("ghost_mdc_domain_hits,test_affinity", self.sql_runner, self.shell_runner)

        self.assertEqual([schema["table"] for schema in schemas], ["ghost_mdc_domain_hits", "test_affinity"])
        self.assertTrue(schemas[0]["table_exists"])
        self.assertEqual(schemas[0]["columns"][0]["label"], "Original Host")
        self.assertEqual(schemas[0]["columns"][1]["input_type"], "number")
        self.assertIn("ghost_mdc_domain_hits.csv", self.commands[0])

    def test_describe_table_falls_back_to_query_sample_for_query2_schema_table(self):
        schemas = describe_tables("process_rolls_v3", self.sql_runner, self.shell_runner)

        self.assertTrue(schemas[0]["table_exists"])
        self.assertEqual(schemas[0]["schema_source"], "query_sample")
        self.assertEqual([column["name"] for column in schemas[0]["columns"][:3]], ["machineip", "service", "exit_code"])
        self.assertEqual(schemas[0]["columns"][2]["input_type"], "number")
        self.assertEqual(self.queries[0], "select * from process_rolls_v3 limit 5")

    def test_validate_table_uses_sql2_select_and_ignores_blank_fields(self):
        result = validate_table(
            {
                "table": "ghost_mdc_domain_hits",
                "values": {
                    "original_host": "www.test.com",
                    "served_count": "15",
                    "denied_count": "0",
                    "ttl_remaining": "",
                },
            },
            self.sql_runner,
            self.shell_runner,
        )

        self.assertEqual(self.queries[-1], "select * from ghost_mdc_domain_hits where original_host='www.test.com'")
        self.assertNotIn("ttl_remaining", result["expected_values"])
        self.assertFalse(result["passed"])
        self.assertEqual(result["comparison"][1]["field"], "served_count")
        self.assertEqual(result["comparison"][1]["actual"], "14")

    def test_validate_query2_ip_column_without_string_quotes(self):
        result = validate_table(
            {
                "table": "process_rolls_v3",
                "values": {
                    "machineip": "198.18.56.34",
                    "service": "ghost",
                    "exit_code": "256",
                },
            },
            self.sql_runner,
            self.shell_runner,
        )

        self.assertEqual(
            self.queries[-1],
            "select * from process_rolls_v3 where machineip=198.18.56.34 and service='ghost' and exit_code=256",
        )
        self.assertTrue(result["passed"])

    def test_query_check_uses_entered_fields_as_filters(self):
        result = query_table(
            {
                "table": "process_rolls_v3",
                "values": {
                    "machineip": "198.18.56.34",
                    "service": "ghost",
                    "exit_code": "256",
                },
            },
            self.sql_runner,
            self.shell_runner,
        )

        self.assertEqual(
            self.queries[-1],
            "select * from process_rolls_v3 where machineip=198.18.56.34 and service='ghost' and exit_code=256 limit 25",
        )
        self.assertEqual(result["mode"], "query")
        self.assertEqual(result["row_count"], 1)

    def test_query_check_allows_empty_filters_with_limit(self):
        result = query_table(
            {"table": "process_rolls_v3", "values": {}},
            self.sql_runner,
            self.shell_runner,
        )

        self.assertEqual(self.queries[-1], "select * from process_rolls_v3 limit 25")
        self.assertEqual(result["filter_values"], {})

    def test_validation_operator_contains_generates_like_sql(self):
        result = validate_table(
            {
                "table": "ghost_mdc_domain_hits",
                "values": {"original_host": "test.com"},
                "operators": {"original_host": "contains"},
            },
            self.sql_runner,
            self.shell_runner,
        )

        self.assertEqual(self.queries[-1], "select * from ghost_mdc_domain_hits where original_host like '%test.com%'")
        self.assertEqual(result["comparison"][0]["operator"], "contains")

    def test_ai_query_generates_failed_records_sql(self):
        result = generate_ai_query("Show all failed records", "process_rolls_v3", self.sql_runner, self.shell_runner)

        self.assertEqual(result["generated_sql"], "select * from process_rolls_v3 where exit_code!=0 limit 25")

    def test_run_select_sql_rejects_writes(self):
        with self.assertRaises(Exception):
            run_select_sql("delete from process_rolls_v3", self.sql_runner)


if __name__ == "__main__":
    unittest.main()