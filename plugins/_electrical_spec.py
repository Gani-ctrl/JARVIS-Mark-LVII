"""Validate the diagram plan before handing it to the renderer."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

TWO_PIN_SYMBOLS = ("battery", "resistor", "capacitor", "inductor", "diode", "led", "switch")
SCHEMATIC_SYMBOLS = (*TWO_PIN_SYMBOLS, "module", "port")
MAX_COMPONENTS = 10
MAX_LINKS = 16
_ID = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,15}")
_CONTROL = re.compile(r"[\x00-\x1f\x7f\ud800-\udfff\ufffe\uffff]")


class InvalidDiagram(ValueError):
    """The proposed plan cannot be rendered as a connected diagram."""


@dataclass(frozen=True)
class Part:
    ref: str
    kind: str
    label: str
    value: str
    pins: tuple[tuple[str, str], ...] = ()

    @property
    def listing(self) -> str:
        name = (self.label or self.kind).replace("_", " ")
        return f"{self.ref}  {name}" + (f" ({self.value})" if self.value else "")


@dataclass(frozen=True)
class Link:
    source: str
    target: str
    label: str


@dataclass(frozen=True)
class Diagram:
    kind: str
    title: str
    parts: tuple[Part, ...]
    links: tuple[Link, ...] = ()


def _text(value, field: str, limit: int, *, required: bool = True) -> str:
    if not isinstance(value, str) or _CONTROL.search(value):
        raise InvalidDiagram(f"{field} must be a single line of text.")
    value = value.strip()
    if len(value) > limit or (required and not value):
        raise InvalidDiagram(f"{field} must fit within {limit} characters.")
    return value


def _net_name(value) -> str:
    name = _text(value, "Net name", 14).upper()
    return "GND" if name == "0" else name


def _part(record: dict, kind: str) -> Part:
    if not isinstance(record, dict):
        raise InvalidDiagram("Each component must be an object.")
    ref = _text(record.get("id"), "Component ID", 16)
    if not _ID.fullmatch(ref):
        raise InvalidDiagram("Component IDs must start with a letter and use letters, numbers or underscores.")
    label = _text(record.get("label", ""), "Component name", 36, required=kind == "block")
    value = _text(record.get("value", ""), "Component value", 24, required=False)
    if kind == "block":
        return Part(ref, "block", label, value)

    symbol = record.get("kind")
    if symbol not in SCHEMATIC_SYMBOLS:
        raise InvalidDiagram(f"{ref} has an unsupported circuit symbol.")
    pins = record.get("pins")
    expected = ("net",) if symbol == "port" else ("a", "b")
    if not isinstance(pins, dict):
        raise InvalidDiagram(f"{ref} needs named pins.")
    if symbol == "module":
        pin_names = tuple(pins)
        valid_pins = 2 <= len(pin_names) <= 6
    else:
        pin_names = expected
        valid_pins = pins.keys() == set(expected)
    if not valid_pins:
        raise InvalidDiagram(f"{ref} has the wrong pins for its symbol.")
    pin_nets = tuple((_text(pin, "Pin name", 12), _net_name(pins[pin]))
                     for pin in pin_names)
    if len({pin.casefold() for pin, _ in pin_nets}) != len(pin_nets):
        raise InvalidDiagram(f"{ref} has duplicate pin names.")
    if symbol in TWO_PIN_SYMBOLS and pin_nets[0][1] == pin_nets[1][1]:
        raise InvalidDiagram(f"Both pins of {ref} were assigned to the same net.")
    return Part(ref, symbol, label, value, pin_nets)


def _links(records, refs: set[str]) -> tuple[Link, ...]:
    if not isinstance(records, list) or not 1 <= len(records) <= MAX_LINKS:
        raise InvalidDiagram(f"Use 1–{MAX_LINKS} links between blocks.")
    links = []
    seen = set()
    for record in records:
        if not isinstance(record, dict):
            raise InvalidDiagram("Each link must be an object.")
        source = _text(record.get("from"), "Link source", 16)
        target = _text(record.get("to"), "Link target", 16)
        label = _text(record.get("label", ""), "Link label", 18, required=False)
        if source not in refs or target not in refs or source == target:
            raise InvalidDiagram("Every link must connect two different, existing blocks.")
        if (source, target) in seen:
            raise InvalidDiagram("Combine labels for links with the same source and target.")
        seen.add((source, target))
        links.append(Link(source, target, label))
    return tuple(links)


def _check_connected(groups) -> None:
    """Merge intersecting nets or links to detect islands."""
    connected = []
    for group in groups:
        group = set(group)
        disjoint = []
        for island in connected:
            if island & group:
                group.update(island)
            else:
                disjoint.append(island)
        connected = [*disjoint, group]
    if len(connected) != 1:
        raise InvalidDiagram("The diagram contains separate, unconnected groups.")


def parse_diagram(data: dict) -> Diagram:
    if not isinstance(data, dict) or data.get("kind") not in ("circuit", "block"):
        raise InvalidDiagram("The plan needs a circuit or block diagram type.")
    kind = data["kind"]
    title = _text(data.get("title"), "Diagram title", 70)
    records = data.get("components")
    if not isinstance(records, list) or not 2 <= len(records) <= MAX_COMPONENTS:
        raise InvalidDiagram(f"Use 2–{MAX_COMPONENTS} components.")
    parts = tuple(_part(record, kind) for record in records)
    refs = {part.ref for part in parts}
    if len({ref.casefold() for ref in refs}) != len(parts):
        raise InvalidDiagram("Component IDs must be unique.")

    if kind == "block":
        links = _links(data.get("links"), refs)
        used = {ref for link in links for ref in (link.source, link.target)}
        if used != refs:
            raise InvalidDiagram("Every block needs at least one link.")
        _check_connected((link.source, link.target) for link in links)
        return Diagram(kind, title, parts, links)

    nets = Counter(net for part in parts for net in {net for _, net in part.pins})
    dangling = [net for net, count in nets.items() if count < 2]
    if dangling:
        raise InvalidDiagram(f"Unconnected circuit net: {', '.join(dangling)}.")
    _check_connected([net for _, net in part.pins] for part in parts)
    return Diagram(kind, title, parts)
