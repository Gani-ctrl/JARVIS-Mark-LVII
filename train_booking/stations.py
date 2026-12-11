"""Station code / spelling-variant / multi-station-city resolution."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .errors import StationResolutionError

_DATA_PATH = Path(__file__).with_name("stations_data.json")


@dataclass(frozen=True)
class Station:
    code: str
    name: str
    city: str
    aliases: tuple[str, ...] = ()

    @property
    def labels(self) -> tuple[str, ...]:
        return (self.code.lower(), self.name.lower(), self.city.lower(),
                *[a.lower() for a in self.aliases])


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


@lru_cache(maxsize=1)
def load_stations() -> tuple[Station, ...]:
    raw = json.loads(_DATA_PATH.read_text(encoding="utf-8"))["stations"]
    return tuple(
        Station(code=s["code"].upper(), name=s["name"], city=s["city"],
                aliases=tuple(s.get("aliases", [])))
        for s in raw
    )


def _matches(station: Station, query_norm: str) -> bool:
    q = _norm(query_norm)
    if not q:
        return False
    for label in station.labels:
        n = _norm(label)
        if q == n or q in n.split() or n in q.split():
            return True
        # token overlap for misspellings handled by caller; here exact-ish only
    return False


def find_candidates(query: str) -> list[Station]:
    """All stations whose labels fuzzy-match the query."""
    q_tokens = set(_norm(query).split())
    if not q_tokens:
        return []
    out = []
    for st in load_stations():
        for label in st.labels:
            n_tokens = set(_norm(label).split())
            if q_tokens == n_tokens or q_tokens <= n_tokens or (
                    n_tokens and len(q_tokens & n_tokens) / len(q_tokens) >= 0.6):
                out.append(st)
                break
    # exact code match always wins outright
    q_upper = query.strip().upper()
    for st in load_stations():
        if st.code == q_upper:
            return [st]
    # de-dupe preserving order
    seen, uniq = set(), []
    for st in out:
        if st.code not in seen:
            seen.add(st.code)
            uniq.append(st)
    return uniq


def stations_in_city(city_query: str) -> list[Station]:
    q = _norm(city_query)
    return [st for st in load_stations() if _norm(st.city) == q]


def resolve_station(query: str, ask=None) -> Station:
    """Resolve free text to exactly one Station.

    Raises StationResolutionError with a single clarifying question when the
    city has several stations; `ask` (callable -> str) answers it.
    """
    query = (query or "").strip()
    if not query:
        raise StationResolutionError("Which station did you mean?")

    candidates = find_candidates(query)
    if len(candidates) == 1:
        return candidates[0]

    if not candidates:
        # maybe it's a city we know but station label missed
        city_hits = stations_in_city(query)
        if len(city_hits) == 1:
            return city_hits[0]
        if len(city_hits) > 1:
            candidates = city_hits
        else:
            raise StationResolutionError(
                f"I don't recognise '{query}' as an Indian railway station. "
                "Please give a station code like NDLS or a city name.")

    # Ambiguous: several stations (often one city, several stations).
    codes = ", ".join(f"{s.code} ({s.name})" for s in candidates[:8])
    question = (f"'{query}' matches several stations: {codes}. "
                "Which one should I use?")
    if ask is None:
        raise StationResolutionError(question)
    answer = ask(question)
    narrowed = find_candidates(answer) if answer else []
    if len(narrowed) == 1:
        return narrowed[0]
    code_match = [s for s in candidates if s.code == (answer or "").strip().upper()]
    if len(code_match) == 1:
        return code_match[0]
    raise StationResolutionError(
        f"I couldn't pick a station from '{answer}'. Please use a station code.")
