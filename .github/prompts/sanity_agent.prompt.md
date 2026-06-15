---
mode: agent
description: Run the Region Sanity Agent for a region and summarize the report
---

Run a full region sanity check.

Region: ${input:region:Enter the region number, e.g. 63106}

In the integrated terminal, run:

`python3 region_sanity_agent.py ${input:region} --html`

Notes on how the script works (do not change these unless I ask):
- The `sql2` query runs locally on this host as the current user (akatest). No SSH user is
  needed for the query.
- The script SSHes into each target machine as `root` to read the health info and run any
  `unstickystop` fixes. `root` is the default, so no `--user` flag is needed.

Rules for building the command:
- If I include extra flags in my request (such as `--no-fix` or `--parallel 20`), add them.
- Always keep `--html` so a report is generated.

After it finishes:
1. Read the full terminal output.
2. Open the generated `region_${input:region}_report.html` and review the findings.
3. Give me a short summary: total machines, how many healthy / unhealthy / unreachable,
   and list any unhealthy machines with their reasons (suspend flag, stopped services).
4. Tell me the path to the HTML report.

Notes:
- The script auto-fixes stopped services by default. If I asked only for a report, add `--no-fix`.
- If the script reports that `sql2` is missing or SSH fails, tell me — do not retry blindly.
