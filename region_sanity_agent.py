#!/usr/bin/env python3
"""
Region Sanity Agent
====================
Checks health of all machines in a given region by:
  1. Querying the DB for machines in the region via sql2
  2. SSHing into each machine to check SUSPEND_FLAG and INSTALL_VERSION
  3. Running /a/sbin/akamai_run check akamai and reporting any non-Running services
  4. Auto-fixing "Not running" services caused by sticky stops
"""

import subprocess
import sys
import re
import json
import html
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Optional

# ─── ANSI Colors ─────────────────────────────────────────────────────────────
GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
CYAN   = "\033[96m"
BOLD   = "\033[1m"
RESET  = "\033[0m"

def ok(msg):    print(f"  {GREEN}✔ {msg}{RESET}")
def fail(msg):  print(f"  {RED}✖ {msg}{RESET}")
def warn(msg):  print(f"  {YELLOW}⚠ {msg}{RESET}")
def info(msg):  print(f"  {CYAN}→ {msg}{RESET}")
def header(msg):print(f"\n{BOLD}{CYAN}{msg}{RESET}")

# ─── Data Structures ──────────────────────────────────────────────────────────
@dataclass
class MachineResult:
    ip: str
    hostname: str = ""
    install_version: str = ""
    suspend_flag: Optional[str] = None
    suspend_healthy: bool = False
    akamai_checked: bool = False
    akamai_healthy: bool = False
    unhealthy_services: list = field(default_factory=list)   # (name, state, reason)
    fixed_services: list = field(default_factory=list)
    error: str = ""

# ─── Step 1: SQL Query ────────────────────────────────────────────────────────
# Aggregator host that sql2 queries against. Change per environment if needed.
AGG_HOST = "agg-mega.shared.qa.akamai.com"

# Host where /a/bin/sql2 lives. If set (e.g. "akatest@198.18.71.15"), the query is run
# there over SSH. Set to "" or "local" to run sql2 on the current machine instead.
# Override at runtime with --query-host.
QUERY_HOST = "akatest@198.18.71.15"

def get_machines_in_region(region: str) -> list[dict]:
    """
    Runs sql2 against AGG_HOST. The sql2 binary lives on QUERY_HOST, so unless
    QUERY_HOST is local, the command is executed there over SSH:
        ssh <QUERY_HOST> '/a/bin/sql2 -q <AGG_HOST> "select * from machine_info_v2 where physregion=<region>"'
    Returns a list of dicts with at least 'ip' and 'hostname' keys.
    """
    query = f"select * from machine_info_v2 where physregion={region}"
    sql2_cmd = f'/a/bin/sql2 -q {AGG_HOST} "{query}"'

    run_local = QUERY_HOST in ("", "local")
    if run_local:
        cmd = ["/a/bin/sql2", "-q", AGG_HOST, query]
    else:
        # Run sql2 on the remote query host over SSH.
        cmd = SSH_OPTS + [QUERY_HOST, sql2_cmd]

    print(f"\n{BOLD}[1/3] Querying machines in region {region}...{RESET}")
    if run_local:
        info(f'Running: {sql2_cmd}')
    else:
        info(f'Running on {QUERY_HOST}: {sql2_cmd}')

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if result.returncode != 0:
            print(f"{RED}sql2 error: {result.stderr.strip() or result.stdout.strip()}{RESET}")
            sys.exit(1)

        machines = parse_sql2_output(result.stdout)
        ok(f"Found {len(machines)} machine(s) in region {region}")
        return machines

    except FileNotFoundError:
        if run_local:
            print(f"{RED}ERROR: /a/bin/sql2 not found on this host. "
                  f"Set --query-host akatest@198.18.71.15 or run on a host that has sql2.{RESET}")
        else:
            print(f"{RED}ERROR: ssh not found.{RESET}")
        sys.exit(1)
    except subprocess.TimeoutExpired:
        print(f"{RED}ERROR: sql2 query timed out.{RESET}")
        sys.exit(1)


def parse_sql2_output(raw: str) -> list[dict]:
    """
    Parses sql2 tabular output into a list of dicts.
    Assumes first line is headers, subsequent lines are data rows.
    Handles both whitespace-delimited and pipe-delimited output.
    """
    lines = [l for l in raw.strip().splitlines() if l.strip()]
    if not lines:
        return []

    # Detect delimiter
    if "|" in lines[0]:
        sep = r"\|"
        headers = [h.strip() for h in re.split(sep, lines[0]) if h.strip()]
        data_lines = lines[2:]  # skip header + separator line
    else:
        sep = None              # whitespace-delimited
        headers = lines[0].split()
        data_lines = lines[1:]

    machines = []
    for line in data_lines:
        # Skip separator lines made of dashes/pluses/pipes, possibly spaced out
        # (e.g. "----------  ----------  ----------" under the header row).
        if re.match(r"^[\s\-+|]+$", line):
            continue
        if sep == r"\|":
            values = [v.strip() for v in re.split(sep, line) if v.strip() != ""]
        else:
            values = line.split()

        if len(values) >= len(headers):
            row = dict(zip(headers, values))
            machines.append(row)

    # Normalise — ensure 'ip' key exists. machine_info_v2 names it 'machineip';
    # other tables may use 'ip', 'IP', 'ipaddr', etc.
    normalised = []
    for m in machines:
        ip_key = next((k for k in m if k.lower() in
                       ("machineip", "ip", "ipaddr", "ip_address", "address")), None)
        host_key = next((k for k in m if k.lower() in ("hostname", "host", "name")), None)
        if ip_key:
            normalised.append({
                "ip": m[ip_key],
                "hostname": m.get(host_key, m[ip_key]),
                **m
            })
    return normalised

# ─── Step 2: SSH Health Checks ───────────────────────────────────────────────
# SSH user for the target machines. Override with --user (e.g. --user akatest).
SSH_USER = "root"

SSH_OPTS = [
    "ssh",
    "-o", "StrictHostKeyChecking=no",
    "-o", "ConnectTimeout=10",
    "-o", "BatchMode=yes",          # fail fast if no key auth
]

def ssh_run(ip: str, cmd: str, timeout: int = 30) -> tuple[int, str, str]:
    """Runs a command on a remote host via SSH. Returns (returncode, stdout, stderr)."""
    full_cmd = SSH_OPTS + [f"{SSH_USER}@{ip}", cmd]
    try:
        r = subprocess.run(full_cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout.strip(), r.stderr.strip()
    except subprocess.TimeoutExpired:
        return -1, "", f"SSH timed out after {timeout}s"
    except Exception as e:
        return -1, "", str(e)


def check_machine(machine: dict, auto_fix: bool = True) -> MachineResult:
    ip = machine["ip"]
    result = MachineResult(ip=ip, hostname=machine.get("hostname", ip))

    # ── 2a. Check SUSPEND_FLAG and INSTALL_VERSION ──────────────────────────
    check_cmd = (
        'echo "INSTALL_VERSION=$(grep "^INSTALLVERS=" /a/etc/install.conf | cut -d= -f2)"; '
        'echo "SUSPEND_FLAG=$(/a/bin/tbl-fetch 0 ghostmon ghostinfo -r | awk \'/suspendflag/ {print $2}\')"'
    )
    rc, stdout, stderr = ssh_run(ip, check_cmd)

    if rc != 0:
        result.error = f"SSH failed: {stderr or 'unknown error'}"
        return result

    for line in stdout.splitlines():
        if line.startswith("INSTALL_VERSION="):
            result.install_version = line.split("=", 1)[1]
        elif line.startswith("SUSPEND_FLAG="):
            result.suspend_flag = line.split("=", 1)[1].strip()

    result.suspend_healthy = result.suspend_flag == "0"

    # ── 2b. Run akamai_run check ─────────────────────────────────────────────
    rc2, akamai_out, akamai_err = ssh_run(ip, "/a/sbin/akamai_run check akamai", timeout=60)

    if rc2 == -1:
        result.error += f" | akamai_run failed: {akamai_err}"
        return result

    result.akamai_checked = True
    unhealthy = parse_akamai_output(akamai_out)
    result.unhealthy_services = unhealthy
    result.akamai_healthy = len(unhealthy) == 0

    # ── 2c. Auto-fix sticky-stopped services ─────────────────────────────────
    recovered_services = set()
    if auto_fix:
        for (svc, state, reason) in unhealthy:
            if state.lower() != "not running" or not reason:
                continue

            # Split comma-separated stop reasons and unstickystop each one separately
            stop_reasons = [r.strip() for r in reason.split(",") if r.strip()]
            for sr in stop_reasons:
                fix_cmd = f"/a/sbin/akamai_run unstickystop {svc} -r {sr}"
                ssh_run(ip, fix_cmd)

            # Verify: re-run check for this specific service to confirm it's running
            verify_cmd = f"/a/sbin/akamai_run check {svc}"
            _, v_out, _ = ssh_run(ip, verify_cmd)
            if "not running" not in v_out.lower():
                result.fixed_services.append((svc, stop_reasons))
                recovered_services.add(svc)

    # Remove recovered services from unhealthy list and update health flag
    if recovered_services:
        result.unhealthy_services = [
            (svc, state, reason) for (svc, state, reason) in result.unhealthy_services
            if svc not in recovered_services
        ]
        result.akamai_healthy = len(result.unhealthy_services) == 0

    return result


def parse_akamai_output(output: str) -> list[tuple[str, str, str]]:
    """
    Parses akamai_run check output.
    Returns list of (service_name, state, stop_reason) for non-Running services.

    Example healthy line:  "webghost            : Running          [OK]"
    Example unhealthy:     "mdtagent            : Not running      [OK] (stop reasons: abhprasa_test)"
    """
    unhealthy = []
    for line in output.splitlines():
        # Match lines with service status
        m = re.match(r"^(\S[\w\s._-]*?)\s*:\s*(.+?)\s*\[", line)
        if not m:
            continue
        svc_name = m.group(1).strip()
        state_raw = m.group(2).strip()

        if state_raw.lower() == "running":
            continue  # healthy

        # Extract stop reason if present
        reason_match = re.search(r"\(stop reasons?:\s*([^)]+)\)", line, re.IGNORECASE)
        reason = reason_match.group(1).strip() if reason_match else ""

        unhealthy.append((svc_name, state_raw, reason))

    return unhealthy

# ─── Step 3: Report ───────────────────────────────────────────────────────────
def print_machine_report(r: MachineResult):
    label = f"{r.hostname} ({r.ip})"
    overall_healthy = r.suspend_healthy and r.akamai_healthy and not r.error

    if overall_healthy:
        print(f"\n  {GREEN}{BOLD}[HEALTHY]{RESET}  {label}")
    else:
        print(f"\n  {RED}{BOLD}[UNHEALTHY]{RESET}  {label}")

    if r.error:
        fail(f"Error: {r.error}")
        return

    if r.install_version:
        info(f"Install version : {r.install_version}")

    # Suspend flag
    if r.suspend_healthy:
        ok(f"SUSPEND_FLAG = {r.suspend_flag} (healthy)")
    else:
        flag_val = r.suspend_flag if r.suspend_flag is not None else "N/A"
        fail(f"SUSPEND_FLAG = {flag_val} (machine suspended / unhealthy)")

    # Akamai services
    if not r.akamai_checked:
        warn("akamai_run check was not executed")
    elif r.akamai_healthy:
        ok("All akamai services Running [OK]")
    else:
        fail(f"{len(r.unhealthy_services)} service(s) not in Running state:")
        for (svc, state, reason) in r.unhealthy_services:
            reason_str = f"  (stop reason: {reason})" if reason else ""
            fixed = any(f[0] == svc for f in r.fixed_services)
            marker = f"{GREEN}[FIXED]{RESET}" if fixed else f"{RED}[NOT FIXED]{RESET}"
            print(f"      {RED}• {svc:<25}{RESET} {state:<20}{reason_str}  {marker}")

    if r.fixed_services:
        for (svc, reasons) in r.fixed_services:
            for sr in reasons:
                ok(f"Auto-fixed: unstickystop {svc} -r {sr}")


def print_summary(results: list[MachineResult], region: str):
    total     = len(results)
    errored   = [r for r in results if r.error]
    healthy   = [r for r in results if not r.error and r.suspend_healthy and r.akamai_healthy]
    unhealthy = [r for r in results if not r.error and not (r.suspend_healthy and r.akamai_healthy)]

    print(f"\n{'═'*60}")
    print(f"{BOLD}  REGION {region} — SUMMARY{RESET}")
    print(f"{'═'*60}")
    print(f"  Total machines   : {total}")
    print(f"  {GREEN}Healthy          : {len(healthy)}{RESET}")
    print(f"  {RED}Unhealthy        : {len(unhealthy)}{RESET}")
    if errored:
        print(f"  {YELLOW}Unreachable/Error: {len(errored)}{RESET}")
    print(f"{'═'*60}\n")

    if unhealthy:
        print(f"{RED}{BOLD}  Unhealthy machines:{RESET}")
        for r in unhealthy:
            reasons = []
            if not r.suspend_healthy:
                reasons.append(f"suspend_flag={r.suspend_flag}")
            if not r.akamai_healthy:
                bad = ", ".join(s[0] for s in r.unhealthy_services)
                reasons.append(f"services: {bad}")
            print(f"    {RED}✖{RESET} {r.hostname} ({r.ip}) — {'; '.join(reasons)}")
        print()

    if errored:
        print(f"{YELLOW}{BOLD}  Unreachable machines:{RESET}")
        for r in errored:
            print(f"    {YELLOW}⚠{RESET} {r.hostname} ({r.ip}) — {r.error}")
        print()

# ─── HTML Report ──────────────────────────────────────────────────────────────
def _esc(value) -> str:
    """HTML-escape an arbitrary value (values come from remote commands)."""
    return html.escape(str(value if value is not None else ""))


def _machine_status(r: MachineResult) -> str:
    if r.error:
        return "error"
    if r.suspend_healthy and r.akamai_healthy:
        return "healthy"
    return "unhealthy"


def generate_html_report(results: list[MachineResult], region: str,
                         auto_fix: bool, path: str) -> str:
    """Writes a fully self-contained HTML report to `path` and returns the path."""
    generated = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    total     = len(results)
    healthy   = [r for r in results if _machine_status(r) == "healthy"]
    unhealthy = [r for r in results if _machine_status(r) == "unhealthy"]
    errored   = [r for r in results if _machine_status(r) == "error"]
    total_fixed = sum(len(r.fixed_services) for r in results)

    # Order: unhealthy first, then errors, then healthy (mirrors terminal report)
    ordered = sorted(results, key=lambda r: {"unhealthy": 0, "error": 1, "healthy": 2}[_machine_status(r)])

    cards = []
    for r in ordered:
        status = _machine_status(r)
        badge_text = {"healthy": "HEALTHY", "unhealthy": "UNHEALTHY", "error": "UNREACHABLE"}[status]

        rows = []
        if r.install_version:
            rows.append(f"""
            <div class="kv"><span class="k">Install version</span>
              <span class="v mono">{_esc(r.install_version)}</span></div>""")

        # Suspend flag row
        if r.error:
            pass  # error machines: skip detail rows, show the error block below
        else:
            if r.suspend_healthy:
                rows.append(f"""
                <div class="kv"><span class="k">SUSPEND_FLAG</span>
                  <span class="v"><span class="pill pill-ok">{_esc(r.suspend_flag)}</span> healthy</span></div>""")
            else:
                flag_val = r.suspend_flag if r.suspend_flag is not None else "N/A"
                rows.append(f"""
                <div class="kv"><span class="k">SUSPEND_FLAG</span>
                  <span class="v"><span class="pill pill-bad">{_esc(flag_val)}</span> machine suspended / unhealthy</span></div>""")

            # Akamai services row
            if not r.akamai_checked:
                rows.append("""
                <div class="kv"><span class="k">Akamai services</span>
                  <span class="v"><span class="pill pill-warn">SKIPPED</span> check not executed</span></div>""")
            elif r.akamai_healthy:
                rows.append("""
                <div class="kv"><span class="k">Akamai services</span>
                  <span class="v"><span class="pill pill-ok">ALL RUNNING</span></span></div>""")
            else:
                svc_rows = []
                for (svc, state, reason) in r.unhealthy_services:
                    fixed = any(f[0] == svc for f in r.fixed_services)
                    marker = '<span class="pill pill-ok">FIXED</span>' if fixed \
                             else '<span class="pill pill-bad">NOT FIXED</span>'
                    reason_html = f'<span class="reason">stop reason: {_esc(reason)}</span>' if reason else ""
                    svc_rows.append(f"""
                    <tr>
                      <td class="mono">{_esc(svc)}</td>
                      <td>{_esc(state)}</td>
                      <td>{reason_html}</td>
                      <td>{marker}</td>
                    </tr>""")
                rows.append(f"""
                <div class="kv"><span class="k">Akamai services</span>
                  <span class="v"><span class="pill pill-bad">{len(r.unhealthy_services)} NOT RUNNING</span></span></div>
                <table class="svc-table">
                  <thead><tr><th>Service</th><th>State</th><th>Reason</th><th>Fix</th></tr></thead>
                  <tbody>{''.join(svc_rows)}</tbody>
                </table>""")

            if r.fixed_services:
                fixed_items = "".join(
                    f'<li><span class="mono">unstickystop {_esc(svc)} -r {_esc(sr)}</span></li>'
                    for (svc, reasons) in r.fixed_services
                    for sr in reasons
                )
                rows.append(f"""
                <div class="fixed-block">
                  <div class="fixed-title">Auto-fixed services</div>
                  <ul>{fixed_items}</ul>
                </div>""")

        error_block = ""
        if r.error:
            error_block = f'<div class="error-block">{_esc(r.error)}</div>'

        cards.append(f"""
        <div class="card card-{status}">
          <div class="card-head">
            <div class="card-title">
              <span class="hostname">{_esc(r.hostname)}</span>
              {f'<span class="ip mono">{_esc(r.ip)}</span>' if r.hostname != r.ip else ''}
            </div>
            <span class="badge badge-{status}">{badge_text}</span>
          </div>
          <div class="card-body">
            {''.join(rows)}
            {error_block}
          </div>
        </div>""")

    fixed_summary = f'<div class="stat"><div class="num num-ok">{total_fixed}</div><div class="lbl">Auto-fixed</div></div>' if auto_fix else ""

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Region {_esc(region)} — Sanity Report</title>
<style>
  :root {{
    --bg: #0d1117; --panel: #161b22; --panel-2: #1c2230; --border: #30363d;
    --text: #e6edf3; --muted: #8b949e; --mono: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace;
    --ok: #2ea043; --bad: #f85149; --warn: #d29922; --accent: #58a6ff;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; background: var(--bg); color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    line-height: 1.5; padding: 32px 20px 64px;
  }}
  .wrap {{ max-width: 980px; margin: 0 auto; }}
  header.page {{ border-bottom: 1px solid var(--border); padding-bottom: 20px; margin-bottom: 24px; }}
  header.page h1 {{ margin: 0 0 4px; font-size: 24px; }}
  header.page .meta {{ color: var(--muted); font-size: 13px; }}
  header.page .meta span {{ margin-right: 16px; }}
  .mono {{ font-family: var(--mono); }}

  .stats {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 12px; margin-bottom: 32px; }}
  .stat {{ background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 16px; text-align: center; }}
  .stat .num {{ font-size: 30px; font-weight: 700; line-height: 1; }}
  .stat .lbl {{ color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: .04em; margin-top: 6px; }}
  .num-ok {{ color: var(--ok); }} .num-bad {{ color: var(--bad); }} .num-warn {{ color: var(--warn); }}

  .card {{ background: var(--panel); border: 1px solid var(--border); border-left-width: 4px; border-radius: 10px; margin-bottom: 16px; overflow: hidden; }}
  .card-healthy {{ border-left-color: var(--ok); }}
  .card-unhealthy {{ border-left-color: var(--bad); }}
  .card-error {{ border-left-color: var(--warn); }}
  .card-head {{ display: flex; align-items: center; justify-content: space-between; padding: 14px 18px; background: var(--panel-2); border-bottom: 1px solid var(--border); }}
  .card-title {{ display: flex; align-items: baseline; gap: 12px; flex-wrap: wrap; }}
  .hostname {{ font-size: 16px; font-weight: 600; }}
  .ip {{ color: var(--muted); font-size: 13px; }}
  .badge {{ font-size: 11px; font-weight: 700; letter-spacing: .05em; padding: 4px 10px; border-radius: 20px; }}
  .badge-healthy {{ background: rgba(46,160,67,.15); color: var(--ok); }}
  .badge-unhealthy {{ background: rgba(248,81,73,.15); color: var(--bad); }}
  .badge-error {{ background: rgba(210,153,34,.15); color: var(--warn); }}
  .card-body {{ padding: 14px 18px; }}

  .kv {{ display: flex; gap: 16px; padding: 6px 0; border-bottom: 1px dashed rgba(255,255,255,.05); }}
  .kv:last-of-type {{ border-bottom: none; }}
  .kv .k {{ color: var(--muted); min-width: 140px; font-size: 13px; }}
  .kv .v {{ font-size: 14px; }}

  .pill {{ font-family: var(--mono); font-size: 12px; padding: 2px 8px; border-radius: 6px; font-weight: 600; }}
  .pill-ok {{ background: rgba(46,160,67,.18); color: var(--ok); }}
  .pill-bad {{ background: rgba(248,81,73,.18); color: var(--bad); }}
  .pill-warn {{ background: rgba(210,153,34,.18); color: var(--warn); }}

  .svc-table {{ width: 100%; border-collapse: collapse; margin: 10px 0 6px; font-size: 13px; }}
  .svc-table th {{ text-align: left; color: var(--muted); font-weight: 500; padding: 6px 8px; border-bottom: 1px solid var(--border); font-size: 12px; }}
  .svc-table td {{ padding: 7px 8px; border-bottom: 1px solid rgba(255,255,255,.04); vertical-align: middle; }}
  .reason {{ color: var(--warn); font-family: var(--mono); font-size: 12px; }}

  .fixed-block {{ margin-top: 12px; background: rgba(46,160,67,.08); border: 1px solid rgba(46,160,67,.25); border-radius: 8px; padding: 10px 14px; }}
  .fixed-title {{ color: var(--ok); font-weight: 600; font-size: 13px; margin-bottom: 4px; }}
  .fixed-block ul {{ margin: 0; padding-left: 18px; }}
  .fixed-block li {{ font-size: 13px; padding: 1px 0; }}

  .error-block {{ background: rgba(210,153,34,.08); border: 1px solid rgba(210,153,34,.25); border-radius: 8px; padding: 10px 14px; color: var(--warn); font-family: var(--mono); font-size: 13px; }}

  footer.page {{ margin-top: 40px; color: var(--muted); font-size: 12px; text-align: center; }}
</style>
</head>
<body>
<div class="wrap">
  <header class="page">
    <h1>Region {_esc(region)} — Sanity Report</h1>
    <div class="meta">
      <span>Generated: {_esc(generated)}</span>
      <span>Auto-fix: {'ON' if auto_fix else 'OFF'}</span>
    </div>
  </header>

  <div class="stats">
    <div class="stat"><div class="num">{total}</div><div class="lbl">Total</div></div>
    <div class="stat"><div class="num num-ok">{len(healthy)}</div><div class="lbl">Healthy</div></div>
    <div class="stat"><div class="num num-bad">{len(unhealthy)}</div><div class="lbl">Unhealthy</div></div>
    <div class="stat"><div class="num num-warn">{len(errored)}</div><div class="lbl">Unreachable</div></div>
    {fixed_summary}
  </div>

  {''.join(cards)}

  <footer class="page">region_sanity_agent.py · {_esc(total)} machine(s) checked</footer>
</div>
</body>
</html>"""

    with open(path, "w", encoding="utf-8") as f:
        f.write(doc)
    return path

# ─── Per-region run ───────────────────────────────────────────────────────────
def run_region(region: str, auto_fix: bool, parallel: int,
               html_path: Optional[str] = None) -> list[MachineResult]:
    """Runs the full sanity pipeline for ONE region. Returns the results list."""
    print(f"\n{BOLD}{'═'*60}")
    print(f"  REGION SANITY AGENT  —  Region: {region}")
    print(f"  Auto-fix: {'ON' if auto_fix else 'OFF'}   Workers: {parallel}")
    print(f"{'═'*60}{RESET}")

    # ── Step 1: Get machines ────────────────────────────────────────────────
    machines = get_machines_in_region(region)
    if not machines:
        warn(f"No machines found in region {region}.")
        return []

    # ── Step 2: Check each machine in parallel ──────────────────────────────
    print(f"\n{BOLD}[2/3] Checking {len(machines)} machine(s)... (parallel={parallel}){RESET}")
    results: list[MachineResult] = []

    with ThreadPoolExecutor(max_workers=parallel) as pool:
        futures = {pool.submit(check_machine, m, auto_fix): m for m in machines}
        for i, future in enumerate(as_completed(futures), 1):
            m = futures[future]
            r = future.result()
            results.append(r)
            status = f"{GREEN}OK{RESET}" if (r.suspend_healthy and r.akamai_healthy and not r.error) \
                     else f"{RED}FAIL{RESET}"
            print(f"  [{i}/{len(machines)}] {m.get('hostname', m['ip'])} ({m['ip']}) ... {status}")

    # ── Step 3: Detailed report ─────────────────────────────────────────────
    print(f"\n{BOLD}[3/3] Detailed Report{RESET}")
    print("─" * 60)

    # Sort: unhealthy first, then errors, then healthy
    results.sort(key=lambda r: (
        0 if r.error else (1 if not (r.suspend_healthy and r.akamai_healthy) else 2)
    ))
    for r in results:
        print_machine_report(r)

    print_summary(results, region)

    # ── Optional HTML report ────────────────────────────────────────────────
    if html_path:
        try:
            written = generate_html_report(results, region, auto_fix, html_path)
            ok(f"HTML report written to {written}")
        except OSError as e:
            fail(f"Could not write HTML report: {e}")

    return results


def print_usage():
    print(f"\n{BOLD}Usage:{RESET}  python3 region_sanity_agent.py [region ...] [--no-fix] [--parallel N] [--html]\n")
    print("  region ...     One or more region numbers, e.g. 63016 63017 63018")
    print("                 If omitted, you'll be prompted to enter them.")
    print("  --no-fix       Don't auto-fix sticky-stopped services")
    print("  --parallel N   Number of parallel SSH workers (default: 10)")
    print("  --user NAME    SSH user for target machines (default: root)")
    print("  --query-host H Host where sql2 runs, e.g. akatest@198.18.71.15.")
    print("                 Use 'local' to run sql2 on this machine.")
    print("  --html         Write an HTML report per region")
    print("                 (region_<region>_report.html)\n")
    print(f"{BOLD}Examples:{RESET}")
    print("  python3 region_sanity_agent.py 63016")
    print("  python3 region_sanity_agent.py 63016 63017 63018 --html")
    print("  python3 region_sanity_agent.py            # interactive prompt\n")


# ─── Main ─────────────────────────────────────────────────────────────────────
def main():
    args = sys.argv[1:]

    if "-h" in args or "--help" in args:
        print_usage()
        sys.exit(0)

    # ── Parse flags ─────────────────────────────────────────────────────────
    global SSH_USER, QUERY_HOST
    auto_fix    = "--no-fix" not in args
    html_enable = "--html" in args
    parallel    = 10
    for i, arg in enumerate(args):
        if arg == "--parallel" and i + 1 < len(args):
            try:
                parallel = int(args[i + 1])
            except ValueError:
                print(f"{RED}--parallel expects a number, got '{args[i + 1]}'{RESET}")
                sys.exit(1)
        if arg == "--user" and i + 1 < len(args):
            SSH_USER = args[i + 1]
        if arg == "--query-host" and i + 1 < len(args):
            QUERY_HOST = args[i + 1]

    # ── Collect regions (everything that isn't a flag or a flag's value) ─────
    regions = []
    skip_next = False
    for arg in args:
        if skip_next:
            skip_next = False
            continue
        if arg in ("--parallel", "--user", "--query-host"):
            skip_next = True            # next token is this flag's value, not a region
            continue
        if arg.startswith("--"):
            continue
        regions.append(arg)

    # ── Interactive prompt if no regions were given ──────────────────────────
    if not regions:
        print(f"\n{BOLD}{CYAN}Region Sanity Agent{RESET}")
        try:
            entered = input("  Enter region number(s), space- or comma-separated: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            sys.exit(1)
        regions = [r for r in re.split(r"[,\s]+", entered) if r]
        if not regions:
            warn("No region entered. Exiting.")
            sys.exit(1)

    # ── Run each region ──────────────────────────────────────────────────────
    import os
    reports_dir = "reports"
    if html_enable:
        os.makedirs(reports_dir, exist_ok=True)

    overall_healthy = True
    any_results = False
    for region in regions:
        html_path = os.path.join(reports_dir, f"region_{region}_report.html") if html_enable else None
        results = run_region(region, auto_fix, parallel, html_path)
        if results:
            any_results = True
            if not all(r.suspend_healthy and r.akamai_healthy and not r.error for r in results):
                overall_healthy = False

    if len(regions) > 1:
        verdict = f"{GREEN}ALL HEALTHY" if (overall_healthy and any_results) else f"{RED}ISSUES FOUND"
        print(f"\n{BOLD}{'═'*60}")
        print(f"  Finished {len(regions)} region(s): {', '.join(regions)}")
        print(f"  Overall: {verdict}{RESET}")
        print(f"{BOLD}{'═'*60}{RESET}\n")

    # Exit code: 0 if everything healthy, 1 otherwise
    sys.exit(0 if (overall_healthy and any_results) else 1)


if __name__ == "__main__":
    main()