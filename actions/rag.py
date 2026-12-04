"""
Local file intelligence for JARVIS — lightweight, permission-gated RAG.

Indexes only folders the user explicitly chooses. Never scans the whole
filesystem. Uses scikit-learn TfidfVectorizer (already installed) for
document search — no large embedding model download, no vector database,
runs entirely on CPU.

Design principles:
  * Opt-in: the user selects which folders to index
  * Transparent: every indexed file is listed and can be removed
  * Local: index lives in memory/data/rag_index.json, never leaves the machine
  * Mutable: add folders, remove folders, rebuild the index at any time
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from memory import config_manager
from memory.config_manager import get_plugin_config, save_plugin_config

_NAMESPACE = "rag"
_INDEX_PATH = config_manager.get_base_dir() / "data" / "rag_index.json"

# File types we can actually read as text (or extract with installed readers)
_TEXT_EXTENSIONS = {
    ".txt", ".md", ".py", ".js", ".ts", ".html", ".css", ".json", ".xml",
    ".csv", ".log", ".ini", ".yaml", ".yml", ".toml", ".cfg", ".conf",
    ".sh", ".bat", ".ps1", ".rb", ".go", ".rs", ".java", ".c", ".cpp",
    ".h", ".hpp", ".rtf", ".org", ".rst",
}
_RICH_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".pptx"}
_ALL_INDEXABLE_EXTENSIONS = _TEXT_EXTENSIONS | _RICH_EXTENSIONS

_MAX_FILE_BYTES = 10_000_000   # skip files larger than 10 MB


class RagIndex:
    """In-memory TF-IDF index over user-chosen folders."""

    def __init__(self):
        self._folders: list[str] = []      # absolute paths
        self._files: list[dict] = []       # {path, name, text}
        self._vectorizer: Optional[TfidfVectorizer] = None
        self._matrix = None
        self._loaded = False

    # ── persistence ──────────────────────────────────────────────────

    def _load_stored(self) -> None:
        """Read the stored folder list from config (not the index itself)."""
        stored = get_plugin_config(_NAMESPACE)
        self._folders = stored.get("folders", [])

    def _save_stored(self) -> None:
        save_plugin_config(_NAMESPACE, {"folders": self._folders})

    # ── folder management ────────────────────────────────────────────

    def folders(self) -> list[str]:
        if not self._loaded:
            self._load_stored()
            self._loaded = True
        return list(self._folders)

    def add_folder(self, path: str) -> str:
        p = str(Path(path).expanduser().resolve())
        if not Path(p).is_dir():
            return f"Not a directory: {p}"
        if not self._loaded:
            self._load_stored()
            self._loaded = True
        already = p in self._folders
        if not already:
            self._folders.append(p)
            self._save_stored()
        self._rebuild()
        verb = "Re-indexed" if already else "Indexing completed"
        return f"{verb}: {p} ({self._count_files(p)} files found)"

    def remove_folder(self, path: str) -> str:
        p = str(Path(path).expanduser().resolve())
        if p not in self._folders:
            return f"Not indexed: {p}"
        self._folders.remove(p)
        self._save_stored()
        self._rebuild()
        return f"Removed from index: {p}"

    def clear(self) -> None:
        self._folders = []
        self._files = []
        self._vectorizer = None
        self._matrix = None
        self._save_stored()

    # ── indexing ─────────────────────────────────────────────────────

    def _count_files(self, folder: str) -> int:
        n = 0
        for root, _dirs, files in os.walk(folder):
            for f in files:
                if Path(f).suffix.lower() in _ALL_INDEXABLE_EXTENSIONS:
                    n += 1
        return n

    def _read_file(self, path: Path) -> Optional[str]:
        ext = path.suffix.lower()
        try:
            if path.stat().st_size > _MAX_FILE_BYTES:
                return None
            if ext == ".pdf":
                try:
                    import pdfplumber  # type: ignore
                    with pdfplumber.open(str(path)) as pdf:
                        pages = [pg.extract_text() or "" for pg in pdf.pages[:40]]
                    txt = "\n".join(pages).strip()
                    if txt:
                        return txt
                except Exception:
                    pass
                try:
                    import PyPDF2  # type: ignore
                    reader = PyPDF2.PdfReader(str(path))
                    pages = [pg.extract_text() or "" for pg in reader.pages[:40]]
                    return "\n".join(pages).strip() or None
                except Exception:
                    return None
            if ext == ".docx":
                try:
                    import docx  # type: ignore
                    d = docx.Document(str(path))
                    return "\n".join(p.text for p in d.paragraphs if p.text).strip() or None
                except Exception:
                    return None
            if ext == ".xlsx":
                try:
                    import openpyxl  # type: ignore
                    wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
                    rows: list[str] = []
                    for ws in wb.worksheets[:10]:
                        for r in ws.iter_rows(max_row=300, values_only=True):
                            vals = [str(c) for c in r if c is not None]
                            if vals:
                                rows.append(" | ".join(vals))
                    wb.close()
                    return "\n".join(rows).strip() or None
                except Exception:
                    return None
            if ext == ".pptx":
                try:
                    from pptx import Presentation  # type: ignore
                    prs = Presentation(str(path))
                    texts: list[str] = []
                    for slide in prs.slides[:60]:
                        for sh in slide.shapes:
                            if getattr(sh, "has_text_frame", False):
                                texts.append(sh.text_frame.text)
                    return "\n".join(texts).strip() or None
                except Exception:
                    return None
            data = path.read_bytes()[:2_000_000]
            return data.decode("utf-8", errors="replace")
        except Exception:
            return None

    def _rebuild(self) -> None:
        """Re-read all indexed folders and rebuild the TF-IDF matrix."""
        docs: list[dict] = []
        for folder in self._folders:
            root = Path(folder)
            if not root.exists():
                continue
            for dirpath, _dirs, files in os.walk(root):
                for fname in files:
                    ext = Path(fname).suffix.lower()
                    if ext not in _ALL_INDEXABLE_EXTENSIONS:
                        continue
                    fpath = Path(dirpath) / fname
                    text = self._read_file(fpath)
                    if text is None or not text.strip():
                        continue
                    docs.append({
                        "path": str(fpath),
                        "name": fname,
                        "text": text,
                    })

        self._files = docs

        if not docs:
            self._vectorizer = None
            self._matrix = None
            return

        corpus = [d["text"] for d in docs]
        self._vectorizer = TfidfVectorizer(
            stop_words="english",
            max_features=20000,
            ngram_range=(1, 2),
        )
        self._matrix = self._vectorizer.fit_transform(corpus)

    # ── search ───────────────────────────────────────────────────────

    def search(self, query: str, top_k: int = 5) -> list[dict]:
        """Return the top_k most relevant documents for `query`."""
        if self._vectorizer is None or self._matrix is None or not self._files:
            return []

        qvec = self._vectorizer.transform([query])
        sims = cosine_similarity(qvec, self._matrix).flatten()
        top = sims.argsort()[::-1][:top_k]

        results = []
        for idx in top:
            if sims[idx] <= 0:
                continue
            results.append({
                "path": self._files[idx]["path"],
                "name": self._files[idx]["name"],
                "score": round(float(sims[idx]), 3),
                "snippet": self._files[idx]["text"][:400],
            })
        return results

    def stats(self) -> dict:
        return {
            "folders": len(self._folders),
            "files": len(self._files),
            "indexed": self._matrix is not None,
        }


# Singleton instance
_index: Optional[RagIndex] = None


def get_index() -> RagIndex:
    global _index
    if _index is None:
        _index = RagIndex()
    return _index


# ── Tool-shaped helpers the LLM can call ─────────────────────────────

def rag_add_folder(path: str) -> str:
    return get_index().add_folder(path)


def rag_remove_folder(path: str) -> str:
    return get_index().remove_folder(path)


def rag_clear() -> str:
    get_index().clear()
    return "Local document index cleared."


def rag_stats() -> str:
    s = get_index().stats()
    return (f"RAG index: {s['files']} file(s) across {s['folders']} "
            f"folder(s), {'built' if s['indexed'] else 'empty'}.")


def rag_search(query: str, top_k: int = 5) -> str:
    """Search the local document index and return a formatted summary."""
    results = get_index().search(query, top_k=top_k)
    if not results:
        return "No relevant documents found in your indexed folders."
    lines = [f"Found {len(results)} relevant document(s):"]
    for r in results:
        lines.append(
            f"  • {r['name']} (relevance {r['score']}) — {r['path']}"
        )
        lines.append(f"    {r['snippet'][:200]}…")
    return "\n".join(lines)


# ── Tool declaration (auto-discovered by core/action_loader.py) ────────────

TOOL = {
    "name": "rag_search",
    "description": (
        "Search the user's locally indexed documents and return relevant "
        "snippets. Only works for folders the user has explicitly added to "
        "the index (rag_add_folder / rag_remove_folder). Never indexes the "
        "whole filesystem without permission. Results include file paths and "
        "short excerpts — read the full file with file_controller if needed."
    ),
    "brief": "Search locally indexed documents.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "query": {
                "type": "STRING",
                "description": "What to search for in the indexed documents.",
            },
            "top_k": {
                "type": "INTEGER",
                "description": "How many results to return (default: 5).",
            },
        },
        "required": ["query"],
    },
    "handler": rag_search,
    "tier": "core",
}
