import csv
import html
import io
import re
import shlex
import subprocess
import time
from datetime import date, datetime
from decimal import Decimal, InvalidOperation


TABLE_IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?$")
SELECT_QUERY_PATTERN = re.compile(r"^\s*select\s+", re.IGNORECASE)
NUMERIC_TYPE_PATTERN = re.compile(
    r"\b(int|integer|bigint|smallint|tinyint|mediumint|decimal|numeric|float|double|real|bit)\b",
    re.IGNORECASE,
)

VALIDATION_HISTORY = []
MAX_HISTORY_ITEMS = 25
SQL2_PATH = "/a/bin/sql2"
SQL2_AGG_HOST = "agg-mega.shared.qa.akamai.com"
SQL2_QUERY_HOST = "root@198.18.108.133"
CSV_TABLES_DIR = "/usr/local/akamai/work/ghost_csvs"
SSH_OPTS = ["ssh", "-o", "StrictHostKeyChecking=no", "-o", "ConnectTimeout=10", "-o", "BatchMode=yes"]
LOCAL_QUERYABLE_TABLES = ("machine_info_v2",)
SUPPORTED_OPERATORS = {
    "equals",
    "contains",
    "starts_with",
    "ends_with",
    "regex",
    "gt",
    "lt",
    "gte",
    "lte",
    "between",
    "null",
    "not_null",
    "in",
    "not_in",
}


class DBValidationError(Exception):
    pass


def parse_table_names(raw_tables):
    tables = []
    seen = set()
    for raw_table in str(raw_tables or "").split(","):
        table = raw_table.strip()
        if not table:
            continue
        if not TABLE_IDENTIFIER_PATTERN.match(table):
            raise DBValidationError(f"Invalid table name: {table}")
        if table.lower() not in seen:
            tables.append(table)
            seen.add(table.lower())

    if not tables:
        raise DBValidationError("At least one table name is required.")
    return tables


def run_sql2_query(query):
    command = build_sql2_command(query)
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=30)
    except FileNotFoundError as exc:
        raise DBValidationError(f"{SQL2_PATH} was not found on this host.") from exc
    except subprocess.TimeoutExpired as exc:
        raise DBValidationError("sql2 query timed out.") from exc

    if result.returncode != 0:
        raise DBValidationError(result.stderr.strip() or result.stdout.strip() or "sql2 query failed.")
    return result.stdout


def build_sql2_command(query):
    sql2_command = f"{SQL2_PATH} --delimiter='|' -q {SQL2_AGG_HOST} {shlex.quote(query)}"
    if SQL2_QUERY_HOST in ("", "local"):
        return [SQL2_PATH, "--delimiter=|", "-q", SQL2_AGG_HOST, query]
    return SSH_OPTS + [SQL2_QUERY_HOST, sql2_command]


def run_query_host_command(remote_command):
    command = build_query_host_command(remote_command)
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=30)
    except FileNotFoundError as exc:
        raise DBValidationError("ssh was not found on this host.") from exc
    except subprocess.TimeoutExpired as exc:
        raise DBValidationError("query host command timed out.") from exc

    if result.returncode != 0:
        raise DBValidationError(result.stderr.strip() or result.stdout.strip() or "query host command failed.")
    return result.stdout


def build_query_host_command(remote_command):
    if SQL2_QUERY_HOST in ("", "local"):
        return ["/bin/sh", "-lc", remote_command]
    return SSH_OPTS + [SQL2_QUERY_HOST, remote_command]


def describe_tables(raw_tables, sql_runner=run_sql2_query, shell_runner=run_query_host_command):
    tables = parse_table_names(raw_tables)
    schemas = []
    for table in tables:
        try:
            schemas.append(describe_table(table, sql_runner, shell_runner))
        except DBValidationError as exc:
            schemas.append({"table": table, "table_exists": False, "columns": [], "primary_keys": [], "error": str(exc)})
    return schemas


def list_tables(shell_runner=run_query_host_command):
    command = (
        f"( printf '%s\n' {' '.join(shlex.quote(table) for table in LOCAL_QUERYABLE_TABLES)}; "
        f"find {shlex.quote(CSV_TABLES_DIR)} -maxdepth 1 -type f -name '*.csv' -exec basename {{}} .csv \\; 2>/dev/null; "
        "find /a/etc/query2 -maxdepth 1 -type f -name '*.conf' "
        "-exec sed -n 's/.*tablename=\"\\([^\"]*\\)\".*/\\1/p' {} \\; 2>/dev/null ) | sort -u"
    )
    output = shell_runner(command)
    tables = []
    seen = set()
    for line in output.splitlines():
        table = line.strip()
        if not TABLE_IDENTIFIER_PATTERN.match(table):
            continue
        if table.lower() not in seen:
            tables.append(table)
            seen.add(table.lower())
    return tables


def describe_table(table, sql_runner=run_sql2_query, shell_runner=run_query_host_command):
    schema_source = "csv"
    try:
        columns = _columns_from_csv_table(table, shell_runner)
    except DBValidationError:
        schema_source = "query_sample"
        columns = _columns_from_query_sample(table, sql_runner)
    if not columns:
        raise DBValidationError(f"No columns found for table: {table}")

    return {
        "table": table,
        "table_exists": True,
        "schema_source": schema_source,
        "columns": columns,
        "primary_keys": [column["name"] for column in columns if column["primary_key"]],
    }


def validate_tables(validations, sql_runner=run_sql2_query, shell_runner=run_query_host_command):
    results = [validate_table(validation, sql_runner, shell_runner) for validation in validations]
    VALIDATION_HISTORY[:0] = [
        {
            "table": result["table"],
            "passed": result.get("passed", False),
            "row_count": result.get("row_count", 0),
            "execution_ms": result.get("execution_ms", 0),
            "created_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        }
        for result in results
    ]
    del VALIDATION_HISTORY[MAX_HISTORY_ITEMS:]
    return results


def query_tables(queries, sql_runner=run_sql2_query, shell_runner=run_query_host_command):
    return [query_table(query, sql_runner, shell_runner) for query in queries]


def query_table(query_request, sql_runner=run_sql2_query, shell_runner=run_query_host_command):
    table = str(query_request.get("table", "")).strip()
    if not TABLE_IDENTIFIER_PATTERN.match(table):
        raise DBValidationError(f"Invalid table name: {table}")
    limit = _clean_limit(query_request.get("limit", 25))

    operators = _clean_operators(query_request.get("operators") or {})
    filter_values = _clean_filter_values(query_request.get("values") or {}, operators)
    schema = describe_table(table, sql_runner, shell_runner)
    columns_by_name = {column["name"]: column for column in schema["columns"]}
    unknown_columns = [column for column in filter_values if column not in columns_by_name]
    if unknown_columns:
        raise DBValidationError(f"Unknown column(s) for {table}: {', '.join(unknown_columns)}")

    where_fields = list(filter_values)
    sql_template, params, where_columns = _build_query_check_sql(table, where_fields, filter_values, operators, columns_by_name, limit)
    generated_sql = _render_sql(sql_template, params, where_columns)

    started_at = time.perf_counter()
    rows = _query_rows(generated_sql, sql_runner)
    execution_ms = round((time.perf_counter() - started_at) * 1000, 2)
    normalized_rows = [_normalize_row(row) for row in rows]

    return {
        "mode": "query",
        "table": table,
        "columns": schema["columns"],
        "where_fields": where_fields,
        "sql_template": sql_template,
        "generated_sql": generated_sql,
        "params": params,
        "filter_values": filter_values,
        "operators": {field: operators.get(field, "equals") for field in where_fields},
        "rows": normalized_rows,
        "result_columns": list(normalized_rows[0].keys()) if normalized_rows else [],
        "row_count": len(normalized_rows),
        "execution_ms": execution_ms,
    }


def preview_table(table, sql_runner=run_sql2_query, shell_runner=run_query_host_command):
    schema = describe_table(table, sql_runner, shell_runner)
    result = query_table({"table": table, "values": {}, "limit": 20}, sql_runner, shell_runner)
    return {
        "table": table,
        "schema": schema,
        "preview": result,
        "stats": {
            "rows": "Live preview",
            "columns": len(schema["columns"]),
            "last_updated": "Live Query2 data",
            "primary_key": ", ".join(schema["primary_keys"]) or "Not declared",
            "indexes": "Not exposed by sql2 metadata",
        },
    }


def run_select_sql(query, sql_runner=run_sql2_query):
    query = str(query or "").strip().rstrip(";")
    if not SELECT_QUERY_PATTERN.match(query):
        raise DBValidationError("Only SELECT queries are allowed.")
    if re.search(r";|\b(insert|update|delete|drop|alter|truncate|create|grant|revoke)\b", query, re.IGNORECASE):
        raise DBValidationError("Only a single read-only SELECT query is allowed.")

    started_at = time.perf_counter()
    rows = _query_rows(query, sql_runner)
    execution_ms = round((time.perf_counter() - started_at) * 1000, 2)
    normalized_rows = [_normalize_row(row) for row in rows]
    return {
        "mode": "sql",
        "generated_sql": query,
        "rows": normalized_rows,
        "result_columns": list(normalized_rows[0].keys()) if normalized_rows else [],
        "row_count": len(normalized_rows),
        "execution_ms": execution_ms,
    }


def generate_ai_query(question, table, sql_runner=run_sql2_query, shell_runner=run_query_host_command):
    table = str(table or "").strip()
    if not TABLE_IDENTIFIER_PATTERN.match(table):
        raise DBValidationError(f"Invalid table name: {table}")
    question_text = str(question or "").strip()
    schema = describe_table(table, sql_runner, shell_runner)
    columns_by_name = {column["name"].lower(): column for column in schema["columns"]}
    lowered = question_text.lower()
    conditions = []

    if "failed" in lowered and "exit_code" in columns_by_name:
        conditions.append("exit_code!=0")
    if "denied_count" in columns_by_name:
        denied_match = re.search(r"denied_count\s*(>=|<=|>|<|=)\s*(\d+)", lowered)
        if denied_match:
            conditions.append(f"denied_count{denied_match.group(1)}{denied_match.group(2)}")
    service_match = re.search(r"(?:service|find service|show service)\s+([a-z0-9_.-]+)", lowered)
    if service_match and "service" in columns_by_name:
        conditions.append(f"service='{service_match.group(1)}'")
    version_match = re.search(r"(?:version|ghost version)\s+([a-z0-9_.-]+)", lowered)
    for version_column in ("ghost_version", "version", "g_ghost_version"):
        if version_match and version_column in columns_by_name:
            conditions.append(f"{version_column}='{version_match.group(1)}'")
            break

    where_clause = f" where {' and '.join(conditions)}" if conditions else ""
    generated_sql = f"select * from {table}{where_clause} limit 25"
    return {
        "table": table,
        "question": question_text,
        "generated_sql": generated_sql,
        "explanation": "Generated from the selected table schema and recognizable filter phrases.",
        "columns": schema["columns"],
    }


def validate_table(validation, sql_runner=run_sql2_query, shell_runner=run_query_host_command):
    table = str(validation.get("table", "")).strip()
    if not TABLE_IDENTIFIER_PATTERN.match(table):
        raise DBValidationError(f"Invalid table name: {table}")

    operators = _clean_operators(validation.get("operators") or {})
    expected_values = _clean_filter_values(validation.get("values") or {}, operators)
    if not expected_values:
        raise DBValidationError(f"Enter at least one value to validate for {table}.")

    schema = describe_table(table, sql_runner, shell_runner)
    columns_by_name = {column["name"]: column for column in schema["columns"]}
    unknown_columns = [column for column in expected_values if column not in columns_by_name]
    if unknown_columns:
        raise DBValidationError(f"Unknown column(s) for {table}: {', '.join(unknown_columns)}")

    where_fields = _choose_where_fields(expected_values, schema["primary_keys"])
    sql_template, params, where_columns = _build_select_sql(table, where_fields, expected_values, operators, columns_by_name)
    generated_sql = _render_sql(sql_template, params, where_columns)

    started_at = time.perf_counter()
    rows = _query_rows(generated_sql, sql_runner)
    execution_ms = round((time.perf_counter() - started_at) * 1000, 2)

    normalized_rows = [_normalize_row(row) for row in rows]
    actual_row = normalized_rows[0] if normalized_rows else {}
    comparison = [
        {
            "field": field,
            "label": _label_for_column(field),
            "operator": operators.get(field, "equals"),
            "expected": _comparison_expected_text(expected, operators.get(field, "equals")),
            "actual": _stringify_value(actual_row.get(field)),
            "passed": bool(normalized_rows) and _value_matches(expected, actual_row.get(field), operators.get(field, "equals"), columns_by_name[field]),
        }
        for field, expected in expected_values.items()
    ]
    passed = bool(comparison) and all(item["passed"] for item in comparison)

    return {
        "table": table,
        "columns": schema["columns"],
        "where_fields": where_fields,
        "sql_template": sql_template,
        "generated_sql": generated_sql,
        "params": params,
        "expected_values": expected_values,
        "operators": {field: operators.get(field, "equals") for field in expected_values},
        "rows": normalized_rows,
        "result_columns": list(normalized_rows[0].keys()) if normalized_rows else [],
        "row_count": len(normalized_rows),
        "execution_ms": execution_ms,
        "comparison": comparison,
        "passed": passed,
    }


def export_validation_report_html(results):
    sections = []
    for result in results:
        status = "Validation Passed" if result.get("passed") else "Validation Failed"
        rows = "".join(
            f"<tr><td>{html.escape(item['label'])}</td><td>{html.escape(str(item['expected']))}</td>"
            f"<td>{html.escape(str(item['actual']))}</td><td>{'Passed' if item['passed'] else 'Failed'}</td></tr>"
            for item in result.get("comparison", [])
        )
        sections.append(
            f"<section><h2>{html.escape(result.get('table', 'Unknown table'))}</h2>"
            f"<p><strong>{status}</strong> | Rows: {result.get('row_count', 0)} | "
            f"Execution: {result.get('execution_ms', 0)} ms</p>"
            f"<pre>{html.escape(result.get('generated_sql', ''))}</pre>"
            f"<table><thead><tr><th>Field</th><th>Expected</th><th>Actual</th><th>Status</th></tr></thead>"
            f"<tbody>{rows}</tbody></table></section>"
        )

    return """<!doctype html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <title>DB Validation Report</title>
    <style>
        body {{ font-family: Arial, sans-serif; margin: 32px; color: #17201c; }}
        section {{ margin-bottom: 28px; }}
        pre {{ background: #f1eadf; padding: 12px; white-space: pre-wrap; }}
        table {{ border-collapse: collapse; width: 100%; }}
        th, td {{ border: 1px solid #d9d1c3; padding: 8px; text-align: left; }}
    </style>
</head>
<body>
    <h1>DB Validation Report</h1>
    {sections}
</body>
</html>""".format(sections="\n".join(sections))


def _quote_identifier(identifier):
    return identifier


def _query_rows(query, sql_runner):
    return parse_sql2_output(sql_runner(query))


def _columns_from_csv_table(table, shell_runner):
    if not TABLE_IDENTIFIER_PATTERN.match(table):
        raise DBValidationError(f"Invalid table name: {table}")

    csv_path = f"{CSV_TABLES_DIR}/{table}.csv"
    output = shell_runner(f"test -f {shlex.quote(csv_path)} && head -5 {shlex.quote(csv_path)}")
    lines = [line for line in output.splitlines() if line.strip()]
    if len(lines) < 4:
        raise DBValidationError(f"CSV metadata is incomplete for table: {table}")

    column_names = _parse_csv_line(lines[2])
    column_types = _parse_csv_line(lines[3])
    descriptions = _parse_csv_line(lines[4]) if len(lines) > 4 else []

    columns = []
    for index, name in enumerate(column_names):
        if not name:
            continue
        column_type = column_types[index] if index < len(column_types) else "string"
        description = descriptions[index] if index < len(descriptions) else ""
        columns.append(_column_from_csv_metadata(name, column_type, description, index == 0))
    return columns


def _columns_from_query_sample(table, sql_runner):
    raw = sql_runner(f"select * from {_quote_identifier(table)} limit 5")
    lines = [line for line in raw.splitlines() if line.strip()]
    if not lines:
        raise DBValidationError(f"No rows or metadata returned for table: {table}")

    if "|" in lines[0]:
        column_names = _split_pipe_row(lines[0])
        second_row = _split_pipe_row(lines[1]) if len(lines) > 1 else []
    else:
        column_names = lines[0].split()
        second_row = []

    column_types = second_row if _is_sql2_type_row(second_row) else []
    columns = []
    for index, name in enumerate(column_names):
        column_type = column_types[index].rstrip("?") if index < len(column_types) else "string"
        columns.append(_column_from_csv_metadata(name, column_type, "", False))
    return columns


def _parse_csv_line(line):
    return next(csv.reader(io.StringIO(line)))


def _column_from_csv_metadata(name, column_type, description, primary_key):
    return {
        "name": name,
        "label": _label_for_column(name),
        "db_type": column_type,
        "input_type": "number" if NUMERIC_TYPE_PATTERN.search(str(column_type)) else "text",
        "nullable": True,
        "primary_key": primary_key,
        "default": "",
        "extra": description,
    }


def parse_sql2_output(raw):
    lines = [line for line in raw.strip().splitlines() if line.strip()]
    if not lines:
        return []

    if "|" in lines[0]:
        headers = _split_pipe_row(lines[0])
        data_lines = lines[1:]
        split_row = _split_pipe_row
    else:
        headers = lines[0].split()
        data_lines = lines[1:]
        split_row = lambda line: line.split()

    rows = []
    for line in data_lines:
        if re.match(r"^[\s\-+|]+$", line):
            continue
        if re.match(r"^\d+\s+rows?\s+selected$", line.strip(), re.IGNORECASE):
            continue
        values = split_row(line)
        if _is_sql2_type_row(values):
            continue
        if len(values) >= len(headers):
            rows.append(dict(zip(headers, values)))
    return rows


def _is_sql2_type_row(values):
    if not values:
        return False
    type_pattern = re.compile(r"^(sum|min|max|rep)?(int|ip|ipv6|time|string|float|double|real)\??$", re.IGNORECASE)
    return all(type_pattern.match(value.strip()) for value in values if value.strip())


def _split_pipe_row(line):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    return [value.strip() for value in line.split("|")]


def _column_from_describe_row(row):
    if isinstance(row, dict):
        name = row.get("Field") or row.get("field")
        column_type = row.get("Type") or row.get("type") or ""
        nullable = (row.get("Null") or row.get("null") or "").upper() == "YES"
        key = row.get("Key") or row.get("key") or ""
        default = row.get("Default") if "Default" in row else row.get("default")
        extra = row.get("Extra") or row.get("extra") or ""
    else:
        name = row[0]
        column_type = row[1] if len(row) > 1 else ""
        nullable = str(row[2]).upper() == "YES" if len(row) > 2 else False
        key = row[3] if len(row) > 3 else ""
        default = row[4] if len(row) > 4 else None
        extra = row[5] if len(row) > 5 else ""

    return {
        "name": name,
        "label": _label_for_column(name),
        "db_type": column_type,
        "input_type": "number" if NUMERIC_TYPE_PATTERN.search(str(column_type)) else "text",
        "nullable": nullable,
        "primary_key": str(key).upper() == "PRI",
        "default": _stringify_value(default),
        "extra": extra,
    }


def _label_for_column(column_name):
    return str(column_name).replace("_", " ").title()


def _clean_expected_values(values):
    cleaned = {}
    for key, value in values.items():
        if value is None:
            continue
        value = str(value).strip()
        if value == "":
            continue
        cleaned[str(key)] = value
    return cleaned


def _clean_operators(operators):
    cleaned = {}
    for key, operator in operators.items():
        operator_key = str(operator or "equals").strip().lower()
        if operator_key not in SUPPORTED_OPERATORS:
            raise DBValidationError(f"Unsupported validation operator for {key}: {operator}")
        cleaned[str(key)] = operator_key
    return cleaned


def _clean_filter_values(values, operators):
    cleaned = {}
    for key, value in values.items():
        field = str(key)
        operator = operators.get(field, "equals")
        if operator in {"null", "not_null"}:
            cleaned[field] = ""
            continue
        if value is None:
            continue
        value = str(value).strip()
        if value == "":
            continue
        cleaned[field] = value
    return cleaned


def _choose_where_fields(expected_values, primary_keys):
    primary_key_values = [field for field in primary_keys if field in expected_values]
    if primary_key_values:
        return primary_key_values
    return list(expected_values)


def _build_select_sql(table, where_fields, values=None, operators=None, columns_by_name=None):
    if values is None:
        values = {field: "" for field in where_fields}
    if operators is None:
        operators = {}
    if columns_by_name is None:
        columns_by_name = {field: {"name": field, "db_type": "string"} for field in where_fields}
    conditions, params, columns = _build_conditions(where_fields, values, operators, columns_by_name)
    return f"select * from {_quote_identifier(table)} where {' and '.join(conditions)}", params, columns


def _build_query_check_sql(table, where_fields, values=None, operators=None, columns_by_name=None, limit=25):
    limit = _clean_limit(limit)
    if not where_fields:
        return f"select * from {_quote_identifier(table)} limit {limit}", [], []
    sql_template, params, columns = _build_select_sql(table, where_fields, values, operators, columns_by_name)
    return f"{sql_template} limit {limit}", params, columns


def _clean_limit(limit):
    try:
        parsed_limit = int(limit)
    except (TypeError, ValueError):
        parsed_limit = 25
    return min(max(parsed_limit, 1), 100)


def _build_conditions(where_fields, values, operators, columns_by_name):
    conditions = []
    params = []
    columns = []
    for field in where_fields:
        operator = operators.get(field, "equals")
        identifier = _quote_identifier(field)
        column = columns_by_name[field]
        value = values.get(field, "")
        if operator == "equals":
            conditions.append(f"{identifier}=%s")
            params.append(value)
            columns.append(column)
        elif operator == "contains":
            conditions.append(f"{identifier} like %s")
            params.append(f"%{value}%")
            columns.append({**column, "db_type": "string"})
        elif operator == "starts_with":
            conditions.append(f"{identifier} like %s")
            params.append(f"{value}%")
            columns.append({**column, "db_type": "string"})
        elif operator == "ends_with":
            conditions.append(f"{identifier} like %s")
            params.append(f"%{value}")
            columns.append({**column, "db_type": "string"})
        elif operator == "regex":
            conditions.append(f"{identifier} regexp %s")
            params.append(value)
            columns.append({**column, "db_type": "string"})
        elif operator in {"gt", "lt", "gte", "lte"}:
            symbol = {"gt": ">", "lt": "<", "gte": ">=", "lte": "<="}[operator]
            conditions.append(f"{identifier}{symbol}%s")
            params.append(value)
            columns.append(column)
        elif operator == "between":
            lower, upper = _split_between_value(value)
            conditions.append(f"{identifier} between %s and %s")
            params.extend([lower, upper])
            columns.extend([column, column])
        elif operator == "null":
            conditions.append(f"{identifier} is null")
        elif operator == "not_null":
            conditions.append(f"{identifier} is not null")
        elif operator in {"in", "not_in"}:
            values_list = _split_list_value(value)
            if not values_list:
                raise DBValidationError(f"Enter at least one value for {field}.")
            placeholders = ", ".join("%s" for _ in values_list)
            keyword = "not in" if operator == "not_in" else "in"
            conditions.append(f"{identifier} {keyword} ({placeholders})")
            params.extend(values_list)
            columns.extend([column] * len(values_list))
    return conditions, params, columns


def _split_between_value(value):
    parts = [part.strip() for part in re.split(r"\.\.|,", str(value), maxsplit=1)]
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise DBValidationError("Between operator expects two values separated by comma or ..")
    return parts[0], parts[1]


def _split_list_value(value):
    return [part.strip() for part in str(value).split(",") if part.strip()]


def _render_sql(sql_template, params, columns):
    rendered = sql_template
    for param, column in zip(params, columns):
        rendered = rendered.replace("%s", _sql_literal(param, column), 1)
    return rendered


def _sql_literal(value, column):
    db_type = str(column.get("db_type", "")).rstrip("?").lower()
    if db_type in {"int", "ip", "ipv6", "time", "float", "double", "real"}:
        return str(value).replace(",", "")
    return "'" + str(value).replace("'", "''") + "'"


def _normalize_row(row):
    if isinstance(row, dict):
        return {key: _stringify_value(value) for key, value in row.items()}
    return {str(index): _stringify_value(value) for index, value in enumerate(row)}


def _stringify_value(value):
    if value is None:
        return ""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def _values_equal(expected, actual, column=None):
    expected_text = _stringify_value(expected)
    actual_text = _stringify_value(actual)
    db_type = str((column or {}).get("db_type", "")).rstrip("?").lower()
    if db_type in {"int", "ip", "ipv6", "time", "float", "double", "real"}:
        expected_text = expected_text.replace(",", "")
        actual_text = actual_text.replace(",", "")
    try:
        return Decimal(expected_text) == Decimal(actual_text)
    except (InvalidOperation, ValueError):
        return expected_text == actual_text


def _comparison_expected_text(expected, operator):
    if operator == "null":
        return "NULL"
    if operator == "not_null":
        return "NOT NULL"
    return expected


def _value_matches(expected, actual, operator, column=None):
    expected_text = _stringify_value(expected)
    actual_text = _stringify_value(actual)
    if operator == "equals":
        return _values_equal(expected, actual, column)
    if operator == "contains":
        return expected_text in actual_text
    if operator == "starts_with":
        return actual_text.startswith(expected_text)
    if operator == "ends_with":
        return actual_text.endswith(expected_text)
    if operator == "regex":
        return re.search(expected_text, actual_text) is not None
    if operator in {"gt", "lt", "gte", "lte"}:
        try:
            expected_number = Decimal(expected_text.replace(",", ""))
            actual_number = Decimal(actual_text.replace(",", ""))
        except (InvalidOperation, ValueError):
            return False
        return {
            "gt": actual_number > expected_number,
            "lt": actual_number < expected_number,
            "gte": actual_number >= expected_number,
            "lte": actual_number <= expected_number,
        }[operator]
    if operator == "between":
        lower, upper = _split_between_value(expected_text)
        try:
            actual_number = Decimal(actual_text.replace(",", ""))
            return Decimal(lower.replace(",", "")) <= actual_number <= Decimal(upper.replace(",", ""))
        except (InvalidOperation, ValueError):
            return lower <= actual_text <= upper
    if operator == "null":
        return actual_text == ""
    if operator == "not_null":
        return actual_text != ""
    if operator == "in":
        return actual_text in _split_list_value(expected_text)
    if operator == "not_in":
        return actual_text not in _split_list_value(expected_text)
    return False