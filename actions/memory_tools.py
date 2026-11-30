"""
Memory tools for JARVIS — persistent, local conversation memory.

save_memory   — remember a preference, project, person, wish, or note.
recall_memory — search everything JARVIS has stored, by keyword.

Both read and write memory/memory/long_term.json through memory_manager.py —
nothing leaves the machine, nothing is sent to any API.
"""

from __future__ import annotations

from memory.memory_manager import (
    update_memory, search_memory, all_entries_for_ui, forget,
)


# ── Dispatcher ──────────────────────────────────────────────────────────────

def memory_tools_dispatch(parameters: dict = None,
                          response=None, player=None,
                          session_memory=None) -> str:
    params = parameters or {}
    action = str(params.get("action", "")).lower().strip()

    if action == "save":
        category = str(params.get("category", "notes")).strip()
        key      = str(params.get("key", "")).strip()
        value    = str(params.get("value", "")).strip()
        if not key or not value:
            return "memory save needs both a key and a value."
        valid = {"identity", "preferences", "projects", "relationships", "wishes", "notes"}
        if category not in valid:
            category = "notes"
        update_memory({category: {key: {"value": value}}})
        return f"Remembered: {category}/{key} = {value}"

    if action == "recall":
        query = str(params.get("query", "")).strip()
        limit = int(params.get("limit", 8))
        return search_memory(query, limit=limit)

    if action == "list":
        rows = all_entries_for_ui()
        if not rows:
            return "Nothing stored yet."
        lines = [f"{r['category']}/{r['key']}: {r['value']} (updated {r['updated']})"
                 for r in rows[:40]]
        more = f"\n(+{len(rows) - 40} more)" if len(rows) > 40 else ""
        return "Everything JARVIS remembers:\n" + "\n".join(lines) + more

    if action == "forget":
        category = str(params.get("category", "notes")).strip()
        key      = str(params.get("key", "")).strip()
        if not key:
            return "memory forget needs a key."
        return forget(key, category)

    return ("Unknown memory action. Use 'save', 'recall', 'list', or 'forget'.")


# ── Tool declaration (auto-discovered by core/action_loader.py) ────────────

TOOL = {
    "name": "memory_tools",
    "description": (
        "Read and write JARVIS's persistent local memory. "
        "Actions: save (remember a fact), recall (search by keyword), "
        "list (show everything stored), forget (remove a fact). "
        "Memory never leaves this machine."
    ),
    "brief": "Persistent local memory: save, recall, list, forget.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "save | recall | list | forget",
            },
            "category": {
                "type": "STRING",
                "description": "identity | preferences | projects | relationships | wishes | notes",
            },
            "key": {
                "type": "STRING",
                "description": "Short name for the fact.",
            },
            "value": {
                "type": "STRING",
                "description": "The fact itself (for save).",
            },
            "query": {
                "type": "STRING",
                "description": "Keyword to search stored facts for (for recall).",
            },
            "limit": {
                "type": "INTEGER",
                "description": "Max results for recall (default 8).",
            },
        },
        "required": ["action"],
    },
    "handler": memory_tools_dispatch,
    "tier": "core",
}
