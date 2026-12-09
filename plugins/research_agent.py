"""JARVIS plugin — Autonomous Research Agent (saves Markdown report to Desktop + opens tabs)."""
from __future__ import annotations

import re
from pathlib import Path

from core import gemini, platform_adapter

PLUGIN = {
    "name": "research_agent",
    "description": (
        "Research any topic, project, or product (components, prices in INR, where to buy, "
        "GitHub/YouTube references), save a Markdown report to Desktop, and open top links."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "topic": {
                "type": "STRING",
                "description": "Topic or project to research, e.g. 'ESP32 smart door lock'.",
            },
            "open_tabs": {
                "type": "BOOLEAN",
                "description": "Whether to open top reference URLs in the browser (default true).",
            },
        },
        "required": ["topic"],
    },
}


def _slug(text: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", (text or "research").strip()).strip("_")[:48] or "research"


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        topic = (parameters or {}).get("topic", "").strip()
        if not topic:
            return "Tell me what topic you want me to research."
        open_tabs = (parameters or {}).get("open_tabs", True)

        prompt = (
            f"Research this topic thoroughly for an Indian builder/developer: {topic}\n"
            "Return JSON with keys:\n"
            '  "summary": short 3-line executive summary,\n'
            '  "components": list of strings (item + approx INR price),\n'
            '  "where_to_buy": list of strings (Amazon.in, Robu.in, Flipkart, etc.),\n'
            '  "projects": list of strings (GitHub/YouTube/Instructables ideas),\n'
            '  "urls": list of 3-5 useful reference URLs (real, well-known docs/repos/stores)\n'
        )
        data = gemini.as_json(prompt, tier=gemini.SMART) or {}
        summary = str(data.get("summary") or f"Research notes for {topic}.")
        components = [str(x) for x in (data.get("components") or [])]
        stores = [str(x) for x in (data.get("where_to_buy") or ["Robu.in", "Amazon.in"])]
        projects = [str(x) for x in (data.get("projects") or [])]
        urls = [str(u) for u in (data.get("urls") or []) if str(u).startswith("http")]

        out_dir = Path.home() / "Desktop" / "JARVIS_Research"
        out_dir.mkdir(parents=True, exist_ok=True)
        report = out_dir / f"{_slug(topic)}.md"
        md = [
            f"# {topic}",
            "",
            "## Summary",
            summary,
            "",
            "## Components & Estimated Prices (INR)",
            *[f"- {c}" for c in components],
            "",
            "## Where to Buy",
            *[f"- {s}" for s in stores],
            "",
            "## Similar Projects & References",
            *[f"- {p}" for p in projects],
            *[f"- {u}" for u in urls],
        ]
        report.write_text("\n".join(md), encoding="utf-8")

        if open_tabs and urls:
            adapter = platform_adapter.get_adapter()
            for u in urls[:5]:
                adapter.open_url(u)

        if player is not None:
            player.show_content(f"Research: {topic}", "\n".join(md[:25]))

        return f"Research saved to {report} ({len(urls)} reference tabs opened)."
    except Exception as exc:
        return f"Research failed: {exc}"
