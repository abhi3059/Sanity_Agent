import re
import subprocess
from html.parser import HTMLParser
from pathlib import Path


CHATBOT_ROOT = Path(__file__).resolve().parents[2]
WORKSPACE_ROOT = CHATBOT_ROOT.parents[1]
SANITY_SCRIPT = WORKSPACE_ROOT / "region_sanity_agent.py"
REPORTS_DIR = WORKSPACE_ROOT / "reports"


class SanityReportParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stats = []
        self.cards = []
        self._current_card = None
        self._current_label = None
        self._current_service = None
        self._capture = None
        self._buffer = []
        self._in_service_table = False
        self._service_column = -1

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = set(attrs.get("class", "").split())

        if tag == "div" and "num" in classes:
            self._start_capture("stat")
        elif tag == "span" and "hostname" in classes:
            self._start_capture("hostname")
        elif tag == "span" and "badge" in classes:
            self._start_capture("status")
        elif tag == "span" and "k" in classes:
            self._start_capture("label")
        elif tag == "span" and "v" in classes and self._current_label:
            self._start_capture("value")
        elif tag == "table" and "svc-table" in classes:
            self._in_service_table = True
        elif tag == "td" and self._in_service_table:
            self._service_column += 1
            self._start_capture("service-cell")

    def handle_endtag(self, tag):
        if tag == "div" and self._capture == "stat":
            self.stats.append(self._finish_capture())
        elif tag == "span" and self._capture == "hostname":
            self._current_card = {"host": self._finish_capture(), "services": []}
            self.cards.append(self._current_card)
        elif tag == "span" and self._capture == "status":
            if self._current_card is not None:
                self._current_card["status"] = self._finish_capture().lower()
        elif tag == "span" and self._capture == "label":
            self._current_label = self._finish_capture()
        elif tag == "span" and self._capture == "value":
            if self._current_card is not None and self._current_label:
                self._current_card[self._current_label] = " ".join(self._finish_capture().split())
            self._current_label = None
        elif tag == "td" and self._capture == "service-cell":
            value = " ".join(self._finish_capture().split())
            self._record_service_cell(value)
        elif tag == "tr" and self._current_service:
            if self._current_card is not None:
                self._current_card["services"].append(self._current_service)
            self._current_service = None
            self._service_column = -1
        elif tag == "table" and self._in_service_table:
            self._in_service_table = False
            self._service_column = -1

    def handle_data(self, data):
        if self._capture:
            self._buffer.append(data)

    def _start_capture(self, capture_type):
        self._capture = capture_type
        self._buffer = []

    def _finish_capture(self):
        value = "".join(self._buffer).strip()
        self._capture = None
        self._buffer = []
        return value

    def _record_service_cell(self, value):
        if not value:
            return
        if self._current_service is None:
            self._current_service = {}
        if self._service_column == 0:
            self._current_service["service"] = value
        elif self._service_column == 1:
            self._current_service["state"] = value
        elif self._service_column == 2:
            self._current_service["reason"] = value
        elif self._service_column == 3:
            self._current_service["fix"] = value


def build_sanity_command(parsed_command):
    regions = parsed_command.get("regions") or [parsed_command["region"]]
    command = ["python3", str(SANITY_SCRIPT), *regions, "--html"]
    if parsed_command.get("no_fix", True):
        command.append("--no-fix")
    if parsed_command.get("parallel"):
        command.extend(["--parallel", str(parsed_command["parallel"])])
    return command


def _relative_report_path(region):
    return Path("reports") / f"region_{region}_report.html"


def _empty_region_report(region):
    return {
        "region": region,
        "total": 0,
        "healthy": 0,
        "unhealthy": 0,
        "unreachable": 0,
        "machines": [],
        "unhealthy_machines": [],
    }


def _combine_region_reports(regions):
    combined = {
        "region": ",".join(regions),
        "regions": regions,
        "total": 0,
        "healthy": 0,
        "unhealthy": 0,
        "unreachable": 0,
        "machines": [],
        "unhealthy_machines": [],
        "report_paths": [],
    }

    for region in regions:
        report_path = REPORTS_DIR / f"region_{region}_report.html"
        region_report = parse_report(report_path) if report_path.exists() else _empty_region_report(region)
        combined["total"] += region_report.get("total", 0)
        combined["healthy"] += region_report.get("healthy", 0)
        combined["unhealthy"] += region_report.get("unhealthy", 0)
        combined["unreachable"] += region_report.get("unreachable", 0)
        combined["machines"].extend(region_report.get("machines", []))
        combined["unhealthy_machines"].extend(
            {**machine, "region": region} for machine in region_report.get("unhealthy_machines", [])
        )
        combined["report_paths"].append(str(_relative_report_path(region)))

    return combined


def handle_health_check(parsed_command, runner=subprocess.run):
    if isinstance(parsed_command, str):
        return {"error": "handle_health_check expects a parsed command dictionary"}
    if parsed_command.get("action") != "health_check":
        return {"error": "Unsupported command"}

    regions = parsed_command.get("regions") or [parsed_command["region"]]
    region = regions[0]
    command = build_sanity_command(parsed_command)

    try:
        result = runner(
            command,
            cwd=str(WORKSPACE_ROOT),
            capture_output=True,
            text=True,
            timeout=1800,
        )
    except FileNotFoundError as exc:
        return {"error": f"Could not start sanity check: {exc}"}
    except subprocess.TimeoutExpired:
        return {"error": f"Sanity check for region {region} timed out"}

    if len(regions) == 1:
        report_path = REPORTS_DIR / f"region_{region}_report.html"
        report = parse_report(report_path) if report_path.exists() else parse_output(result.stdout)
        report_path_payload = str(report_path.relative_to(WORKSPACE_ROOT))
    else:
        report = _combine_region_reports(regions)
        report_path_payload = None

    report.update(
        {
            "region": report.get("region", region),
            "regions": regions,
            "exit_code": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "auto_fix": not parsed_command.get("no_fix", True),
        }
    )
    if report_path_payload:
        report["report_path"] = report_path_payload

    if result.returncode not in (0, 1):
        report["error"] = result.stderr.strip() or result.stdout.strip() or "Sanity check failed"

    return report


def parse_report(report_path):
    parser = SanityReportParser()
    parser.feed(report_path.read_text(encoding="utf-8"))
    stats = [int(value) for value in parser.stats[:4] if value.isdigit()]
    total, healthy, unhealthy, unreachable = (stats + [0, 0, 0, 0])[:4]
    machines = [card.get("host") for card in parser.cards if card.get("host")]
    unhealthy_machines = [card for card in parser.cards if card.get("status") == "unhealthy"]

    return {
        "total": total,
        "healthy": healthy,
        "unhealthy": unhealthy,
        "unreachable": unreachable,
        "machines": machines,
        "unhealthy_machines": unhealthy_machines,
    }


def parse_output(output):
    def number_for(label):
        match = re.search(rf"{label}\s*:\s*(\d+)", output, re.IGNORECASE)
        return int(match.group(1)) if match else 0

    return {
        "total": number_for("Total machines"),
        "healthy": number_for("Healthy"),
        "unhealthy": number_for("Unhealthy"),
        "unreachable": number_for("Unreachable"),
        "machines": [],
        "unhealthy_machines": [],
    }


def format_health_response(report):
    if report.get("error"):
        return f"Could not run sanity check.\n\n{report['error']}"

    regions = report.get("regions") or [report["region"]]
    region_label = ", ".join(regions)
    lines = [
        f"Region {region_label} sanity check complete.",
        "",
        f"Total: {report['total']}",
        f"Healthy: {report['healthy']}",
        f"Unhealthy: {report['unhealthy']}",
        f"Unreachable: {report['unreachable']}",
        f"Auto-fix: {'ON' if report.get('auto_fix') else 'OFF'}",
    ]

    unhealthy_machines = report.get("unhealthy_machines", [])
    if unhealthy_machines:
        lines.extend(["", "Unhealthy machines:"])
        for machine in unhealthy_machines:
            services = machine.get("services", [])
            if services:
                service_details = ", ".join(
                    f"{service.get('service')} {service.get('state', '').lower()} ({service.get('reason', 'no reason')})"
                    for service in services
                )
            else:
                service_details = "see report"
            region_prefix = f"region {machine['region']} " if machine.get("region") else ""
            lines.append(f"- {region_prefix}{machine.get('host')}: {service_details}")

    if report.get("report_paths"):
        lines.extend(["", "Reports:"])
        lines.extend(f"- {report_path}" for report_path in report["report_paths"])
    else:
        lines.extend(["", f"Report: {report['report_path']}"])
    return "\n".join(lines)
