"""
JARVIS plugin — Personal Identity Memory & Recognition Management.

Allows authorized users (with explicit consent) to register, list, update,
delete, and export person identities, and manage face/speaker recognition.
"""

from __future__ import annotations

import json

from core import outcome
from core.identity_engine import IdentityManager

_MANAGER: IdentityManager | None = None


def _get_manager() -> IdentityManager:
    global _MANAGER
    if _MANAGER is None:
        _MANAGER = IdentityManager()
    return _MANAGER


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "list").strip().lower()
        mgr = _get_manager()

        if action == "register":
            full_name = str(params.get("full_name") or "").strip()
            preferred_name = str(params.get("preferred_name") or "").strip()
            relationship = str(params.get("relationship") or "").strip()
            consent = bool(params.get("consent", False))
            if not full_name:
                return outcome.failed("identity_manager", "full_name is required to register a person.")
            if not consent:
                return outcome.failed(
                    "identity_manager",
                    "Explicit consent from the person is required before registering their identity.",
                )
            pid = mgr.store.register_person(
                full_name=full_name,
                preferred_name=preferred_name,
                relationship=relationship,
                consent_status="granted",
            )
            return f"Registered {full_name} (ID: {pid}) with explicit consent."

        if action == "list":
            people = mgr.store.list_people()
            if not people:
                return "No people are currently registered in JARVIS identity memory."
            names = [f"{p['full_name']} ({p['preferred_name']})" for p in people]
            return f"Registered people ({len(people)}): " + ", ".join(names)

        if action == "delete":
            pid = str(params.get("person_id") or "").strip()
            if not pid:
                return outcome.failed("identity_manager", "person_id is required to delete a person.")
            deleted = mgr.store.delete_person(pid)
            if deleted:
                return f"Deleted person {pid} and all associated biometric profiles."
            return outcome.failed("identity_manager", f"Person {pid} not found.")

        if action == "export":
            data = mgr.store.export_identity_data()
            return json.dumps(data, indent=2)

        if action == "clear_history":
            count = mgr.store.clear_history()
            return f"Cleared {count} recognition history entries."

        if action == "set_mode":
            mode = str(params.get("mode") or "balanced").strip().lower()
            if mode not in ("low_resource", "balanced", "high_accuracy"):
                return outcome.failed("identity_manager", "mode must be low_resource, balanced, or high_accuracy.")
            mgr.mode = mode
            return f"Identity recognition mode set to {mode}."

        return outcome.failed("identity_manager", f"Unknown action: {action}")
    except Exception as exc:
        return outcome.failed("identity_manager", f"Identity manager error: {exc}")


PLUGIN = {
    "name": "identity_manager",
    "description": (
        "Manage JARVIS personal identity memory: register people with explicit consent, "
        "list registered people, delete profiles, export identity data, or clear recognition history."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["register", "list", "delete", "export", "clear_history", "set_mode"],
                "description": "Operation to perform.",
            },
            "full_name": {"type": "STRING", "description": "Full name of the person."},
            "preferred_name": {"type": "STRING", "description": "Preferred name."},
            "relationship": {"type": "STRING", "description": "Optional relationship."},
            "consent": {"type": "BOOLEAN", "description": "Must be true (explicit consent) to register."},
            "person_id": {"type": "STRING", "description": "Person UUID for delete/update."},
            "mode": {"type": "STRING", "enum": ["low_resource", "balanced", "high_accuracy"]},
        },
        "required": ["action"],
    },
    "tier": "extra",
    "brief": "Manage persistent face & voice identity memory.",
}
