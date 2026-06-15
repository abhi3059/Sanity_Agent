# Copilot Instructions — Region Sanity Agent

This workspace contains `region_sanity_agent.py`, a command-line tool that checks
the health of all machines in an Akamai region.

## When the user asks for a "sanity check", "health check", or "sanity run" for a region

Run the script in the integrated terminal with the region number the user provides:

```bash
python3 region_sanity_agent.py <region> --html
```

- `<region>` is the region number the user gives (e.g. `63016`).
- Multiple regions can be passed space-separated: `python3 region_sanity_agent.py 63016 63017 --html`.
- `--html` writes `region_<region>_report.html` in the working directory.
- Add `--no-fix` if the user wants a report only (no auto-fix of stopped services).
- `--parallel N` sets the number of parallel SSH workers (default 10).

## After running

1. Read the terminal output and the generated `region_<region>_report.html`.
2. Summarize: how many machines were healthy / unhealthy / unreachable, and which
   machines had problems (with their reasons).
3. Tell the user the path to the HTML report.

## Important

- The script must run on a host that has `/a/bin/sql2` and SSH access to the region's
  machines. If those aren't available, surface the error rather than guessing.
- The script's exit code is `0` only if every machine is healthy, `1` otherwise.
- By default the script auto-fixes "Not running" services via `unstickystop`. This takes
  real action on production machines. If the user has not explicitly asked for fixes,
  prefer `--no-fix` and let them review the report first.

