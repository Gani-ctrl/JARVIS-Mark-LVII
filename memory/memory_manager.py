import json
import re
from datetime import datetime
from pathlib import Path
import sys
from threading import Lock

try:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity as _sk_cosine
    _HAS_SKLEARN = True
except Exception:
    _HAS_SKLEARN = False


def get_base_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        from core.paths import get_data_dir
        return get_data_dir()
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


BASE_DIR          = get_base_dir()
MEMORY_DIR        = BASE_DIR / "memory"
MEMORY_PATH       = MEMORY_DIR / "long_term.json"
USER_PROFILES_DIR = MEMORY_DIR / "users"
_lock             = Lock()
MAX_VALUE_LENGTH  = 380

MEMORY_MAX_CHARS        = 200_000
PROMPT_CORE_CHARS       = 900
PROMPT_INDEX_CHARS      = 420
PROMPT_MAX_PER_CATEGORY = 6

_active_person_id: str | None = None
_active_person_name: str = ""


def set_active_person(person_id: str | None, name: str = "") -> None:
    """Bind the active memory namespace to the recognized face/voice user."""
    global _active_person_id, _active_person_name
    _active_person_id = (person_id or "").strip() or None
    _active_person_name = (name or "").strip()


def get_active_person() -> tuple[str | None, str]:
    """Return (active_person_id, active_person_name)."""
    return _active_person_id, _active_person_name


def _resolve_memory_path(person_id: str | None = None) -> Path:
    pid = (person_id if person_id is not None else _active_person_id) or ""
    pid = re.sub(r"[^a-zA-Z0-9_-]", "", pid)
    if pid:
        return USER_PROFILES_DIR / f"{pid}.json"
    return MEMORY_PATH


def _empty_memory() -> dict:
    return {
        "identity":      {},
        "preferences":   {},
        "projects":      {},
        "relationships": {},
        "wishes":        {},
        "notes":         {},
    }


def load_memory(person_id: str | None = None) -> dict:
    path = _resolve_memory_path(person_id)
    if not path.exists():
        base = _empty_memory()
        if (person_id or _active_person_id) and _active_person_name:
            base["identity"]["name"] = {
                "value": _active_person_name,
                "updated": datetime.now().strftime("%Y-%m-%d"),
            }
        return base
    with _lock:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                base = _empty_memory()
                for key in base:
                    if key not in data:
                        data[key] = {}
                return data
            return _empty_memory()
        except Exception as e:
            print(f"[Memory] Load error: {e}")
            return _empty_memory()


def _all_entries(memory: dict) -> list[tuple]:
    entries = []
    for cat, items in memory.items():
        if not isinstance(items, dict):
            continue
        for key, entry in items.items():
            if isinstance(entry, dict) and "value" in entry:
                entries.append((cat, key, entry))
    return entries


_trim_notifier = None


def set_trim_notifier(fn) -> None:
    global _trim_notifier
    _trim_notifier = fn


def _trim_to_limit(memory: dict) -> dict:
    if len(json.dumps(memory, ensure_ascii=False)) <= MEMORY_MAX_CHARS:
        return memory
    entries = _all_entries(memory)
    entries.sort(key=lambda t: t[2].get("updated", "0000-00-00"))
    dropped = []
    for cat, key, _ in entries:
        if len(json.dumps(memory, ensure_ascii=False)) <= MEMORY_MAX_CHARS:
            break
        del memory[cat][key]
        dropped.append(f"{cat}/{key}")
    if dropped and _trim_notifier:
        try:
            _trim_notifier(
                f"SYS: Memory full — forgot {len(dropped)} oldest entries "
                f"({', '.join(dropped[:3])}{'…' if len(dropped) > 3 else ''})"
            )
        except Exception:
            pass
    return memory


def save_memory(memory: dict, person_id: str | None = None) -> None:
    if not isinstance(memory, dict):
        return
    memory = _trim_to_limit(memory)
    path = _resolve_memory_path(person_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        path.write_text(
            json.dumps(memory, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )


def _truncate_value(val: str) -> str:
    if isinstance(val, str) and len(val) > MAX_VALUE_LENGTH:
        return val[:MAX_VALUE_LENGTH].rstrip() + "…"
    return val


def _recursive_update(target: dict, updates: dict) -> bool:
    changed = False
    for key, value in updates.items():
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        if isinstance(value, dict) and "value" not in value:
            if key not in target or not isinstance(target[key], dict):
                target[key] = {}
                changed = True
            if _recursive_update(target[key], value):
                changed = True
        else:
            new_val  = _truncate_value(str(value["value"] if isinstance(value, dict) else value))
            entry    = {"value": new_val, "updated": datetime.now().strftime("%Y-%m-%d")}
            existing = target.get(key, {})
            if not isinstance(existing, dict) or existing.get("value") != new_val:
                target[key] = entry
                changed = True
    return changed


def update_memory(memory_update: dict, person_id: str | None = None) -> dict:
    if not isinstance(memory_update, dict) or not memory_update:
        return load_memory(person_id)
    memory = load_memory(person_id)
    if _recursive_update(memory, memory_update):
        save_memory(memory, person_id)
        print(f"[Memory] Saved ({person_id or _active_person_id or 'default'}): {list(memory_update.keys())}")
    return memory


def _entry_value(entry) -> str:
    if isinstance(entry, dict):
        return str(entry.get("value", "") or "").strip()
    return str(entry or "").strip()


def _pretty(key: str) -> str:
    return key.replace("_", " ").strip()


_CATEGORY_LABELS = {
    "preferences":   "Preferences",
    "projects":      "Active projects / goals",
    "relationships": "People in their life",
    "wishes":        "Wishes / plans",
    "notes":         "Notes",
}

_IDENTITY_FIELDS = ["name", "age", "birthday", "city", "job",
                    "language", "school", "nationality"]

# Facts the person told JARVIS in the first-run onboarding conversation
# (core/onboarding_flow.py), phrased as instructions the model can act on
# rather than bare "Key: value" lines.
_IDENTITY_PHRASES = {
    "preferred_language": (
        "Prefers replies in: {} (if their current message is in a different "
        "language, answer in that language instead)"),
    "working_hours": (
        "Usual working hours: {} (treat times outside this as their free time "
        "when suggesting reminders or scheduling)"),
    "help_wanted": "Mainly wants help with: {}",
}


def format_memory_for_prompt(memory: dict | None = None, person_id: str | None = None) -> str:
    if memory is None:
        memory = load_memory(person_id)
    if not memory:
        return ""

    core_lines: list[str] = []
    identity = memory.get("identity", {}) or {}
    for field in _IDENTITY_FIELDS:
        val = _entry_value(identity.get(field))
        if not val:
            continue
        if field == "language":
            core_lines.append(
                f"Has spoken to you in: {val} (an observation about the past — "
                f"always answer in the language of their CURRENT message)"
            )
        else:
            core_lines.append(f"{field.title()}: {val}")
    for key, entry in identity.items():
        if key in _IDENTITY_FIELDS:
            continue
        val = _entry_value(entry)
        if not val:
            continue
        if key in _IDENTITY_PHRASES:  # answers from the onboarding conversation
            core_lines.append(_IDENTITY_PHRASES[key].format(val))
        else:
            core_lines.append(f"{_pretty(key).title()}: {val}")

    rest: list[tuple[str, str, str, str]] = []
    for cat in _CATEGORY_LABELS:
        for key, entry in (memory.get(cat, {}) or {}).items():
            val = _entry_value(entry)
            if not val:
                continue
            updated = (entry.get("updated", "") if isinstance(entry, dict) else "") or "0000-00-00"
            rest.append((updated, cat, key, val))
    rest.sort(key=lambda t: t[0], reverse=True)

    used = sum(len(l) + 1 for l in core_lines)
    shown: dict[str, list[str]] = {}
    overflow: dict[str, list[str]] = {}

    per_cat_used: dict[str, int] = {}
    for _updated, cat, key, val in rest:
        line = f"  - {_pretty(key).title()}: {val}"
        if (per_cat_used.get(cat, 0) < PROMPT_MAX_PER_CATEGORY
                and used + len(line) + 1 <= PROMPT_CORE_CHARS):
            shown.setdefault(cat, []).append(line)
            per_cat_used[cat] = per_cat_used.get(cat, 0) + 1
            used += len(line) + 1
        else:
            overflow.setdefault(cat, []).append(_pretty(key))

    indexed: list[str] = []
    if overflow:
        cats   = [c for c in _CATEGORY_LABELS if overflow.get(c)]
        cursor = {c: 0 for c in cats}
        while cats:
            for cat in list(cats):
                i = cursor[cat]
                if i >= len(overflow[cat]):
                    cats.remove(cat)
                    continue
                indexed.append(overflow[cat][i])
                cursor[cat] = i + 1

    for cat, label in _CATEGORY_LABELS.items():
        if shown.get(cat):
            core_lines.append("")
            core_lines.append(f"{label}:")
            core_lines.extend(shown[cat])

    if not core_lines and not indexed:
        return ""

    out = [
        "[WHAT YOU KNOW ABOUT THIS PERSON — use naturally, never recite like a list]",
        *core_lines,
    ]

    if indexed:
        budget, names = PROMPT_INDEX_CHARS, []
        for n in indexed:
            if budget - len(n) - 2 < 0:
                break
            names.append(n)
            budget -= len(n) + 2
        if names:
            out.append("")
            out.append(
                "[ALSO REMEMBERED — values not shown here. Call recall_memory "
                "with a keyword to read any of these before saying you do not know]"
            )
            out.append(", ".join(names)
                       + (f" (+{len(indexed) - len(names)} more)"
                          if len(indexed) > len(names) else ""))

    return "\n".join(out) + "\n"


def _score(query_words: list[str], cat: str, key: str, value: str) -> float:
    hay_key = _pretty(key).lower()
    hay_val = value.lower()
    score   = 0.0
    for w in query_words:
        if not w:
            continue
        if w == hay_key:
            score += 10.0
        elif w in hay_key:
            score += 6.0
        if w in hay_val:
            score += 3.0
        if w in cat:
            score += 1.0
    return score


def rag_recall_memory(query: str, limit: int = 8, person_id: str | None = None) -> list[dict]:
    """Retrieve ranked memory facts & past session summaries using hybrid TF-IDF + lexical scoring."""
    memory = load_memory(person_id)
    docs: list[dict] = []

    for cat, items in memory.items():
        if not isinstance(items, dict):
            continue
        for key, entry in items.items():
            val = _entry_value(entry)
            if not val:
                continue
            docs.append({
                "category": cat,
                "key": key,
                "value": val,
                "text": f"{cat} {_pretty(key)}: {val}",
                "updated": entry.get("updated", "") if isinstance(entry, dict) else "",
            })

    for idx, sess in enumerate(memory.get("sessions", []) or []):
        if isinstance(sess, dict) and sess.get("summary"):
            docs.append({
                "category": "session",
                "key": f"session_{sess.get('date', idx)}",
                "value": sess["summary"],
                "text": f"session {sess.get('date', '')}: {sess['summary']}",
                "updated": sess.get("date", ""),
            })

    if not docs:
        return []

    q = (query or "").strip()
    if not q:
        return [{**d, "score": 1.0} for d in docs[:max(1, limit)]]

    words = [w for w in re.split(r"[^\w]+", q.lower()) if len(w) > 1]
    tfidf_scores = [0.0] * len(docs)
    if _HAS_SKLEARN and len(docs) >= 1:
        try:
            vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
            mat = vec.fit_transform([d["text"] for d in docs])
            qvec = vec.transform([q])
            tfidf_scores = _sk_cosine(qvec, mat).flatten().tolist()
        except Exception:
            tfidf_scores = [0.0] * len(docs)

    ranked: list[tuple[float, dict]] = []
    for doc, sem_score in zip(docs, tfidf_scores):
        lex = _score(words, doc["category"], doc["key"], doc["value"])
        combined = (sem_score * 12.0) + lex
        if combined > 0.0:
            ranked.append((combined, {**doc, "score": round(float(combined), 3)}))

    ranked.sort(key=lambda r: (-r[0], r[1]["key"]))
    return [item for _s, item in ranked[:max(1, limit)]]


def search_memory(query: str, limit: int = 8, person_id: str | None = None) -> str:
    """Find stored facts matching `query` via RAG retrieval. Backs the recall_memory tool."""
    hits = rag_recall_memory(query, limit=limit, person_id=person_id)
    if not hits:
        return (f"Nothing stored about '{query}'." if query
                else "I have not stored anything about this person yet.")

    lines = [f"{h['category']}/{_pretty(h['key'])}: {h['value']}" for h in hits]
    head  = (f"Stored facts matching '{query}':" if query
             else "Everything currently stored:")
    return head + "\n" + "\n".join(lines)


def all_entries_for_ui(person_id: str | None = None) -> list[dict]:
    memory = load_memory(person_id)
    rows = []
    for cat, items in memory.items():
        if not isinstance(items, dict):
            continue
        for key, entry in items.items():
            val = _entry_value(entry)
            if not val:
                continue
            rows.append({
                "category": cat,
                "key":      key,
                "value":    val,
                "updated":  (entry.get("updated", "") if isinstance(entry, dict) else ""),
            })
    rows.sort(key=lambda r: (r["updated"] or "0000-00-00"), reverse=True)
    return rows


def remember(key: str, value: str, category: str = "notes", person_id: str | None = None) -> str:
    valid = {"identity", "preferences", "projects", "relationships", "wishes", "notes"}
    if category not in valid:
        category = "notes"
    update_memory({category: {key: {"value": value}}}, person_id=person_id)
    return f"Remembered: {category}/{key} = {value}"


def forget(key: str, category: str = "notes", person_id: str | None = None) -> str:
    memory = load_memory(person_id)
    cat    = memory.get(category, {})
    if key in cat:
        del cat[key]
        memory[category] = cat
        save_memory(memory, person_id=person_id)
        return f"Forgotten: {category}/{key}"
    return f"Not found: {category}/{key}"


forget_memory = forget


def delete_all_memory(person_id: str | None = None) -> bool:
    """Delete everything stored for one person (the 'delete all' button).
    Returns True if a memory file existed and was removed."""
    path = _resolve_memory_path(person_id)
    with _lock:
        try:
            path.unlink()
            print(f"[Memory] Deleted all memory for {person_id or _active_person_id or 'default'}")
            return True
        except FileNotFoundError:
            return False

_SESSION_MAX = 5


def save_session_summary(summary: str, language: str = "", person_id: str | None = None) -> None:
    summary = (summary or "").strip()
    if not summary:
        return
    memory   = load_memory(person_id)
    sessions = memory.get("sessions", [])
    if not isinstance(sessions, list):
        sessions = []
    entry: dict = {
        "date":    datetime.now().strftime("%Y-%m-%d"),
        "summary": summary[:280],
    }
    if language:
        entry["language"] = language
    sessions.append(entry)
    memory["sessions"] = sessions[-_SESSION_MAX:]
    save_memory(memory, person_id=person_id)
    print(f"[Memory] Session saved ({entry['date']}): {summary[:60]}…")


def pop_last_session(person_id: str | None = None) -> dict | None:
    path = _resolve_memory_path(person_id)
    with _lock:
        if not path.exists():
            return None
        try:
            memory   = json.loads(path.read_text(encoding="utf-8"))
            sessions = memory.get("sessions", [])
            if not isinstance(sessions, list) or not sessions:
                return None
            entry = sessions.pop()
            memory["sessions"] = sessions
            path.write_text(
                json.dumps(memory, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            return entry
        except Exception as e:
            print(f"[Memory] pop_last_session error: {e}")
            return None
