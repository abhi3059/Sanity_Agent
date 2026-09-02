import shlex
import re


VALID_COMMANDS = {"sanity", "health", "check"}


def _split_regions(region_args):
    regions = []
    for arg in region_args:
        regions.extend(region for region in re.split(r"[\s,]+", arg) if region)
    return regions


def parse_command(user_input):
    """Parse and validate a region sanity chatbot command."""
    if not user_input or not user_input.strip():
        return {"error": "No command provided."}

    try:
        parts = shlex.split(user_input)
    except ValueError as exc:
        return {"error": f"Invalid command syntax: {exc}"}

    if not parts:
        return {"error": "No command provided."}

    command = parts[0].lower().lstrip("/")
    if command not in VALID_COMMANDS:
        return {"error": "Invalid command. Use: sanity <region> [--no-fix|--fix] [--parallel N]"}

    args = parts[1:]
    if command == "health" and args and args[0].lower() == "check":
        args = args[1:]
    elif command == "check" and args and args[0].lower() == "health":
        args = args[1:]

    if not args:
        return {"error": "Region number is required"}

    region_args = []
    index = 0
    while index < len(args) and not args[index].startswith("--"):
        region_args.append(args[index])
        index += 1

    regions = _split_regions(region_args)
    if not regions:
        return {"error": "Region number is required"}
    if not all(region.isdigit() for region in regions):
        return {"error": "Region number must be numeric"}

    parsed = {
        "action": "health_check",
        "region": regions[0],
        "regions": regions,
        "no_fix": True,
        "parallel": None,
    }

    while index < len(args):
        flag = args[index]
        if flag == "--no-fix":
            parsed["no_fix"] = True
            index += 1
        elif flag == "--fix":
            parsed["no_fix"] = False
            index += 1
        elif flag == "--parallel":
            if index + 1 >= len(args):
                return {"error": "--parallel requires a numeric value"}
            parallel = args[index + 1]
            if not parallel.isdigit() or int(parallel) <= 0:
                return {"error": "--parallel requires a positive numeric value"}
            parsed["parallel"] = int(parallel)
            index += 2
        elif flag == "--html":
            index += 1
        else:
            return {"error": f"Unsupported flag or argument: {flag}"}

    return parsed