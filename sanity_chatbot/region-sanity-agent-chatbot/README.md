# Region Sanity Agent Chatbot

A local CLI chatbot for running `region_sanity_agent.py` from chat-style commands.

The bot accepts a region command, runs the region sanity agent, generates the HTML report, parses the result, and prints a concise summary.

## Safety Default

The chatbot defaults to report-only mode and adds `--no-fix` automatically. This prevents accidental `unstickystop` actions on target machines.

Use `--fix` only when you intentionally want the underlying sanity script to run with its default auto-fix behavior.

## Usage

From this directory:

```bash
python3 src/bot.py
```

## Browser Usage

Install dependencies, then start the Flask app:

```bash
python3 -m pip install -r requirements.txt
python3 src/web.py
```

Open this URL in your browser:

```text
http://127.0.0.1:5000
```

Use the same commands in the browser chat box:

```text
/sanity 63096
/health check 63096
/sanity 63096 --parallel 20
```

Example commands inside the chatbot:

```text
/sanity 63096
/health check 63096
/sanity 63096 --parallel 20
/sanity 63096 --fix
/quit
```

## DB Validation Agent

The browser app includes a `DB Validation Agent` tab. It lists CSV-backed Query2 tables from `/usr/local/akamai/work/ghost_csvs` on the query host. Enter one table name or a comma-separated list of tables, or click a table from the sidebar, and the app reads the CSV metadata header/type/description lines, shows whether the table exists, generates validation forms, executes `SELECT` queries through `sql2`, and compares only the fields you filled in.

The DB agent runs queries on `root@198.18.108.133`, where `/a/bin/sql2` is available:

```bash
ssh root@198.18.108.133 '/a/bin/sql2 -q agg-mega.shared.qa.akamai.com "select * from machine_info_v2 where physregion=63106"'
```

For validation, the backend generates queries such as:

```sql
SELECT * FROM `ghost_mdc_cache` WHERE `ghostip`='198.18.108.133';
```

Table names and column names are strictly validated before they are included in SQL, and field values are SQL-escaped before being sent to `sql2`.

The DB agent uses primary-key fields for lookup when you provide them. If no primary-key value is filled in, it uses the first filled field as the lookup condition and ignores blank fields.

Command behavior:

```text
/sanity 63096
```

Runs:

```bash
python3 ../../region_sanity_agent.py 63096 --html --no-fix
```

```text
/sanity 63096 --fix
```

Runs:

```bash
python3 ../../region_sanity_agent.py 63096 --html
```

```text
/sanity 63096 --parallel 20
```

Runs:

```bash
python3 ../../region_sanity_agent.py 63096 --html --no-fix --parallel 20
```

## Supported Commands

- `/sanity <region>` or `sanity <region>`
- `/health <region>` or `health <region>`
- `/health check <region>` or `health check <region>`
- `/check <region>` or `check <region>`
- `/sanity <region> --no-fix`
- `/sanity <region> --fix`
- `/sanity <region> --parallel N`

Only numeric regions are accepted. Unsupported flags are rejected instead of being passed to the shell.

## Requirements

The underlying sanity script must run on a host with:

- `/a/bin/sql2`
- SSH access to the region machines
- permission to read health info from the target machines
- root SSH access if using `--fix`

## Tests

Run the chatbot unit tests:

```bash
python3 -m unittest discover -s tests
```

The tests mock command execution and do not run real region sanity checks.

## Key Files

- `src/bot.py`: CLI chatbot loop and command processor
- `src/utils/command_parser.py`: strict command parser and flag allowlist
- `src/handlers/health_check_handler.py`: subprocess runner, report parser, response formatter
- `tests/`: parser, handler, and bot tests
