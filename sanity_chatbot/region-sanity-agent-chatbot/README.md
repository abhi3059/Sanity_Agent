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

Command behavior:

```text
/sanity 63096
```

Runs:

```bash
python3 ../region_sanity_agent.py 63096 --html --no-fix
```

```text
/sanity 63096 --fix
```

Runs:

```bash
python3 ../region_sanity_agent.py 63096 --html
```

```text
/sanity 63096 --parallel 20
```

Runs:

```bash
python3 ../region_sanity_agent.py 63096 --html --no-fix --parallel 20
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



### cmd to run the chat bot in browser 

CMD : 

- `cd /Users/abhprasa/sanity_agent/region-sanity-agent-chatbot`
- `PYTHONPATH=/Users/abhprasa/sanity_agent/region-sanity-agent-chatbot /Users/abhprasa/sanity_agent/.venv/bin/python src/web.py`


```text
cd /Users/abhprasa/sanity_agent/region-sanity-agent-chatbot
PYTHONPATH=/Users/abhprasa/sanity_agent/region-sanity-agent-chatbot /Users/abhprasa/sanity_agent/.venv/bin/python src/web.py
```