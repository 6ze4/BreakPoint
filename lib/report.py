"""Render and save audit reports."""
from datetime import datetime
from pathlib import Path

from . import paths
from .auditor import AuditResult


def to_markdown(result: AuditResult, project: str, project_type: str, entry: str, engine: str) -> str:
    lines = ["# BreakPoint Security Report", "",
             f"- Project: `{project}` ({project_type})", f"- Entry point: `{entry}`",
             f"- Generated: {datetime.now():%Y-%m-%d %H:%M}",
             f"- AI engine: {engine}; {result.ai_requests_ok}/{result.ai_requests_total} requests succeeded",
             f"- Reported token usage: {result.input_tokens:,} in / {result.output_tokens:,} out",
             f"- Findings: {len(result.findings)}", ""]
    if result.problems:
        lines += ["## Coverage is INCOMPLETE", ""] + [f"- {p}" for p in result.problems] + [""]
    if not result.findings:
        lines += ["No issues were detected by the checks that ran. This does not prove the project is secure.", ""]
    for number, f in enumerate(result.findings, 1):
        where = f"{f.file}:{f.line}" if f.line else f.file
        lines += [f"## {number}. [{f.severity.upper()}] {f.title}", "",
                  f"- Skill: {f.skill}", f"- Location: `{where}`", f"- Detected by: {f.source}", "",
                  f.description, "", f"**Fix:** {f.fix}", ""]
    return "\n".join(lines)


def save(markdown: str) -> Path:
    paths.REPORTS.mkdir(parents=True, exist_ok=True)
    path = paths.REPORTS / f"audit-{datetime.now():%Y%m%d-%H%M%S}.md"
    path.write_text(markdown, encoding="utf-8")
    return path
