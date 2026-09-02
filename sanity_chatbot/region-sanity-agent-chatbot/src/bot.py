import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.handlers.health_check_handler import format_health_response, handle_health_check
from src.utils.command_parser import parse_command


HELP_TEXT = "Commands: /sanity <region> [region ...] [--no-fix|--fix] [--parallel N], /health check <region>; comma lists also work, e.g. /sanity 63016,63017; /quit"


def process_command(user_input):
    parsed = parse_command(user_input)
    if parsed.get("error"):
        return parsed["error"]

    report = handle_health_check(parsed)
    return format_health_response(report)


def main():
    print("Region Sanity Agent Chatbot")
    print(HELP_TEXT)
    print("Default mode is report-only. Add --fix to allow auto-fix.")

    while True:
        try:
            user_input = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye.")
            break

        normalized_input = user_input.lower().lstrip("/")

        if normalized_input in {"quit", "exit"}:
            print("Goodbye.")
            break
        if normalized_input in {"help", "?"}:
            print(HELP_TEXT)
            continue

        print(process_command(user_input))


if __name__ == "__main__":
    main()
