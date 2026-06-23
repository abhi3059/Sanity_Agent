from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory, url_for

from src.bot import HELP_TEXT
from src.handlers.health_check_handler import REPORTS_DIR, format_health_response, handle_health_check
from src.utils.command_parser import parse_command


app = Flask(__name__)


HTML_PAGE = r"""<!doctype html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Region Sanity Agent Chatbot</title>
    <style>
        :root {
            color-scheme: light;
            --ink: #17201c;
            --muted: #64726c;
            --paper: #f7f4ed;
            --panel: #fffdf8;
            --line: #d9d1c3;
            --accent: #126a5a;
            --accent-strong: #0d4d42;
            --error: #9d2d20;
        }

        * {
            box-sizing: border-box;
        }

        body {
            margin: 0;
            min-height: 100vh;
            color: var(--ink);
            background:
                radial-gradient(circle at top left, rgba(18, 106, 90, 0.14), transparent 30rem),
                linear-gradient(135deg, #f7f4ed 0%, #edf1e8 100%);
            font-family: Georgia, "Times New Roman", serif;
        }

        main {
            width: min(1180px, calc(100vw - 32px));
            margin: 0 auto;
            padding: 48px 0;
        }

        h1 {
            margin: 0 0 10px;
            font-size: clamp(2rem, 5vw, 4.75rem);
            line-height: 0.95;
            font-weight: 700;
            letter-spacing: 0;
        }

        .subtitle {
            margin: 0 0 28px;
            color: var(--muted);
            font: 1rem/1.5 "Trebuchet MS", Verdana, sans-serif;
            max-width: 660px;
        }

        .workspace {
            display: grid;
            grid-template-columns: minmax(0, 1fr) 320px;
            align-items: start;
            gap: 18px;
        }

        .chat {
            display: grid;
            gap: 14px;
            background: var(--panel);
            border: 1px solid var(--line);
            border-radius: 8px;
            padding: 18px;
            box-shadow: 0 18px 60px rgba(30, 24, 13, 0.12);
        }

        .messages {
            min-height: 320px;
            max-height: 58vh;
            overflow-y: auto;
            display: grid;
            align-content: start;
            gap: 12px;
            padding: 4px;
        }

        .message {
            width: min(100%, 760px);
            padding: 12px 14px;
            border-radius: 8px;
            white-space: pre-wrap;
            overflow-wrap: anywhere;
            font: 0.95rem/1.45 "Trebuchet MS", Verdana, sans-serif;
        }

        .message.user {
            justify-self: end;
            color: #ffffff;
            background: var(--accent);
        }

        .message.bot {
            justify-self: start;
            background: #f1eadf;
            border: 1px solid var(--line);
        }

        .message.error {
            color: var(--error);
        }

        .reports-panel {
            display: grid;
            gap: 10px;
            background: var(--panel);
            border: 1px solid var(--line);
            border-radius: 8px;
            padding: 18px;
            box-shadow: 0 18px 60px rgba(30, 24, 13, 0.10);
            font: 0.95rem/1.45 "Trebuchet MS", Verdana, sans-serif;
        }

        .reports-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 12px;
        }

        .reports-header h2 {
            margin: 0;
            font: 700 1rem/1.2 "Trebuchet MS", Verdana, sans-serif;
        }

        .reports-list {
            display: grid;
            gap: 8px;
            margin: 0;
            padding: 0;
            list-style: none;
            overflow-wrap: anywhere;
        }

        .reports-list a,
        .message a {
            color: var(--accent-strong);
            font-weight: 700;
        }

        .small-button {
            min-height: 34px;
            padding: 0 12px;
            color: var(--accent-strong);
            background: #e5f0eb;
            border: 1px solid rgba(18, 106, 90, 0.28);
        }

        .small-button:hover,
        .small-button:focus-visible {
            color: #ffffff;
            background: var(--accent);
        }

        form {
            display: grid;
            grid-template-columns: 1fr auto;
            gap: 10px;
        }

        input {
            min-width: 0;
            border: 1px solid var(--line);
            border-radius: 8px;
            padding: 13px 14px;
            color: var(--ink);
            background: #ffffff;
            font: 1rem/1.2 "Trebuchet MS", Verdana, sans-serif;
        }

        button {
            border: 0;
            border-radius: 8px;
            padding: 0 18px;
            color: #ffffff;
            background: var(--accent);
            font: 700 0.95rem/1 "Trebuchet MS", Verdana, sans-serif;
            cursor: pointer;
        }

        button:hover,
        button:focus-visible {
            background: var(--accent-strong);
        }

        button:disabled {
            opacity: 0.65;
            cursor: wait;
        }

        @media (max-width: 640px) {
            main {
                width: min(100vw - 20px, 920px);
                padding: 24px 0;
            }

            .workspace {
                grid-template-columns: 1fr;
            }

            .chat {
                padding: 12px;
            }

            .reports-panel {
                padding: 12px;
            }

            form {
                grid-template-columns: 1fr;
            }

            button {
                min-height: 44px;
            }
        }
    </style>
</head>
<body>
    <main>
        <h1>Region Sanity Agent</h1>
        <p class="subtitle">Report-only mode is the default. Use <strong>--fix</strong> only when you intentionally want the sanity script to auto-fix stopped services.</p>

        <div class="workspace">
            <section class="chat" aria-label="Chatbot">
                <div class="messages" id="messages" aria-live="polite">
                    <div class="message bot">Commands: /sanity &lt;region&gt; [--no-fix|--fix] [--parallel N], /health check &lt;region&gt;</div>
                </div>

                <form id="chat-form">
                    <input id="command" name="command" autocomplete="off" placeholder="/sanity 63096" aria-label="Command" required>
                    <button id="send" type="submit">Run</button>
                </form>
            </section>

            <aside class="reports-panel" aria-label="Available reports">
                <div class="reports-header">
                    <h2>Available Reports</h2>
                    <button class="small-button" id="refresh-reports" type="button">Refresh</button>
                </div>
                <ul class="reports-list" id="reports-list">
                    <li>Loading reports...</li>
                </ul>
            </aside>
        </div>
    </main>

    <script>
        const form = document.querySelector('#chat-form');
        const input = document.querySelector('#command');
        const send = document.querySelector('#send');
        const messages = document.querySelector('#messages');
        const reportsList = document.querySelector('#reports-list');
        const refreshReports = document.querySelector('#refresh-reports');

        function appendMessage(text, type, reportUrl) {
            const message = document.createElement('div');
            message.className = `message ${type}`;
            message.textContent = text;

            if (reportUrl) {
                const link = document.createElement('a');
                link.href = reportUrl;
                link.target = '_blank';
                link.rel = 'noopener noreferrer';
                link.textContent = 'Open HTML report';
                message.appendChild(document.createElement('br'));
                message.appendChild(link);
            }

            messages.appendChild(message);
            messages.scrollTop = messages.scrollHeight;
        }

        function regionFromCommand(command) {
            const match = command.match(/(?:^|\s)(\d+)(?:\s|$)/);
            return match ? match[1] : null;
        }

        function isRunnableCommand(command) {
            const parts = command.trim().split(/\s+/);
            if (parts.length < 2) {
                return false;
            }

            const commandName = parts[0].toLowerCase().replace(/^\/+/, '');
            if (!['sanity', 'health', 'check'].includes(commandName)) {
                return false;
            }

            let regionIndex = 1;
            if ((commandName === 'health' && parts[1]?.toLowerCase() === 'check') ||
                (commandName === 'check' && parts[1]?.toLowerCase() === 'health')) {
                regionIndex = 2;
            }

            return /^\d+$/.test(parts[regionIndex] || '');
        }

        function delay(milliseconds) {
            return new Promise((resolve) => window.setTimeout(resolve, milliseconds));
        }

        function appendMachineList(machines) {
            if (!machines || machines.length === 0) {
                appendMessage('IPs/machines available: none found in the report.', 'bot');
                return;
            }

            appendMessage(`IPs/machines available (${machines.length}):\n${machines.map((machine) => `- ${machine}`).join('\n')}`, 'bot');
        }

        function showGenericInvalidCommandMessage() {
            appendMessage('I could not understand that command. Use /sanity <region> or /health check <region>.', 'bot error');
        }

        async function showInitialProgress(command) {
            const region = regionFromCommand(command);
            const suffix = region ? ` for region ${region}` : '';
            const progressMessages = [
                `Reading the command${suffix}...`,
                `Getting all IPs/machines available${suffix}...`,
            ];

            for (const message of progressMessages) {
                appendMessage(message, 'bot');
                await delay(650);
            }
        }

        async function showFinalProgress(command, machines) {
            const region = regionFromCommand(command);
            const suffix = region ? ` for region ${region}` : '';

            appendMachineList(machines);
            await delay(650);
            appendMessage(`Checking the status of each IP/machine${suffix}...`, 'bot');
            await delay(650);
            appendMessage('Preparing the HTML report and final summary...', 'bot');
            await delay(650);
        }

        async function loadReports() {
            reportsList.replaceChildren();
            const loading = document.createElement('li');
            loading.textContent = 'Loading reports...';
            reportsList.appendChild(loading);

            try {
                const response = await fetch('/api/reports');
                const payload = await response.json();
                reportsList.replaceChildren();

                if (!payload.reports || payload.reports.length === 0) {
                    const empty = document.createElement('li');
                    empty.textContent = 'No reports found yet.';
                    reportsList.appendChild(empty);
                    return;
                }

                payload.reports.forEach((report) => {
                    const item = document.createElement('li');
                    const link = document.createElement('a');
                    link.href = report.url;
                    link.target = '_blank';
                    link.rel = 'noopener noreferrer';
                    link.textContent = report.name;
                    item.appendChild(link);
                    reportsList.appendChild(item);
                });
            } catch (error) {
                reportsList.replaceChildren();
                const item = document.createElement('li');
                item.textContent = `Could not load reports. ${error}`;
                reportsList.appendChild(item);
            }
        }

        form.addEventListener('submit', async (event) => {
            event.preventDefault();
            const command = input.value.trim();
            if (!command) {
                return;
            }

            appendMessage(command, 'user');
            input.value = '';
            input.focus();

            if (!isRunnableCommand(command)) {
                showGenericInvalidCommandMessage();
                return;
            }

            send.disabled = true;
            const initialProgressDone = showInitialProgress(command);

            try {
                const response = await fetch('/api/chat', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ command }),
                });
                const payload = await response.json();
                await initialProgressDone;
                await showFinalProgress(command, payload.machines || []);
                appendMessage(payload.response || 'No response received.', response.ok ? 'bot' : 'bot error', payload.report_url);
                await loadReports();
            } catch (error) {
                appendMessage(`Could not reach the chatbot server. ${error}`, 'bot error');
            } finally {
                send.disabled = false;
            }
        });

        refreshReports.addEventListener('click', loadReports);
        loadReports();
    </script>
</body>
</html>
"""


@app.get("/")
def index():
    return HTML_PAGE


@app.get("/reports/<path:filename>")
def report_file(filename):
    return send_from_directory(REPORTS_DIR, filename)


@app.get("/api/reports")
def reports():
    report_files = sorted(
        REPORTS_DIR.glob("region_*_report.html"),
        key=lambda report_path: report_path.stat().st_mtime,
        reverse=True,
    )
    return jsonify(
        {
            "reports": [
                {
                    "name": report_path.name,
                    "url": url_for("report_file", filename=report_path.name),
                }
                for report_path in report_files
                if report_path.is_file()
            ]
        }
    )


@app.post("/api/chat")
def chat():
    payload = request.get_json(silent=True) or {}
    command = str(payload.get("command", "")).strip()
    if command.lower().lstrip("/") in {"help", "?"}:
        return jsonify({"response": HELP_TEXT})
    if command.lower().lstrip("/") in {"quit", "exit"}:
        return jsonify({"response": "Close this browser tab to leave the chatbot."})

    parsed = parse_command(command)
    if parsed.get("error"):
        return jsonify({"response": "I could not understand that command. Use /sanity <region> or /health check <region>."})

    report = handle_health_check(parsed)
    payload = {"response": format_health_response(report), "machines": report.get("machines", [])}
    report_path = report.get("report_path")
    if report_path:
        payload["report_url"] = url_for("report_file", filename=Path(report_path).name)
    return jsonify(payload)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)