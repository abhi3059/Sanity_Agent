from contextlib import closing
import re
import time


class DBConnectionError(Exception):
    pass


TABLE_IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def connection_type(config):
    return str(config.get("type") or config.get("database_type") or "").strip().lower()


def is_query2_connection(config):
    return "query2" in connection_type(config)


def is_mysql_connection(config):
    db_type = connection_type(config)
    return "mysql" in db_type or "mariadb" in db_type


def is_postgres_connection(config):
    db_type = connection_type(config)
    return "postgres" in db_type or "postgresql" in db_type


def connection_name(config):
    return str(config.get("name") or config.get("connection_name") or "Database").strip() or "Database"


def _port(config, default):
    value = config.get("port") or default
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise DBConnectionError(f"Invalid port: {value}") from exc


def _require_driver(module_name, package_name):
    try:
        return __import__(module_name)
    except ImportError as exc:
        raise DBConnectionError(f"Install {package_name} to use this database type.") from exc


def create_connection(config):
    if is_mysql_connection(config):
        pymysql = _require_driver("pymysql", "pymysql")
        return pymysql.connect(
            host=config.get("host") or "localhost",
            port=_port(config, 3306),
            user=config.get("username") or config.get("user") or "",
            password=config.get("password") or "",
            database=config.get("database") or None,
            connect_timeout=5,
        )

    if is_postgres_connection(config):
        psycopg2 = _require_driver("psycopg2", "psycopg2-binary")
        return psycopg2.connect(
            host=config.get("host") or "localhost",
            port=_port(config, 5432),
            user=config.get("username") or config.get("user") or "",
            password=config.get("password") or "",
            dbname=config.get("database") or None,
            connect_timeout=5,
        )

    raise DBConnectionError("Only Akamai Query2, MySQL, and PostgreSQL connections are supported.")


def test_database_connection(config):
    if is_query2_connection(config):
        return True

    with closing(create_connection(config)):
        return True


def list_database_tables(config):
    if is_mysql_connection(config):
        query = """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = DATABASE()
            ORDER BY table_name
        """
    elif is_postgres_connection(config):
        query = """
            SELECT tablename
            FROM pg_tables
            WHERE schemaname = 'public'
            ORDER BY tablename
        """
    else:
        raise DBConnectionError("Table discovery is available for Akamai Query2, MySQL, and PostgreSQL.")

    with closing(create_connection(config)) as connection:
        with closing(connection.cursor()) as cursor:
            cursor.execute(query)
            return [row[0] for row in cursor.fetchall()]


def describe_database_tables(config, raw_tables):
    tables = [table.strip() for table in str(raw_tables or "").split(",") if table.strip()]
    return [describe_database_table(config, table) for table in tables]


def describe_database_table(config, table):
    if is_mysql_connection(config):
        query = """
            SELECT column_name, data_type, column_key
            FROM information_schema.columns
            WHERE table_schema = DATABASE() AND table_name = %s
            ORDER BY ordinal_position
        """
        params = (table,)
    elif is_postgres_connection(config):
        query = """
            SELECT column_name, data_type, '' AS column_key
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = %s
            ORDER BY ordinal_position
        """
        params = (table,)
    else:
        raise DBConnectionError("Schema discovery is available for Akamai Query2, MySQL, and PostgreSQL.")

    with closing(create_connection(config)) as connection:
        with closing(connection.cursor()) as cursor:
            cursor.execute(query, params)
            rows = cursor.fetchall()

    if not rows:
        return {"table": table, "table_exists": False, "columns": [], "primary_keys": [], "error": f"Unknown table {table}."}

    columns = []
    primary_keys = []
    for name, db_type, key in rows:
        column = {
            "name": name,
            "label": str(name).replace("_", " ").title(),
            "db_type": db_type,
            "input_type": "number" if str(db_type).lower() in {"int", "integer", "bigint", "smallint", "tinyint", "decimal", "numeric", "float", "double"} else "text",
            "required": False,
            "primary_key": key == "PRI",
        }
        if column["primary_key"]:
            primary_keys.append(name)
        columns.append(column)

    return {"table": table, "table_exists": True, "columns": columns, "primary_keys": primary_keys, "schema_source": "database"}


def preview_database_table(config, table, limit=25):
    if not TABLE_IDENTIFIER_PATTERN.match(str(table or "")):
        raise DBConnectionError(f"Invalid table name: {table}")

    row_limit = max(1, min(int(limit or 25), 100))
    schema = describe_database_table(config, table)
    if not schema.get("table_exists"):
        raise DBConnectionError(schema.get("error") or f"Unknown table {table}.")

    query = f"SELECT * FROM {table} LIMIT {row_limit}"
    with closing(create_connection(config)) as connection:
        with closing(connection.cursor()) as cursor:
            cursor.execute(query)
            column_names = [column[0] for column in cursor.description or []]
            rows = [dict(zip(column_names, row)) for row in cursor.fetchall()]

    return {
        "table": table,
        "schema": schema,
        "stats": {"rows": len(rows), "columns": len(schema.get("columns", [])), "primary_key": ", ".join(schema.get("primary_keys", [])) or "Not declared"},
        "preview": {"rows": rows, "result_columns": column_names, "row_count": len(rows)},
    }


def query_database_tables(config, queries):
    return [query_database_table(config, query) for query in queries]


def validate_database_tables(config, validations):
    return [validate_database_table(config, validation) for validation in validations]


def query_database_table(config, query_request):
    table = str(query_request.get("table", "")).strip()
    if not TABLE_IDENTIFIER_PATTERN.match(table):
        raise DBConnectionError(f"Invalid table name: {table}")

    schema = describe_database_table(config, table)
    columns_by_name = {column["name"]: column for column in schema.get("columns", [])}
    values = _clean_values(query_request.get("values") or {})
    unknown_columns = [column for column in values if column not in columns_by_name]
    if unknown_columns:
        raise DBConnectionError(f"Unknown column(s) for {table}: {', '.join(unknown_columns)}")

    where_sql = ""
    params = []
    if values:
        where_parts = []
        for column, value in values.items():
            where_parts.append(f"{column} = %s")
            params.append(value)
        where_sql = " WHERE " + " AND ".join(where_parts)

    limit = max(1, min(int(query_request.get("limit") or 25), 100))
    sql = f"SELECT * FROM {table}{where_sql} LIMIT {limit}"
    started_at = time.perf_counter()
    rows, result_columns = _fetch_rows(config, sql, params)
    execution_ms = round((time.perf_counter() - started_at) * 1000, 2)

    return {
        "mode": "query",
        "table": table,
        "columns": schema.get("columns", []),
        "where_fields": list(values),
        "generated_sql": _render_sql(sql, params),
        "params": params,
        "filter_values": values,
        "rows": rows,
        "result_columns": result_columns,
        "row_count": len(rows),
        "execution_ms": execution_ms,
    }


def validate_database_table(config, validation):
    result = query_database_table(config, validation)
    expected_values = _clean_values(validation.get("values") or {})
    first_row = result["rows"][0] if result["rows"] else {}
    comparison = []
    for field, expected in expected_values.items():
        actual = first_row.get(field)
        comparison.append(
            {
                "field": field,
                "label": field.replace("_", " ").title(),
                "expected": expected,
                "actual": actual,
                "passed": str(actual) == str(expected),
            }
        )
    result.update({"mode": "validate", "expected_values": expected_values, "comparison": comparison, "passed": bool(result["rows"]) and all(item["passed"] for item in comparison)})
    return result


def _clean_values(values):
    return {str(key): value for key, value in values.items() if str(value).strip() != ""}


def _fetch_rows(config, sql, params):
    with closing(create_connection(config)) as connection:
        with closing(connection.cursor()) as cursor:
            cursor.execute(sql, params)
            result_columns = [column[0] for column in cursor.description or []]
            rows = [dict(zip(result_columns, row)) for row in cursor.fetchall()]
    return rows, result_columns


def _render_sql(sql, params):
    rendered = sql
    for value in params:
        if value is None:
            literal = "NULL"
        elif isinstance(value, (int, float)):
            literal = str(value)
        else:
            literal = "'" + str(value).replace("'", "''") + "'"
        rendered = rendered.replace("%s", literal, 1)
    return rendered
