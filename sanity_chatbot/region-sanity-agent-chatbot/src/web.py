from pathlib import Path

from flask import Flask, Response, jsonify, request, send_from_directory, url_for

from src.bot import HELP_TEXT
from src.handlers.db_connection import (
    DBConnectionError,
    connection_name,
    is_mysql_connection,
    is_postgres_connection,
    is_query2_connection,
    describe_database_tables,
    list_database_tables,
    preview_database_table,
    query_database_tables,
    test_database_connection,
    validate_database_tables,
)
from src.handlers.db_validation_handler import (
    DBValidationError,
    VALIDATION_HISTORY,
    describe_tables,
    export_validation_report_html,
    generate_ai_query,
    list_tables,
    preview_table,
    query_tables,
    run_select_sql,
    validate_tables,
)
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
            --ink: #123123;
            --muted: #587163;
            --text-secondary: #456456;
            --paper: #f5fbf7;
            --panel: #ffffff;
            --sidebar: #f0f8f3;
            --card: #ffffff;
            --card-elevated: #f8fdf9;
            --line: #d8eadf;
            --divider: #d8eadf;
            --accent: #15803d;
            --accent-strong: #166534;
            --success: #16a34a;
            --warning: #ca8a04;
            --error: #dc2626;
            --info: #0f766e;
            --shadow: 0 12px 28px rgba(21, 128, 61, 0.08);
            --soft-shadow: 0 8px 18px rgba(21, 128, 61, 0.08);
            --radius: 16px;
            --mono: "JetBrains Mono", "SFMono-Regular", Consolas, monospace;
        }

        * {
            box-sizing: border-box;
        }

        body {
            margin: 0;
            min-height: 100vh;
            color: var(--ink);
            background: linear-gradient(180deg, #f7fcf8 0%, #eef8f1 100%);
            font-family: Inter, "Aptos", "Segoe UI", sans-serif;
        }

        main {
            width: min(1320px, calc(100vw - 24px));
            margin: 0 auto;
            padding: 22px 0 28px;
        }

        h1 {
            margin: 0 0 8px;
            font-size: 30px;
            line-height: 1.1;
            font-weight: 760;
            letter-spacing: 0;
        }

        .subtitle {
            margin: 0;
            color: var(--text-secondary);
            font: 14px/1.55 Inter, Geist, sans-serif;
            max-width: 860px;
        }

        .platform-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 16px;
            margin-bottom: 14px;
            padding: 4px 2px;
        }

        .status-strip {
            display: flex;
            flex-wrap: wrap;
            gap: 10px;
        }

        .status-pill,
        .tool-card {
            background: var(--panel);
            box-shadow: var(--soft-shadow);
        }

        .status-pill {
            min-height: 36px;
            display: inline-flex;
            align-items: center;
            gap: 8px;
            padding: 0 12px;
            border-radius: 999px;
            color: var(--text-secondary);
            border: 1px solid var(--divider);
            font-size: 13px;
            font-weight: 680;
        }

        .status-dot {
            width: 8px;
            height: 8px;
            border-radius: 999px;
            background: var(--success);
            box-shadow: 0 0 0 4px rgba(34, 197, 94, 0.14);
        }

        .workspace {
            display: grid;
            grid-template-columns: minmax(0, 1fr) 320px;
            align-items: start;
            gap: 18px;
        }

        .tabs {
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
            margin: 0 0 12px;
            font: 700 13px/1 Inter, Geist, sans-serif;
        }

        .tab-button {
            min-height: 40px;
            color: var(--accent-strong);
            background: #ffffff;
            border: 1px solid var(--line);
        }

        .tab-button.active,
        .tab-button:hover,
        .tab-button:focus-visible {
            color: #ffffff;
            background: var(--accent);
            border-color: var(--accent);
        }

        .tab-panel {
            display: none;
        }

        .tab-panel.active {
            display: block;
        }

        .db-shell {
            display: grid;
            grid-template-columns: 240px minmax(760px, 1fr) 320px;
            align-items: start;
            gap: 18px;
            min-height: 0;
        }

        .app-sidebar,
        .workbench,
        .context-panel,
        .reports-panel,
        .chat {
            background: var(--panel);
            border: 1px solid var(--line);
            box-shadow: var(--soft-shadow);
        }

        .app-sidebar {
            position: sticky;
            top: 18px;
            max-height: calc(100vh - 36px);
            display: grid;
            gap: 14px;
            padding: 16px;
            border-radius: 18px;
            background: var(--sidebar);
            overflow: hidden;
        }

        .table-sidebar {
            position: sticky;
            top: 18px;
            max-height: calc(100vh - 36px);
            overflow: hidden;
        }

        .brand-lockup {
            display: flex;
            align-items: center;
            gap: 10px;
        }

        .brand-mark {
            width: 36px;
            height: 36px;
            display: grid;
            place-items: center;
            border-radius: 12px;
            color: #ffffff;
            background: var(--accent);
            box-shadow: 0 10px 24px rgba(21, 128, 61, 0.2);
        }

        .brand-lockup strong {
            display: block;
            font-size: 14px;
            letter-spacing: 0;
        }

        .brand-lockup span {
            display: block;
            color: var(--muted);
            font-size: 12px;
        }

        .sidebar-group {
            display: grid;
            gap: 8px;
        }

        .sidebar-label {
            color: var(--muted);
            font-size: 11px;
            font-weight: 760;
            letter-spacing: 0.08em;
            text-transform: uppercase;
        }

        .sidebar-bottom {
            display: grid;
            gap: 10px;
            padding-top: 12px;
            border-top: 1px solid var(--line);
        }

        .user-chip,
        .connection-health {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 10px;
            padding: 10px;
            border: 1px solid var(--line);
            border-radius: 14px;
            background: #ffffff;
        }

        .user-chip strong,
        .connection-health strong {
            font-size: 13px;
        }

        .workbench {
            min-width: 0;
            display: block;
            padding: 0;
            border-radius: 18px;
        }

        .workbench-topbar {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 14px;
            padding-bottom: 12px;
            border-bottom: 1px solid var(--divider);
        }

        .workspace-tabs {
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
        }

        .workspace-tabs button {
            min-height: 34px;
            padding: 0 12px;
            color: var(--text-secondary);
            background: rgba(15, 23, 42, 0.66);
            border: 1px solid var(--divider);
            border-radius: 999px;
            font-size: 13px;
        }

        .workspace-tabs button:hover,
        .workspace-tabs button:focus-visible,
        .workspace-tabs button.active {
            color: #ffffff;
            background: rgba(59, 130, 246, 0.18);
            border-color: rgba(59, 130, 246, 0.46);
        }

        .command-search {
            width: min(320px, 100%);
            min-height: 36px;
            padding: 9px 12px;
            font-size: 13px;
            background: rgba(15, 23, 42, 0.72);
        }

        .chat {
            display: grid;
            gap: 14px;
            border-radius: 18px;
            padding: 22px;
        }

        .messages {
            min-height: 320px;
            max-height: 64vh;
            overflow-y: auto;
            display: grid;
            align-content: start;
            gap: 12px;
            padding: 4px;
        }

        #db-panel .chat {
            min-height: 0;
        }

        #db-messages {
            min-height: 680px;
            max-height: calc(100vh - 190px);
            padding-right: 8px;
        }

        #db-messages .message.bot {
            width: 100%;
            max-width: none;
        }

        #db-messages .message.user {
            max-width: min(86%, 760px);
        }

        .message {
            width: min(100%, 980px);
            padding: 14px 16px;
            border-radius: 16px;
            white-space: pre-wrap;
            overflow-wrap: anywhere;
            font: 14px/1.48 Inter, Geist, sans-serif;
            animation: fadeIn 180ms ease-out;
        }

        .message.user {
            justify-self: end;
            color: #ffffff;
            background: var(--accent);
        }

        .message.bot {
            justify-self: start;
            background: #ffffff;
            border: 1px solid var(--line);
            box-shadow: var(--soft-shadow);
        }

        .message.error {
            color: var(--error);
        }

        .db-card {
            display: grid;
            gap: 16px;
            padding: 16px;
            border: 1px solid var(--line);
            border-radius: var(--radius);
            background: #ffffff;
            box-shadow: var(--soft-shadow);
            animation: fadeIn 180ms ease-out;
        }

        .db-card:hover,
        .metric-card:hover,
        .quick-action-card:hover,
        .connection-card:hover {
            transform: translateY(-1px);
            border-color: rgba(21, 128, 61, 0.3);
        }

        .db-card details {
            overflow: hidden;
        }

        .db-card h3,
        .db-card h4 {
            margin: 0;
            font: 700 16px/1.25 Inter, Geist, sans-serif;
        }

        .field-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
            gap: 16px;
        }

        .field {
            display: grid;
            gap: 7px;
        }

        .field label {
            color: var(--text-secondary);
            font-size: 12px;
            font-weight: 720;
        }

        .field input {
            padding: 11px 12px;
        }

        .pk-badge {
            color: var(--accent-strong);
            font-size: 0.75rem;
            font-weight: 700;
        }

        .validation-form {
            display: grid;
            grid-template-columns: 1fr;
            gap: 14px;
        }

        .validation-actions,
        .card-actions {
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
        }

        .validation-actions button,
        .card-actions button {
            min-height: 40px;
            padding: 0 18px;
            border-radius: 12px;
        }

        .form-submit-button {
            min-width: 132px;
            font-size: 0.95rem;
        }

        details {
            border: 1px solid var(--line);
            border-radius: 14px;
            background: #ffffff;
        }

        summary {
            cursor: pointer;
            padding: 10px 12px;
            font-weight: 700;
        }

        pre {
            margin: 0;
            padding: 12px;
            overflow-x: auto;
            white-space: pre-wrap;
            color: #123123;
            background: #f3fbf5;
            border: 1px solid var(--line);
            border-radius: 12px;
            font: 12px/1.6 var(--mono);
        }

        .table-scroll {
            margin: 0;
            overflow: auto;
            border: 1px solid var(--line);
            border-radius: 12px;
            background: #ffffff;
            max-height: 440px;
        }

        .data-table {
            width: 100%;
            border-collapse: separate;
            border-spacing: 0;
            min-width: max-content;
            font-size: 13px;
        }

        .data-table th,
        .data-table td {
            border-bottom: 1px solid var(--line);
            padding: 10px 12px;
            text-align: left;
            vertical-align: top;
            white-space: nowrap;
            color: var(--ink);
        }

        .data-table th {
            position: sticky;
            top: 0;
            z-index: 1;
            color: var(--text-secondary);
            background: #f0f8f3;
            font-size: 12px;
            font-weight: 760;
        }

        .data-table tr:nth-child(even) td {
            background: #fbfefc;
        }

        .data-table tbody tr:hover td {
            background: #eef8f1;
        }

        .table-toolbar {
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            justify-content: space-between;
            gap: 10px;
            padding: 10px;
            border-bottom: 1px solid var(--divider);
        }

        .table-toolbar input {
            min-height: 34px;
            max-width: 260px;
            padding: 8px 10px;
            font-size: 12px;
        }

        .table-pager {
            display: flex;
            align-items: center;
            gap: 8px;
            color: var(--muted);
            font-size: 12px;
        }

        .table-pager button,
        .data-table th button {
            min-height: 28px;
            padding: 0 8px;
            color: var(--text-secondary);
            background: transparent;
            border: 1px solid var(--divider);
            border-radius: 8px;
            font-size: 12px;
        }

        .data-table th button {
            width: 100%;
            text-align: left;
            border: 0;
        }

        .passed {
            color: var(--success);
            font-weight: 700;
        }

        .warning {
            color: var(--warning);
            font-weight: 700;
        }

        .failed {
            color: var(--error);
            font-weight: 700;
        }

        .meta-line {
            color: var(--muted);
            font-size: 12px;
        }

        .history-list {
            display: grid;
            gap: 8px;
            margin: 0;
            padding: 0;
            list-style: none;
        }

        .history-list li {
            display: grid;
            gap: 2px;
            padding-bottom: 8px;
            border-bottom: 1px solid var(--divider);
        }

        .sidebar-section {
            display: grid;
            gap: 10px;
        }

        .sidebar-divider {
            width: 100%;
            border: 0;
            border-top: 1px solid var(--line);
        }

        .dashboard-view {
            align-content: start;
            gap: 16px;
        }

        .dashboard-grid,
        .quick-action-grid {
            display: grid;
            grid-template-columns: repeat(5, minmax(140px, 1fr));
            gap: 12px;
        }

        .quick-action-grid {
            grid-template-columns: repeat(6, minmax(132px, 1fr));
        }

        .metric-card,
        .quick-action-card,
        .activity-card,
        .assistant-card {
            display: grid;
            gap: 9px;
            min-height: 112px;
            padding: 16px;
            border: 1px solid var(--divider);
            border-radius: var(--radius);
            background: rgba(30, 41, 59, 0.66);
            box-shadow: var(--soft-shadow);
            transition: transform 160ms ease, border-color 160ms ease, background 160ms ease;
        }

        .metric-card span,
        .quick-action-card span,
        .activity-card span {
            color: var(--muted);
            font-size: 12px;
            font-weight: 680;
        }

        .metric-card strong {
            color: var(--ink);
            font-size: 28px;
            line-height: 1;
        }

        .metric-card small,
        .quick-action-card small {
            color: var(--text-secondary);
            font-size: 12px;
            line-height: 1.4;
        }

        .section-heading {
            display: flex;
            align-items: end;
            justify-content: space-between;
            gap: 12px;
        }

        .section-heading h2 {
            margin: 0;
            font-size: 20px;
            line-height: 1.2;
        }

        .section-heading p {
            margin: 4px 0 0;
            color: var(--muted);
            font-size: 13px;
        }

        .quick-action-card {
            min-height: 118px;
            text-align: left;
            color: var(--ink);
            background: rgba(30, 41, 59, 0.66);
            border: 1px solid var(--divider);
            align-content: start;
        }

        .quick-action-card:hover,
        .quick-action-card:focus-visible {
            background: rgba(38, 53, 72, 0.9);
        }

        .activity-grid {
            display: grid;
            grid-template-columns: minmax(0, 1.3fr) minmax(280px, 0.7fr);
            gap: 12px;
        }

        .activity-card {
            min-height: 240px;
        }

        .table-list {
            display: grid;
            gap: 6px;
            max-height: calc(100vh - 190px);
            overflow-y: auto;
            margin: 0;
            padding: 0;
            list-style: none;
        }

        .table-search {
            min-height: 38px;
            padding: 10px 12px;
            font-size: 13px;
        }

        .table-list button {
            width: 100%;
            min-height: 36px;
            padding: 8px 10px;
            color: var(--ink);
            background: transparent;
            border: 1px solid transparent;
            text-align: left;
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
            font-size: 13px;
        }

        .table-list button:hover,
        .table-list button:focus-visible {
            color: #ffffff;
            background: var(--accent);
            border-color: var(--accent);
        }

        .reports-panel {
            display: grid;
            gap: 10px;
            position: sticky;
            top: 20px;
            border-radius: var(--radius);
            padding: 16px;
            font: 14px/1.45 Inter, Geist, sans-serif;
        }

        .reports-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 12px;
        }

        .reports-header h2 {
            margin: 0;
            font: 700 16px/1.2 Inter, Geist, sans-serif;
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
            background: #ffffff;
            border: 1px solid var(--line);
        }

        .small-button:hover,
        .small-button:focus-visible {
            color: #ffffff;
            background: var(--accent);
        }

        #chat-form,
        #db-table-form {
            display: grid;
            grid-template-columns: 1fr auto;
            gap: 10px;
        }

        input,
        select,
        textarea {
            min-width: 0;
            border: 1px solid var(--line);
            border-radius: 12px;
            padding: 13px 14px;
            color: var(--ink);
            background: #ffffff;
            font: 14px/1.2 Inter, Geist, sans-serif;
            outline: none;
            transition: border-color 150ms ease, box-shadow 150ms ease, background 150ms ease;
        }

        input:focus,
        select:focus,
        textarea:focus,
        button:focus-visible {
            border-color: var(--accent);
            box-shadow: 0 0 0 3px rgba(21, 128, 61, 0.14);
        }

        textarea {
            min-height: 110px;
            resize: vertical;
            font-family: var(--mono);
            font-size: 12px;
        }

        button {
            border: 0;
            border-radius: 12px;
            padding: 0 18px;
            color: #ffffff;
            background: var(--accent);
            font: 700 13px/1 Inter, Geist, sans-serif;
            cursor: pointer;
            transition: transform 150ms ease, background 150ms ease, border-color 150ms ease;
        }

        .platform-nav {
            display: grid;
            gap: 4px;
        }

        .platform-nav button {
            display: flex;
            align-items: center;
            gap: 10px;
            justify-content: start;
            width: 100%;
            min-height: 40px;
            padding: 0 12px;
            text-align: left;
            color: var(--muted);
            background: transparent;
            border: 1px solid transparent;
        }

        .platform-nav button.active,
        .platform-nav button:hover {
            color: #ffffff;
            background: rgba(59, 130, 246, 0.16);
            border-color: rgba(59, 130, 246, 0.38);
        }

        .nav-icon,
        .card-icon {
            width: 18px;
            height: 18px;
            flex: 0 0 auto;
        }

        .card-icon {
            color: var(--info);
        }

        .tool-card {
            display: grid;
            gap: 12px;
            border-radius: 12px;
            padding: 14px;
            border: 1px solid var(--divider);
        }

        .tool-card h3 {
            margin: 0;
            font-size: 1rem;
        }

        .connection-grid {
            display: grid;
            gap: 8px;
        }

        .connection-card {
            display: grid;
            grid-template-columns: auto 1fr auto;
            gap: 2px 8px;
            padding: 8px;
            border-radius: 12px;
            border: 1px solid var(--divider);
            background: #ffffff;
            cursor: pointer;
            transition: transform 150ms ease, border-color 150ms ease, background 150ms ease;
        }

        .connection-card.connected {
            background: #ecfdf3;
            border-color: rgba(34, 197, 94, 0.28);
        }

        .connection-dot {
            grid-row: span 3;
            width: 9px;
            height: 9px;
            margin-top: 6px;
            border-radius: 50%;
            background: var(--muted);
        }

        .connection-card.connected .connection-dot {
            background: var(--success);
        }

        .connection-close {
            grid-row: span 3;
            align-self: start;
            min-width: 28px;
            min-height: 28px;
            padding: 0;
            color: var(--muted);
            background: #ffffff;
            border: 1px solid var(--line);
        }

        .connection-close:hover,
        .connection-close:focus-visible {
            color: #ffffff;
            background: var(--error);
            border-color: var(--error);
        }

        .inspector-list {
            display: grid;
            gap: 8px;
            margin: 0;
            padding: 0;
            list-style: none;
        }

        .inspector-list li {
            display: flex;
            justify-content: space-between;
            gap: 12px;
            padding: 8px 0;
            border-bottom: 1px solid var(--divider);
        }

        .view-panel {
            display: none;
            gap: 14px;
        }

        .view-panel.active {
            display: grid;
        }

        .modal-backdrop {
            position: fixed;
            inset: 0;
            display: none;
            align-items: center;
            justify-content: center;
            padding: 20px;
            background: rgba(2, 6, 23, 0.62);
            backdrop-filter: blur(12px);
            z-index: 20;
        }

        .modal-backdrop.active {
            display: flex;
        }

        .modal-card {
            width: min(640px, 100%);
            display: grid;
            gap: 18px;
            padding: 22px;
            border-radius: 16px;
            border: 1px solid var(--divider);
            background: rgba(17, 24, 39, 0.98);
            box-shadow: 0 30px 90px rgba(15, 23, 42, 0.22);
            animation: modalIn 160ms ease-out;
        }

        .empty-state {
            display: grid;
            place-items: center;
            gap: 10px;
            min-height: 220px;
            color: var(--muted);
            text-align: center;
            border: 1px dashed rgba(148, 163, 184, 0.28);
            background: rgba(15, 23, 42, 0.32);
        }

        .empty-illustration {
            width: 72px;
            height: 72px;
            display: grid;
            place-items: center;
            border-radius: 22px;
            background: rgba(59, 130, 246, 0.14);
            color: var(--accent);
        }

        .skeleton {
            min-height: 64px;
            border-radius: 14px;
            background: linear-gradient(90deg, rgba(30, 41, 59, 0.55) 25%, rgba(51, 65, 85, 0.82) 37%, rgba(30, 41, 59, 0.55) 63%);
            background-size: 400% 100%;
            animation: shimmer 1.2s ease-in-out infinite;
        }

        .sr-only {
            display: none;
        }

        .status-badge {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            min-height: 24px;
            padding: 0 9px;
            border-radius: 999px;
            font-size: 12px;
            font-weight: 760;
        }

        .status-badge.pass {
            color: #bbf7d0;
            background: rgba(34, 197, 94, 0.14);
            border: 1px solid rgba(34, 197, 94, 0.3);
        }

        .status-badge.fail {
            color: #fecaca;
            background: rgba(239, 68, 68, 0.13);
            border: 1px solid rgba(239, 68, 68, 0.3);
        }

        .result-summary {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 12px;
            padding: 12px;
            border-radius: 14px;
            background: rgba(15, 23, 42, 0.5);
            border: 1px solid var(--divider);
        }

        .comparison-list {
            display: grid;
            gap: 10px;
        }

        .comparison-row {
            display: grid;
            grid-template-columns: 1fr 1fr 1fr auto;
            gap: 12px;
            align-items: center;
            padding: 12px;
            border: 1px solid var(--divider);
            border-radius: 14px;
            background: rgba(15, 23, 42, 0.42);
        }

        .comparison-row strong,
        .comparison-row span {
            min-width: 0;
            overflow-wrap: anywhere;
        }

        .comparison-row small {
            display: block;
            margin-bottom: 4px;
            color: var(--muted);
            font-size: 11px;
            text-transform: uppercase;
            letter-spacing: 0.06em;
        }

        @keyframes fadeIn {
            from { opacity: 0; transform: translateY(6px); }
            to { opacity: 1; transform: translateY(0); }
        }

        @keyframes shimmer {
            0% { background-position: 100% 0; }
            100% { background-position: 0 0; }
        }

        @keyframes modalIn {
            from { opacity: 0; transform: translateY(10px) scale(0.98); }
            to { opacity: 1; transform: translateY(0) scale(1); }
        }

        button:hover,
        button:focus-visible {
            background: var(--accent-strong);
            transform: translateY(-1px);
        }

        button:disabled {
            opacity: 0.65;
            cursor: wait;
        }

        @media (max-width: 1100px) {
            .db-shell {
                grid-template-columns: 220px minmax(0, 1fr);
            }

            .context-panel {
                display: none;
            }

            .dashboard-grid,
            .quick-action-grid {
                grid-template-columns: repeat(3, minmax(150px, 1fr));
            }
        }

        @media (max-width: 1100px) {
            .db-shell {
                grid-template-columns: 1fr;
            }

            .app-sidebar {
                position: static;
                height: auto;
            }

            .table-sidebar {
                position: static;
                max-height: none;
            }

            .reports-panel {
                position: static;
            }
        }

        @media (max-width: 640px) {
            main {
                width: min(100vw - 20px, 920px);
                padding: 24px 0;
            }

            .platform-header {
                display: grid;
            }

            .workspace {
                grid-template-columns: 1fr;
            }

            .db-shell {
                grid-template-columns: 1fr;
            }

            .workbench-topbar,
            .activity-grid {
                grid-template-columns: 1fr;
                display: grid;
            }

            .dashboard-grid,
            .quick-action-grid {
                grid-template-columns: 1fr;
            }

            .comparison-row {
                grid-template-columns: 1fr;
            }

            #db-panel .chat {
                min-height: 0;
            }

            #db-messages {
                min-height: 420px;
                max-height: none;
            }

            #db-messages .message.user {
                max-width: 100%;
            }

            .reports-panel {
                position: static;
            }

            .chat {
                padding: 12px;
            }

            .reports-panel {
                padding: 12px;
            }

            #chat-form,
            #db-table-form {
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
        <header class="platform-header">
            <div>
                <h1>DB Validation Agent</h1>
                <p class="subtitle">Provide the table name. I'll analyze the schema, then guide you through querying or validating your data.</p>
            </div>
            <div class="status-strip" aria-label="Connection status">
                <span class="status-pill"><span class="status-dot"></span><span data-active-connection-label>Akamai Query2 Connected</span></span>
                <span class="status-pill">Read-only SQL</span>
            </div>
        </header>

        <div class="tabs" role="tablist" aria-label="Agent tabs">
            <button class="tab-button" id="region-tab" type="button" role="tab" aria-selected="false" aria-controls="region-panel" data-tab="region-panel">Region Sanity Agent</button>
            <button class="tab-button active" id="db-tab" type="button" role="tab" aria-selected="true" aria-controls="db-panel" data-tab="db-panel">DB Validation Agent Platform</button>
        </div>

        <section class="tab-panel" id="region-panel" role="tabpanel" aria-labelledby="region-tab">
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
        </section>

        <section class="tab-panel active" id="db-panel" role="tabpanel" aria-labelledby="db-tab">
            <div class="db-shell">
                <aside class="app-sidebar" aria-label="Database connections and tables">
                    <div class="brand-lockup">
                        <div class="brand-mark" aria-hidden="true">DB</div>
                        <div>
                            <strong>DB Validation Agent</strong>
                            <span>Green workspace</span>
                        </div>
                    </div>

                    <section class="sidebar-group" aria-label="Database connections">
                        <div class="reports-header">
                            <h2>DB Connections</h2>
                            <button class="small-button" id="new-connection" type="button">Add</button>
                        </div>
                        <div class="connection-grid" id="connection-list"></div>
                    </section>

                </aside>

                <section class="workbench" aria-label="Database validation chatbot">
                    <section class="chat" aria-label="Database validation chatbot">
                        <div class="messages" id="db-messages" aria-live="polite">
                            <div class="message bot">Provide the table name. I'll analyze the schema, then guide you through querying or validating your data.</div>
                        </div>
                        <form id="db-table-form">
                            <input id="db-tables" name="tables" autocomplete="off" placeholder="process_rolls_v3, machine_info_v2" aria-label="Database tables" required>
                            <button id="db-load" type="submit">Load Table</button>
                        </form>
                    </section>
                    <div class="sr-only" aria-hidden="true">
                        <ul id="recent-tables-list"></ul>
                        <ul id="favorite-tables-list"></ul>
                        <ul id="history-list"></ul>
                        <ul id="column-details-list"></ul>
                        <ul id="table-info-list"></ul>
                        <pre id="sql-panel">Generated SQL appears here.</pre>
                    </div>
                </section>

                <aside class="reports-panel table-sidebar" aria-label="Available tables">
                    <div class="reports-header">
                        <h2>Available Tables</h2>
                        <button class="small-button" id="refresh-tables" type="button">Refresh</button>
                    </div>
                    <input class="table-search" id="table-search" type="search" autocomplete="off" placeholder="Search tables" aria-label="Search available tables">
                    <ul class="table-list" id="tables-list"><li>Loading tables...</li></ul>
                </aside>
            </div>
        </section>
    </main>

    <div class="modal-backdrop" id="connection-modal" role="dialog" aria-modal="true" aria-labelledby="connection-modal-title">
        <div class="modal-card">
            <div class="reports-header">
                <h2 id="connection-modal-title">Add Connection</h2>
                <button class="small-button" id="close-connection-modal" type="button">Close</button>
            </div>
            <form class="validation-form" id="connection-form">
                <div class="field-grid">
                    <div class="field"><label for="connection-name">Connection Name</label><input id="connection-name" name="name" placeholder="estest_db" required></div>
                    <div class="field"><label for="connection-type">Database Type</label><select id="connection-type" name="type"><option>MySQL</option><option>PostgreSQL</option><option>SQLite</option><option>SQL Server</option><option>Oracle</option><option selected>Akamai Query2</option></select></div>
                    <div class="field"><label for="connection-host">Hostname</label><input id="connection-host" name="host" placeholder="db.example.net"></div>
                    <div class="field"><label for="connection-port">Port</label><input id="connection-port" name="port" placeholder="3306"></div>
                    <div class="field"><label for="connection-user">Username</label><input id="connection-user" name="username" placeholder="qa_user"></div>
                    <div class="field"><label for="connection-password">Password</label><input id="connection-password" name="password" type="password" placeholder="Password"></div>
                    <div class="field"><label for="connection-database">Database Name</label><input id="connection-database" name="database" placeholder="qa"></div>
                </div>
                <div class="validation-actions">
                    <button type="button" id="test-connection">Test Connection</button>
                    <button type="submit">Save</button>
                </div>
                <p class="meta-line" id="connection-status">Fill connection details and test when ready.</p>
            </form>
        </div>
    </div>

    <script>
        const tabButtons = document.querySelectorAll('.tab-button');
        const tabPanels = document.querySelectorAll('.tab-panel');
        const form = document.querySelector('#chat-form');
        const input = document.querySelector('#command');
        const send = document.querySelector('#send');
        const messages = document.querySelector('#messages');
        const reportsList = document.querySelector('#reports-list');
        const refreshReports = document.querySelector('#refresh-reports');
        const dbTableForm = document.querySelector('#db-table-form');
        const dbTablesInput = document.querySelector('#db-tables');
        const dbLoad = document.querySelector('#db-load');
        const dbMessages = document.querySelector('#db-messages');
        const tablesList = document.querySelector('#tables-list');
        const tableSearch = document.querySelector('#table-search');
        const refreshTables = document.querySelector('#refresh-tables');
        const refreshTablesSecondary = document.querySelector('#refresh-tables-secondary');
        const historyList = document.querySelector('#history-list');
        const refreshHistory = document.querySelector('#refresh-history');
        const recentTablesList = document.querySelector('#recent-tables-list');
        const favoriteTablesList = document.querySelector('#favorite-tables-list');
        const platformNavButtons = document.querySelectorAll('.platform-nav button[data-view]');
        const viewPanels = document.querySelectorAll('.view-panel');
        const connectionList = document.querySelector('#connection-list');
        const connectionForm = document.querySelector('#connection-form');
        const connectionModal = document.querySelector('#connection-modal');
        const newConnectionButton = document.querySelector('#new-connection');
        const closeConnectionModal = document.querySelector('#close-connection-modal');
        const connectionStatus = document.querySelector('#connection-status');
        const tableInfoList = document.querySelector('#table-info-list');
        const columnDetailsList = document.querySelector('#column-details-list');
        const sqlPanel = document.querySelector('#sql-panel');
        const aiQueryForm = document.querySelector('#ai-query-form');
        const aiTableInput = document.querySelector('#ai-table');
        const aiQuestionInput = document.querySelector('#ai-question');
        const aiSqlEditor = document.querySelector('#ai-sql-editor');
        const aiQueryResults = document.querySelector('#ai-query-results');
        const runAiSql = document.querySelector('#run-ai-sql');
        const copyAiSql = document.querySelector('#copy-ai-sql');
        const metricTables = document.querySelector('#metric-tables');
        const metricQueries = document.querySelector('#metric-queries');
        const metricValidations = document.querySelector('#metric-validations');
        const metricConnections = document.querySelector('#metric-connections');
        const metricAiRequests = document.querySelector('#metric-ai-requests');
        const quickConnectButton = document.querySelector('#quick-connect');
        const activeConnectionLabels = document.querySelectorAll('[data-active-connection-label]');
        const dataMostQueried = document.querySelector('#data-most-queried');
        const dataLastRefresh = document.querySelector('#data-last-refresh');
        let availableTables = [];
        let queryCount = Number(localStorage.getItem('db-platform-query-count') || '0');
        let validationCount = Number(localStorage.getItem('db-platform-validation-count') || '0');
        let aiRequestCount = Number(localStorage.getItem('db-platform-ai-request-count') || '0');
        let recentTables = JSON.parse(localStorage.getItem('db-platform-recent-tables') || '[]');
        let favoriteTables = JSON.parse(localStorage.getItem('db-platform-favorite-tables') || '[]');
        let savedConnections = JSON.parse(localStorage.getItem('db-platform-connections') || '[]');

        if (savedConnections.length === 0) {
            savedConnections = [{ name: 'Akamai Query2', type: 'Akamai Query2', host: 'root@198.18.108.133', database: 'agg-mega.shared.qa.akamai.com', status: 'connected' }];
        }

        function isSupportedConnection(connection) {
            const type = (connection.type || '').toLowerCase();
            return type.includes('query2') || type.includes('mysql') || type.includes('postgres');
        }

        function activeConnection() {
            return savedConnections.find((connection) => connection.status === 'connected' && isSupportedConnection(connection));
        }

        function resetDbChat() {
            dbMessages.replaceChildren(textElement('div', "Provide the table name. I'll analyze the schema, then guide you through querying or validating your data.", 'message bot'));
            dbTablesInput.value = '';
        }

        function normalizeConnections() {
            let hasConnectedSupported = false;
            savedConnections = savedConnections.map((connection) => {
                if (!isSupportedConnection(connection)) {
                    return { ...connection, status: 'disconnected' };
                }
                if (connection.status === 'connected' && !hasConnectedSupported) {
                    hasConnectedSupported = true;
                    return connection;
                }
                return { ...connection, status: 'disconnected' };
            });
        }

        function showView(viewId) {
            viewPanels.forEach((panel) => panel.classList.toggle('active', panel.id === viewId));
            platformNavButtons.forEach((button) => button.classList.toggle('active', button.dataset.view === viewId));
            document.querySelectorAll('[data-view-target]').forEach((button) => button.classList.toggle('active', button.dataset.viewTarget === viewId));
        }

        function updateMetrics() {
            if (metricTables) metricTables.textContent = String(availableTables.length || '--');
            if (metricQueries) metricQueries.textContent = String(queryCount);
            if (metricValidations) metricValidations.textContent = String(validationCount);
            if (metricConnections) metricConnections.textContent = String(savedConnections.length);
            if (metricAiRequests) metricAiRequests.textContent = String(aiRequestCount);
            if (dataMostQueried) dataMostQueried.textContent = recentTables[0] || '--';
            if (dataLastRefresh) dataLastRefresh.textContent = new Date().toISOString().slice(0, 19).replace('T', ' ');
            localStorage.setItem('db-platform-query-count', String(queryCount));
            localStorage.setItem('db-platform-validation-count', String(validationCount));
            localStorage.setItem('db-platform-ai-request-count', String(aiRequestCount));
            localStorage.setItem('db-platform-recent-tables', JSON.stringify(recentTables.slice(0, 12)));
            localStorage.setItem('db-platform-favorite-tables', JSON.stringify(favoriteTables.slice(0, 12)));
            localStorage.setItem('db-platform-connections', JSON.stringify(savedConnections));
        }

        function rememberTable(table) {
            recentTables = [table, ...recentTables.filter((recentTable) => recentTable !== table)].slice(0, 12);
            renderTableGroups();
            renderDataExplorer();
            updateMetrics();
        }

        function renderConnections() {
            connectionList.replaceChildren();
            savedConnections.forEach((connection) => {
                const card = document.createElement('div');
                card.className = `connection-card ${connection.status === 'connected' ? 'connected' : ''}`;
                const dot = document.createElement('span');
                dot.className = 'connection-dot';
                card.appendChild(dot);
                card.appendChild(textElement('strong', connection.name));
                card.appendChild(textElement('span', connection.type || 'Database', 'meta-line'));
                card.appendChild(textElement('span', connection.status === 'connected' ? 'Connected' : 'Disconnected', connection.status === 'connected' ? 'passed' : 'warning'));
                const closeButton = document.createElement('button');
                closeButton.type = 'button';
                closeButton.className = 'connection-close';
                closeButton.setAttribute('aria-label', `Close ${connection.name} connection`);
                closeButton.textContent = 'x';
                closeButton.addEventListener('click', async (event) => {
                    event.stopPropagation();
                    savedConnections = savedConnections.filter((item) => item.name !== connection.name);
                    if (savedConnections.length === 0) {
                        savedConnections = [{ name: 'Akamai Query2', type: 'Akamai Query2', host: 'root@198.18.108.133', database: 'agg-mega.shared.qa.akamai.com', status: 'connected' }];
                    }
                    const connected = activeConnection();
                    setActiveConnectionLabel(connected ? `${connected.name} Connected` : 'No DB Connected');
                    connectionStatus.textContent = `${connection.name} closed.`;
                    renderConnections();
                    updateMetrics();
                    await refreshDatabaseMetadata();
                });
                card.appendChild(closeButton);
                card.addEventListener('click', async () => {
                    if (isSupportedConnection(connection)) {
                        connectionStatus.textContent = `Testing ${connection.name}...`;
                        const testResult = await testConnectionProfile(connection);
                        if (testResult.status !== 'connected') {
                            savedConnections = savedConnections.map((item) => ({ ...item, status: item.name === connection.name ? 'disconnected' : item.status }));
                            setActiveConnectionLabel(activeConnection() ? `${activeConnection().name} Connected` : 'No DB Connected');
                            connectionStatus.textContent = testResult.message || `${connection.name} could not connect.`;
                            renderConnections();
                            updateMetrics();
                            await refreshDatabaseMetadata();
                            return;
                        }
                        savedConnections = savedConnections.map((item) => ({ ...item, status: item.name === connection.name ? 'connected' : 'disconnected' }));
                        setActiveConnectionLabel(`${connection.name} Connected`);
                        localStorage.setItem('active-db', JSON.stringify({ ...connection, status: 'connected' }));
                        connectionStatus.textContent = testResult.message || `Current connection: ${connection.name} connected.`;
                        resetDbChat();
                    } else {
                        savedConnections = savedConnections.map((item) => ({ ...item, status: 'disconnected' }));
                        setActiveConnectionLabel('No DB Connected');
                        connectionStatus.textContent = `${connection.name} is saved but uses an unsupported database type.`;
                    }
                    renderConnections();
                    updateMetrics();
                    await refreshDatabaseMetadata();
                });
                connectionList.appendChild(card);
            });
        }

        function setActiveConnectionLabel(label) {
            activeConnectionLabels.forEach((element) => {
                element.textContent = label;
            });
        }

        function renderDataExplorer() {
            if (!historyList) return;
            historyList.replaceChildren();
            if (recentTables.length === 0) {
                historyList.appendChild(textElement('li', 'No tables used yet.'));
                return;
            }
            recentTables.forEach((table) => {
                const item = document.createElement('li');
                item.appendChild(textElement('strong', table));
                item.appendChild(textElement('span', 'Recently used table', 'meta-line'));
                historyList.appendChild(item);
            });
        }

        platformNavButtons.forEach((button) => button.addEventListener('click', () => showView(button.dataset.view)));
        document.querySelectorAll('[data-view-target]').forEach((button) => button.addEventListener('click', () => showView(button.dataset.viewTarget)));

        tabButtons.forEach((button) => {
            button.addEventListener('click', () => {
                tabButtons.forEach((tabButton) => {
                    const isActive = tabButton === button;
                    tabButton.classList.toggle('active', isActive);
                    tabButton.setAttribute('aria-selected', String(isActive));
                });

                tabPanels.forEach((panel) => {
                    panel.classList.toggle('active', panel.id === button.dataset.tab);
                });
            });
        });

        function appendMessage(text, type, reportUrl) {
            const message = document.createElement('div');
            message.className = `message ${type}`;
            message.textContent = text;

            if (reportUrl) {
                message.appendChild(document.createElement('br'));
                const reportUrls = Array.isArray(reportUrl) ? reportUrl : [reportUrl];
                reportUrls.forEach((url, index) => {
                    const link = document.createElement('a');
                    link.href = url;
                    link.target = '_blank';
                    link.rel = 'noopener noreferrer';
                    link.textContent = reportUrls.length === 1 ? 'Open HTML report' : `Open HTML report ${index + 1}`;
                    if (index > 0) {
                        message.appendChild(document.createTextNode(' '));
                    }
                    message.appendChild(link);
                });
            }

            messages.appendChild(message);
            messages.scrollTop = messages.scrollHeight;
        }

        function appendDbMessage(content, type = 'bot') {
            const message = document.createElement('div');
            message.className = `message ${type}`;
            if (content instanceof Node) {
                message.appendChild(content);
            } else {
                message.textContent = content;
            }
            dbMessages.appendChild(message);
            dbMessages.scrollTop = dbMessages.scrollHeight;
            renderLucideIcons();
        }

        function renderLucideIcons() {
            if (window.lucide) {
                window.lucide.createIcons();
            }
        }

        function textElement(tag, text, className) {
            const element = document.createElement(tag);
            element.textContent = text;
            if (className) {
                element.className = className;
            }
            return element;
        }

        function buildTable(columns, rows) {
            const wrapper = document.createElement('div');
            wrapper.className = 'table-scroll';
            const table = document.createElement('table');
            table.className = 'data-table';
            const thead = document.createElement('thead');
            const headerRow = document.createElement('tr');
            columns.forEach((column) => headerRow.appendChild(textElement('th', column)));
            thead.appendChild(headerRow);
            table.appendChild(thead);

            const tbody = document.createElement('tbody');
            rows.forEach((row) => {
                const tableRow = document.createElement('tr');
                columns.forEach((column) => tableRow.appendChild(textElement('td', row[column] ?? '')));
                tbody.appendChild(tableRow);
            });
            table.appendChild(tbody);
            wrapper.appendChild(table);
            return wrapper;
        }

        function collapsible(title, content, open = true) {
            const details = document.createElement('details');
            details.open = open;
            details.appendChild(textElement('summary', title));
            details.appendChild(content);
            return details;
        }

        async function copyText(text, button) {
            await navigator.clipboard.writeText(text);
            const originalText = button.textContent;
            button.textContent = 'Copied';
            window.setTimeout(() => {
                button.textContent = originalText;
            }, 1100);
        }

        function appendModeChoice(schema) {
            const card = document.createElement('div');
            card.className = 'db-card';
            card.appendChild(textElement('h3', `Table Ready: ${schema.table}`));
            card.appendChild(textElement('p', 'I found the table and columns. What do you want to do next?', 'meta-line'));

            const actions = document.createElement('div');
            actions.className = 'validation-actions';
            const queryButton = document.createElement('button');
            queryButton.type = 'button';
            queryButton.textContent = 'Query Check';
            queryButton.addEventListener('click', () => {
                appendDbMessage(`Query check ${schema.table}`, 'user');
                appendValidationForm(schema, 'query');
            });

            const validateButton = document.createElement('button');
            validateButton.type = 'button';
            validateButton.className = 'small-button';
            validateButton.textContent = 'Validation';
            validateButton.addEventListener('click', () => {
                appendDbMessage(`Validate ${schema.table}`, 'user');
                appendValidationForm(schema, 'validate');
            });

            actions.appendChild(queryButton);
            actions.appendChild(validateButton);
            card.appendChild(actions);
            appendDbMessage(card);
        }

        function schemaFromResult(result) {
            return {
                table: result.table,
                columns: result.columns || [],
            };
        }

        function appendValidationForm(schema, mode = 'validate', initialValues = {}) {
            const isQueryMode = mode === 'query';
            const card = document.createElement('div');
            card.className = 'db-card';
            card.appendChild(textElement('h3', `${isQueryMode ? 'Query Check' : 'Validation'} Form: ${schema.table}`));

            const validationForm = document.createElement('form');
            validationForm.className = 'validation-form';
            validationForm.dataset.table = schema.table;
            validationForm.dataset.mode = mode;
            const formId = `${schema.table}-${mode}-${Date.now()}-${Math.random().toString(36).slice(2)}`;

            const fieldGrid = document.createElement('div');
            fieldGrid.className = 'field-grid';
            schema.columns.forEach((column) => {
                const field = document.createElement('div');
                field.className = 'field';
                const label = document.createElement('label');
                label.setAttribute('for', `${formId}-${column.name}`);
                label.textContent = column.label;
                if (column.primary_key) {
                    const badge = document.createElement('span');
                    badge.className = 'pk-badge';
                    badge.textContent = ' primary key';
                    label.appendChild(badge);
                }

                const inputElement = document.createElement('input');
                inputElement.id = `${formId}-${column.name}`;
                inputElement.name = column.name;
                inputElement.type = column.input_type;
                inputElement.inputMode = column.input_type === 'number' ? 'decimal' : 'text';
                inputElement.placeholder = column.db_type;
                inputElement.dataset.column = column.name;
                inputElement.value = initialValues[column.name] || '';
                inputElement.placeholder = `Enter ${column.label}...`;
                field.appendChild(label);
                field.appendChild(inputElement);
                fieldGrid.appendChild(field);
            });

            const actions = document.createElement('div');
            actions.className = 'validation-actions';
            const validateButton = document.createElement('button');
            validateButton.type = 'submit';
            validateButton.className = 'form-submit-button';
            validateButton.textContent = isQueryMode ? 'Run Query Check' : 'Validate';
            actions.appendChild(validateButton);

            validationForm.appendChild(fieldGrid);
            validationForm.appendChild(actions);
            validationForm.addEventListener('submit', async (event) => {
                event.preventDefault();
                const values = {};
                validationForm.querySelectorAll('input[data-column]').forEach((inputElement) => {
                    values[inputElement.dataset.column] = inputElement.value;
                });

                appendDbMessage(`${isQueryMode ? 'Run query check for' : 'Validate'} ${schema.table}`, 'user');
                appendDbMessage('Generating SQL...', 'bot');
                appendDbMessage('Running validation...', 'bot');
                validateButton.disabled = true;
                try {
                    const connection = activeConnection();
                    const requestPayload = isQueryMode
                        ? { queries: [{ table: schema.table, values }], connection }
                        : { validations: [{ table: schema.table, values }], connection };
                    const response = await fetch(isQueryMode ? '/api/db/query' : '/api/db/validate', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify(requestPayload),
                    });
                    const payload = await response.json();
                    if (!response.ok) {
                        appendDbMessage(payload.error || `${isQueryMode ? 'Query check' : 'Validation'} failed.`, 'bot error');
                        return;
                    }
                    if (isQueryMode) {
                        payload.results.forEach(appendQueryResult);
                        queryCount += payload.results.length;
                    } else {
                        payload.results.forEach(appendValidationResult);
                        validationCount += payload.results.length;
                        await loadHistory();
                    }
                    rememberTable(schema.table);
                    updateMetrics();
                } catch (error) {
                    appendDbMessage(`Could not ${isQueryMode ? 'run query check for' : 'validate'} ${schema.table}. ${error}`, 'bot error');
                } finally {
                    validateButton.disabled = false;
                }
            });

            card.appendChild(validationForm);
            appendDbMessage(card);
        }

        function appendValidationResult(result) {
            sqlPanel.textContent = result.generated_sql;
            appendDbMessage(buildSqlCard(result));
            appendDbMessage(buildDatabaseCard(result));
            appendDbMessage(buildExpectedCard(result));
            appendDbMessage(buildSummaryCard(result));
        }

        function appendQueryResult(result) {
            sqlPanel.textContent = result.generated_sql;
            appendDbMessage(buildSqlCard(result));
            appendDbMessage(buildDatabaseCard(result));
            appendDbMessage(buildQueryActionsCard(result));
        }

        function buildSqlCard(result) {
            const card = document.createElement('div');
            card.className = 'db-card';
            const content = document.createElement('div');
            const sql = document.createElement('pre');
            sql.textContent = result.generated_sql;
            content.appendChild(sql);
            const actions = document.createElement('div');
            actions.className = 'card-actions';
            const copyButton = document.createElement('button');
            copyButton.className = 'small-button';
            copyButton.type = 'button';
            copyButton.textContent = 'Copy SQL';
            copyButton.addEventListener('click', () => copyText(result.generated_sql, copyButton));
            actions.appendChild(copyButton);
            content.appendChild(actions);
            card.appendChild(collapsible(`Generated SQL: ${result.table}`, content, false));
            return card;
        }

        function buildDatabaseCard(result) {
            const card = document.createElement('div');
            card.className = 'db-card';
            const content = document.createElement('div');
            content.appendChild(textElement('p', `${result.row_count} row(s) returned in ${result.execution_ms} ms`, 'meta-line'));
            if (result.rows.length > 0) {
                content.appendChild(buildTable(result.result_columns, result.rows));
            } else {
                content.appendChild(textElement('p', 'No rows returned.'));
            }
            const actions = document.createElement('div');
            actions.className = 'card-actions';
            const copyButton = document.createElement('button');
            copyButton.className = 'small-button';
            copyButton.type = 'button';
            copyButton.textContent = 'Copy Result';
            copyButton.addEventListener('click', () => copyText(JSON.stringify(result.rows, null, 2), copyButton));
            actions.appendChild(copyButton);
            content.appendChild(actions);
            card.appendChild(collapsible(`Database Result: ${result.table}`, content));
            return card;
        }

        function buildExpectedCard(result) {
            const card = document.createElement('div');
            card.className = 'db-card';
            const columns = Object.keys(result.expected_values);
            const content = document.createElement('div');
            content.appendChild(buildTable(columns, [result.expected_values]));
            card.appendChild(collapsible(`Expected Values: ${result.table}`, content));
            return card;
        }

        function buildSummaryCard(result) {
            const card = document.createElement('div');
            card.className = 'db-card';
            const content = document.createElement('div');
            const rows = result.comparison.map((item) => ({
                Field: item.label,
                Expected: item.expected,
                Actual: item.actual,
                Status: item.passed ? 'PASS' : 'FAIL',
            }));
            const table = buildTable(['Field', 'Expected', 'Actual', 'Status'], rows);
            table.querySelectorAll('tbody tr').forEach((row, index) => {
                row.lastChild.className = result.comparison[index].passed ? 'passed' : 'failed';
            });
            content.appendChild(table);
            content.appendChild(textElement('p', result.passed ? 'Validation Passed' : 'Validation Failed', result.passed ? 'passed' : 'failed'));
            const actions = document.createElement('div');
            actions.className = 'card-actions';
            const exportButton = document.createElement('button');
            exportButton.className = 'small-button';
            exportButton.type = 'button';
            exportButton.textContent = 'Export HTML';
            exportButton.addEventListener('click', () => exportValidationReport([result]));
            actions.appendChild(exportButton);
            const csvButton = document.createElement('button');
            csvButton.className = 'small-button';
            csvButton.type = 'button';
            csvButton.textContent = 'Export CSV';
            csvButton.addEventListener('click', () => exportRows(result, 'csv'));
            actions.appendChild(csvButton);
            const revalidateButton = document.createElement('button');
            revalidateButton.className = 'small-button';
            revalidateButton.type = 'button';
            revalidateButton.textContent = 'Re-validate';
            revalidateButton.addEventListener('click', () => appendValidationForm(schemaFromResult(result), 'validate', result.expected_values || {}));
            actions.appendChild(revalidateButton);
            const requeryButton = document.createElement('button');
            requeryButton.className = 'small-button';
            requeryButton.type = 'button';
            requeryButton.textContent = 'Re-query';
            requeryButton.addEventListener('click', () => appendValidationForm(schemaFromResult(result), 'query', result.expected_values || {}));
            actions.appendChild(requeryButton);
            content.appendChild(actions);
            card.appendChild(collapsible(`Validation Summary: ${result.table}`, content));
            return card;
        }

        function buildQueryActionsCard(result) {
            const card = document.createElement('div');
            card.className = 'db-card';
            const content = document.createElement('div');
            const actions = document.createElement('div');
            actions.className = 'card-actions';

            const queryAgainButton = document.createElement('button');
            queryAgainButton.className = 'small-button';
            queryAgainButton.type = 'button';
            queryAgainButton.textContent = 'Re-query';
            queryAgainButton.addEventListener('click', () => appendValidationForm(schemaFromResult(result), 'query', result.filter_values || {}));
            actions.appendChild(queryAgainButton);

            const validateButton = document.createElement('button');
            validateButton.className = 'small-button';
            validateButton.type = 'button';
            validateButton.textContent = 'Validate This Table';
            validateButton.addEventListener('click', () => appendValidationForm(schemaFromResult(result), 'validate', result.filter_values || {}));
            actions.appendChild(validateButton);

            content.appendChild(actions);
            card.appendChild(collapsible(`Query Check Actions: ${result.table}`, content));
            return card;
        }

        async function exportValidationReport(results) {
            const response = await fetch('/api/db/export', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ results }),
            });
            const blob = await response.blob();
            const url = URL.createObjectURL(blob);
            const link = document.createElement('a');
            link.href = url;
            link.download = 'db_validation_report.html';
            link.click();
            URL.revokeObjectURL(url);
        }

        function exportRows(result, extension) {
            const columns = result.result_columns || [];
            const rows = result.rows || [];
            const csv = [columns.join(','), ...rows.map((row) => columns.map((column) => JSON.stringify(row[column] ?? '')).join(','))].join('\n');
            const blob = new Blob([csv], { type: 'text/csv' });
            const url = URL.createObjectURL(blob);
            const link = document.createElement('a');
            link.href = url;
            link.download = `${result.table || 'db_result'}.${extension}`;
            link.click();
            URL.revokeObjectURL(url);
        }

        function regionsFromCommand(command) {
            const parts = command.trim().split(/\s+/);
            const commandName = parts[0]?.toLowerCase().replace(/^\/+/, '');
            let regionIndex = 1;
            if ((commandName === 'health' && parts[1]?.toLowerCase() === 'check') ||
                (commandName === 'check' && parts[1]?.toLowerCase() === 'health')) {
                regionIndex = 2;
            }
            const regionArgs = [];
            for (const part of parts.slice(regionIndex)) {
                if (part.startsWith('--')) {
                    break;
                }
                regionArgs.push(part);
            }
            return regionArgs
                .flatMap((part) => part.split(','))
                .map((region) => region.trim())
                .filter((region) => /^\d+$/.test(region));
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

            const regionArgs = [];
            for (const part of parts.slice(regionIndex)) {
                if (part.startsWith('--')) {
                    break;
                }
                regionArgs.push(part);
            }
            if (regionArgs.length === 0) {
                return false;
            }
            const regions = regionArgs.flatMap((part) => part.split(',')).map((region) => region.trim()).filter(Boolean);
            return regions.length > 0 && regions.every((region) => /^\d+$/.test(region));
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
            appendMessage('I could not understand that command. Use /sanity <region> or /sanity <region,region>.', 'bot error');
        }

        async function showInitialProgress(command) {
            const regions = regionsFromCommand(command);
            const suffix = regions.length > 0 ? ` for region ${regions.join(', ')}` : '';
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
            const regions = regionsFromCommand(command);
            const suffix = regions.length > 0 ? ` for region ${regions.join(', ')}` : '';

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
                appendMessage(payload.response || 'No response received.', response.ok ? 'bot' : 'bot error', payload.report_urls || payload.report_url);
                await loadReports();
            } catch (error) {
                appendMessage(`Could not reach the chatbot server. ${error}`, 'bot error');
            } finally {
                send.disabled = false;
            }
        });

        dbTableForm.addEventListener('submit', async (event) => {
            event.preventDefault();
            const tables = dbTablesInput.value.trim();
            if (!tables) {
                return;
            }

            await loadSchemasForTables(tables);
        });

        async function loadSchemasForTables(tables) {
            showView('workspace-view');
            appendDbMessage(tables, 'user');
            dbTablesInput.value = '';
            dbTablesInput.focus();
            dbLoad.disabled = true;
            const skeleton = document.createElement('div');
            skeleton.className = 'skeleton';
            appendDbMessage(skeleton, 'bot');

            try {
                const response = await fetch('/api/db/schema', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ tables, connection: activeConnection() }),
                });
                const payload = await response.json();
                if (!response.ok) {
                    appendDbMessage(payload.error || 'Could not retrieve table schema.', 'bot error');
                    return;
                }
                skeleton.closest('.message')?.remove();
                payload.schemas.forEach(appendSchemaResult);
            } catch (error) {
                skeleton.closest('.message')?.remove();
                appendDbMessage(`Could not reach the DB validation server. ${error}`, 'bot error');
            } finally {
                dbLoad.disabled = false;
            }
        }

        function appendSchemaResult(schema) {
            if (!schema.table_exists) {
                appendDbMessage(`Table does not exist or could not be described: ${schema.table}\n${schema.error || ''}`, 'bot error');
                return;
            }

            appendDbMessage(`Table exists: ${schema.table}`, 'bot');
            rememberTable(schema.table);
            updateInspectorFromSchema(schema);
            loadTablePreview(schema.table);
            appendModeChoice(schema);
        }

        async function loadHistory() {
            renderDataExplorer();
        }

        function updateInspectorFromSchema(schema, stats = {}) {
            tableInfoList.replaceChildren(
                inspectorRow('Total Rows', stats.rows || 'Preview'),
                inspectorRow('Columns', stats.columns || schema.columns.length),
                inspectorRow('Last Updated', stats.last_updated || 'Live Query2 data'),
                inspectorRow('Primary Key', stats.primary_key || schema.primary_keys?.join(', ') || 'Not declared'),
                inspectorRow('Indexes', stats.indexes || 'Not exposed')
            );
            columnDetailsList.replaceChildren();
            schema.columns.slice(0, 24).forEach((column) => {
                const item = document.createElement('li');
                item.appendChild(textElement('strong', column.name));
                item.appendChild(textElement('span', `${column.db_type}${column.primary_key ? ' · primary key' : ''}`, 'meta-line'));
                columnDetailsList.appendChild(item);
            });
        }

        function inspectorRow(label, value) {
            const item = document.createElement('li');
            item.appendChild(textElement('span', label));
            item.appendChild(textElement('strong', String(value)));
            return item;
        }

        async function loadTablePreview(table) {
            try {
                const response = await fetch('/api/db/preview', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ table, connection: activeConnection() }),
                });
                const payload = await response.json();
                if (!response.ok) {
                    return;
                }
                updateInspectorFromSchema(payload.schema, payload.stats);
                const card = document.createElement('div');
                card.className = 'db-card';
                const content = document.createElement('div');
                content.appendChild(textElement('p', `Preview first ${payload.preview.row_count} row(s)`, 'meta-line'));
                if (payload.preview.rows.length > 0) {
                    content.appendChild(buildTable(payload.preview.result_columns, payload.preview.rows));
                }
                card.appendChild(collapsible(`Table Preview: ${table}`, content, false));
                appendDbMessage(card);
            } catch (error) {
                appendDbMessage(`Could not load preview for ${table}. ${error}`, 'bot error');
            }
        }

        async function loadTables() {
            tablesList.replaceChildren(textElement('li', 'Loading tables...'));
            if (!activeConnection()) {
                availableTables = [];
                tablesList.replaceChildren(textElement('li', 'Connect Akamai Query2 to load tables.'));
                updateMetrics();
                return;
            }
            try {
                const response = await fetch('/api/db/tables', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ connection: activeConnection() }),
                });
                const payload = await response.json();
                if (!response.ok) {
                    availableTables = [];
                    tablesList.appendChild(textElement('li', payload.error || 'Could not load tables.'));
                    return;
                }
                availableTables = payload.tables || [];
                updateMetrics();
                renderTables();
            } catch (error) {
                availableTables = [];
                tablesList.replaceChildren(textElement('li', `Could not load tables. ${error}`));
            }
        }

        function renderTables() {
            renderTableGroups();
        }

        function renderTableGroups() {
            tablesList.replaceChildren();
            const query = tableSearch.value.trim().toLowerCase();
            const visibleTables = query
                ? availableTables.filter((table) => table.toLowerCase().includes(query))
                : availableTables;

            renderSidebarTableList(recentTablesList, recentTables.filter((table) => !query || table.toLowerCase().includes(query)), 'No recent tables.');
            renderSidebarTableList(favoriteTablesList, favoriteTables.filter((table) => !query || table.toLowerCase().includes(query)), 'No favorites yet.');

            if (availableTables.length === 0) {
                tablesList.appendChild(textElement('li', 'No tables found.'));
                return;
            }
            if (visibleTables.length === 0) {
                tablesList.appendChild(textElement('li', 'No matching tables.'));
                return;
            }

            renderSidebarTableList(tablesList, visibleTables, 'No matching tables.');
        }

        function renderSidebarTableList(listElement, tables, emptyText) {
            listElement.replaceChildren();
            if (!tables || tables.length === 0) {
                listElement.appendChild(textElement('li', emptyText));
                return;
            }
            tables.slice(0, 120).forEach((table) => {
                const item = document.createElement('li');
                const button = document.createElement('button');
                button.type = 'button';
                button.textContent = table;
                button.addEventListener('click', () => loadSchemasForTables(table));
                item.appendChild(button);
                listElement.appendChild(item);
            });
        }

        async function testConnectionProfile(connection) {
            const response = await fetch('/api/db/connection/test', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(connection),
            });
            const payload = await response.json();
            return { ...payload, ok: response.ok };
        }

        connectionForm.addEventListener('submit', async (event) => {
            event.preventDefault();
            const data = Object.fromEntries(new FormData(connectionForm).entries());
            connectionStatus.textContent = `Testing ${data.name || 'connection'}...`;
            const testResult = await testConnectionProfile(data);
            const connection = { ...data, status: testResult.status === 'connected' ? 'connected' : 'disconnected' };
            savedConnections = [connection, ...savedConnections.filter((item) => item.name !== connection.name).map((item) => ({ ...item, status: connection.status === 'connected' ? 'disconnected' : item.status }))];
            setActiveConnectionLabel(connection.status === 'connected' ? `${connection.name} Connected` : (activeConnection() ? `${activeConnection().name} Connected` : 'No DB Connected'));
            if (connection.status === 'connected') {
                localStorage.setItem('active-db', JSON.stringify(connection));
                resetDbChat();
            }
            renderConnections();
            updateMetrics();
            connectionStatus.textContent = connection.status === 'connected'
                ? (testResult.message || `${connection.name} saved and connected.`)
                : (testResult.message || `${connection.name} saved, but the connection failed.`);
            connectionModal.classList.remove('active');
            connectionForm.reset();
            refreshDatabaseMetadata();
        });

        async function refreshDatabaseMetadata() {
            await loadTables();
            renderTableGroups();
            renderDataExplorer();
        }

        document.querySelector('#test-connection').addEventListener('click', async () => {
            const data = Object.fromEntries(new FormData(connectionForm).entries());
            const payload = await testConnectionProfile(data);
            connectionStatus.textContent = payload.message || 'Connection test complete.';
        });

        newConnectionButton.addEventListener('click', () => connectionModal.classList.add('active'));
        closeConnectionModal.addEventListener('click', () => connectionModal.classList.remove('active'));
        connectionModal.addEventListener('click', (event) => {
            if (event.target === connectionModal) {
                connectionModal.classList.remove('active');
            }
        });

        if (aiQueryForm) {
            aiQueryForm.addEventListener('submit', async (event) => {
                event.preventDefault();
                const response = await fetch('/api/db/ai-query', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ table: aiTableInput.value, question: aiQuestionInput.value }),
                });
                const payload = await response.json();
                if (!response.ok) {
                    aiQueryResults.textContent = payload.error || 'Could not generate SQL.';
                    return;
                }
                aiSqlEditor.value = payload.generated_sql;
                sqlPanel.textContent = payload.generated_sql;
                aiRequestCount += 1;
                updateMetrics();
                rememberTable(payload.table);
            });
        }

        if (runAiSql) {
            runAiSql.addEventListener('click', async () => {
                const response = await fetch('/api/db/run-sql', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ sql: aiSqlEditor.value }),
                });
                const payload = await response.json();
                aiQueryResults.replaceChildren();
                if (!response.ok) {
                    aiQueryResults.appendChild(textElement('p', payload.error || 'SQL execution failed.', 'failed'));
                    return;
                }
                queryCount += 1;
                updateMetrics();
                aiQueryResults.appendChild(textElement('p', `${payload.row_count} row(s) returned in ${payload.execution_ms} ms`, 'meta-line'));
                if (payload.rows.length > 0) {
                    aiQueryResults.appendChild(buildTable(payload.result_columns, payload.rows));
                }
            });
        }

        if (copyAiSql) copyAiSql.addEventListener('click', () => copyText(aiSqlEditor.value, copyAiSql));

        refreshReports.addEventListener('click', loadReports);
        tableSearch.addEventListener('input', renderTables);
        refreshTables.addEventListener('click', loadTables);
        if (refreshTablesSecondary) refreshTablesSecondary.addEventListener('click', loadTables);
        if (quickConnectButton) quickConnectButton.addEventListener('click', () => connectionModal.classList.add('active'));
        if (refreshHistory) refreshHistory.addEventListener('click', loadHistory);
        normalizeConnections();
        loadReports();
        renderConnections();
        renderDataExplorer();
        updateMetrics();
        loadTables();
        loadHistory();
        renderLucideIcons();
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
    report_paths = report.get("report_paths") or []
    if report_paths:
        payload["report_urls"] = [url_for("report_file", filename=Path(report_path).name) for report_path in report_paths]
    return jsonify(payload)


@app.post("/api/db/schema")
def db_schema():
    payload = request.get_json(silent=True) or {}
    connection = payload.get("connection") or {}
    try:
        if connection and not is_query2_connection(connection):
            schemas = describe_database_tables(connection, payload.get("tables", ""))
        else:
            schemas = describe_tables(payload.get("tables", ""))
    except (DBValidationError, DBConnectionError, Exception) as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"schemas": schemas})


@app.route("/api/db/tables", methods=["GET", "POST"])
def db_tables():
    payload = request.get_json(silent=True) or {}
    connection = payload.get("connection") or {}
    try:
        if request.method == "POST" and connection and not is_query2_connection(connection):
            tables = list_database_tables(connection)
        else:
            tables = list_tables()
    except (DBValidationError, DBConnectionError, Exception) as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"tables": tables})


@app.post("/api/db/validate")
def db_validate():
    payload = request.get_json(silent=True) or {}
    validations = payload.get("validations") or []
    connection = payload.get("connection") or {}
    if not isinstance(validations, list):
        return jsonify({"error": "validations must be a list."}), 400

    try:
        if connection and not is_query2_connection(connection):
            results = validate_database_tables(connection, validations)
        else:
            results = validate_tables(validations)
    except (DBValidationError, DBConnectionError, Exception) as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"results": results})


@app.post("/api/db/query")
def db_query():
    payload = request.get_json(silent=True) or {}
    queries = payload.get("queries") or []
    connection = payload.get("connection") or {}
    if not isinstance(queries, list):
        return jsonify({"error": "queries must be a list."}), 400

    try:
        if connection and not is_query2_connection(connection):
            results = query_database_tables(connection, queries)
        else:
            results = query_tables(queries)
    except (DBValidationError, DBConnectionError, Exception) as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"results": results})


@app.post("/api/db/preview")
def db_preview():
    payload = request.get_json(silent=True) or {}
    connection = payload.get("connection") or {}
    try:
        table = str(payload.get("table", "")).strip()
        if connection and not is_query2_connection(connection):
            result = preview_database_table(connection, table)
        else:
            result = preview_table(table)
    except (DBValidationError, DBConnectionError, Exception) as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


@app.post("/api/db/ai-query")
def db_ai_query():
    payload = request.get_json(silent=True) or {}
    try:
        result = generate_ai_query(payload.get("question", ""), payload.get("table", ""))
    except DBValidationError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


@app.post("/api/db/run-sql")
def db_run_sql():
    payload = request.get_json(silent=True) or {}
    try:
        result = run_select_sql(payload.get("sql", ""))
    except DBValidationError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


@app.post("/api/db/connection/test")
def db_connection_test():
    payload = request.get_json(silent=True) or {}
    name = connection_name(payload)
    db_type = str(payload.get("type") or payload.get("database_type") or "Query2").strip()
    try:
        if is_query2_connection(payload) or is_mysql_connection(payload) or is_postgres_connection(payload):
            test_database_connection(payload)
        else:
            raise DBConnectionError("Only Akamai Query2, MySQL, and PostgreSQL connections are supported.")
    except DBConnectionError as exc:
        return jsonify({"name": name, "type": db_type, "status": "disconnected", "message": str(exc)}), 400
    except Exception as exc:
        return jsonify({"name": name, "type": db_type, "status": "disconnected", "message": str(exc)}), 400
    return jsonify({"name": name, "type": db_type, "status": "connected", "message": f"{name} connection successful."})


@app.get("/api/db/history")
def db_history():
    return jsonify({"history": VALIDATION_HISTORY})


@app.post("/api/db/export")
def db_export():
    payload = request.get_json(silent=True) or {}
    html_report = export_validation_report_html(payload.get("results") or [])
    return Response(
        html_report,
        mimetype="text/html",
        headers={"Content-Disposition": "attachment; filename=db_validation_report.html"},
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)