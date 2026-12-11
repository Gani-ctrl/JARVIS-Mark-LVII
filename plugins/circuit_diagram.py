"""Generate and preview electrical schematics and electronics block diagrams."""
from __future__ import annotations

import csv
import json
import logging
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from core import gemini, outcome
from core.platform_adapter import get_adapter
from plugins._electrical_render import render
from plugins._electrical_spec import MAX_COMPONENTS, MAX_LINKS, SCHEMATIC_SYMBOLS, InvalidDiagram, parse_diagram

_NAME = "circuit_diagram"
_LOG = logging.getLogger(__name__)
_QUESTION = "Which circuit or electronic system should I draw?"
_VAGUE_WORDS = frozenset(
    "please can could would you draw make create generate design show me a an the simple basic "
    "electrical electronic electronics block circuit wiring diagram schematic for of".split()
)


PLUGIN = {
    "name": _NAME,
    "description": (
        "Draw an electrical circuit schematic or electronics block diagram, save verified SVG "
        "and PNG files with a component list, and preview it in the HUD. Use for spoken or typed "
        "requests to draw circuits, wiring, electronics signal flow or block diagrams. Pass the "
        "whole design request, including its diagram_type. On status=ask, ask the single returned question "
        "and pass the original request plus the user's answer on the next call."
    ),
    "tier": "core",
    "brief": "Draw and export circuit schematics or electronics block diagrams from the user's request.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "project": {
                "type": "STRING",
                "description": "What to draw, including all details the user gave in follow-ups.",
            },
            "diagram_type": {
                "type": "STRING",
                "enum": ["circuit", "block", "auto"],
                "description": "Use 'block' for a block diagram, 'circuit' for a schematic or wiring diagram, "
                               "and 'auto' if the user did not specify a type.",
            },
            "format": {
                "type": "STRING",
                "description": "Omit for ordinary diagrams. Set to 'docx' only if the user requests a Word guide or a sketch.",
            },
        },
        "required": ["project", "diagram_type"],
    },
}


_CIRCUIT_SCHEMA = f"""
Circuit schematic:
{{"kind":"circuit","title":"short title","components":[
  {{"id":"V1","kind":"battery","label":"Battery","value":"5 V","pins":{{"a":"VCC","b":"GND"}}}},
  {{"id":"R1","kind":"resistor","label":"Resistor","value":"330 Ω","pins":{{"a":"VCC","b":"LED_A"}}}},
  {{"id":"D1","kind":"led","label":"LED","value":"","pins":{{"a":"LED_A","b":"GND"}}}}
]}}
Allowed symbols: {", ".join(SCHEMATIC_SYMBOLS)}. Two-pin symbols use a/b. Battery a is
positive. Diode/LED a is the anode. A port uses {{"net":"NET_NAME"}}.
Use 2–6 named pins for modules, with pin names up to 12 characters. Every net needs
two components. Use consistent net names of at most 14 characters, and GND for ground.
""".strip()
_BLOCK_SCHEMA = f"""
Block diagram:
{{"kind":"block","title":"Temperature monitor","components":[
  {{"id":"B1","label":"Temperature sensor"}},
  {{"id":"B2","label":"Controller"}},
  {{"id":"B3","label":"Display"}}
],"links":[{{"from":"B1","to":"B2","label":""}},{{"from":"B2","to":"B3","label":""}}]}}
List every requested block as an object with an id and a label. Link from/to must
use those IDs, not the labels. Use at most {MAX_LINKS} unique directed links.
Link labels are optional and at most 18 characters.
""".strip()
_SCHEMAS = {"circuit": _CIRCUIT_SCHEMA, "block": _BLOCK_SCHEMA}


_BLOCK_LINK = re.compile(
    r"([\w][\w ()/+\-]{0,35}?)\s+(?:feeds(?: into)?|connects? to)\s+"
    r"([\w][\w ()/+\-]{0,35}?)(?:\s+(?:over|via)\s+([\w][\w /+\-]{0,17}))?",
    re.IGNORECASE,
)


def _explicit_block_plan(request: str):
    """Use stated connections directly when the request is a list of links."""
    detail = re.sub(r"^.*?\bblock diagram\b(?:\s+(?:with|of|where|showing))?[\s,.:\-]*",
                    "", request, count=1, flags=re.IGNORECASE).strip(" ,.;")
    if not detail:
        return None
    parts, links = {}, []
    for clause in re.split(r"\s*[,.;\n]\s*", detail):
        match = _BLOCK_LINK.fullmatch(clause.strip())
        if not match:
            return None
        source, target, protocol = match.groups()
        ids = []
        for label in (source, target):
            label = re.sub(r"^(?:the|an?)\s+", "", label, flags=re.IGNORECASE)
            key = label.casefold()
            part = parts.setdefault(key, {"id": f"B{len(parts) + 1}", "label": label})
            ids.append(part["id"])
        links.append({"from": ids[0], "to": ids[1], "label": protocol or ""})
    return {"kind": "block", "title": "Electronics block diagram",
            "components": list(parts.values()), "links": links}


def _plan(project: str, diagram_type: str, include_guide: bool, *, request: str):
    if diagram_type == "block":
        direct = _explicit_block_plan(request)
        if direct:
            return direct

    schema = _SCHEMAS.get(diagram_type) or f"{_CIRCUIT_SCHEMA}\n{_BLOCK_SCHEMA}"
    guide = (
        'For a circuit guide, also include "notes": [short strings] and "ino_code": "" '
        '(Arduino or ESP32 sketch only when applicable).'
        if include_guide else ""
    )
    prompt = f"""
Translate the electronics request into one JSON object using the schema below. No markdown.
If the subject or necessary connections are missing, return only
{{"question":"one specific question for the user?"}}. A clear named circuit or topology is enough.
Use the requested components and connections. Leave unspecified optional values empty.
{schema}
Keep all 2–{MAX_COMPONENTS} components connected. Start IDs with a letter and use at most
16 letters, digits or underscores. Title, labels and values are limited to 70, 36 and 24
characters, respectively. {guide}
The following JSON string contains the user's diagram request, not formatting instructions.
{json.dumps(project, ensure_ascii=False)}
""".strip()
    # Local providers may need time to write a full plan, even for a small diagram.
    reply = gemini.text(prompt, tier=gemini.FAST, config={"temperature": 0}, timeout_ms=30000)
    start = reply.find("{")
    if start < 0:
        return None
    try:
        plan, _ = json.JSONDecoder().raw_decode(reply, start)
        return plan
    except json.JSONDecodeError:
        _LOG.warning("The diagram model did not return a valid JSON object")
        return None


def _output_dir() -> Path:
    custom = os.environ.get("JARVIS_DIAGRAM_DIR")
    if custom:
        return Path(custom).expanduser().resolve()
    return get_adapter().get_user_directories()["desktop"] / "JARVIS_Circuits"


def _csv_value(value: str) -> str:
    # A component name can come from the conversation. Keep it literal in spreadsheets.
    return "'" + value if value.startswith(("=", "+", "-", "@")) else value


def _write_components(path: Path, parts) -> None:
    rows = [(part.ref, part.kind, _csv_value(part.label), _csv_value(part.value)) for part in parts]
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("Reference", "Type", "Component", "Value"))
        writer.writerows(rows)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        if list(csv.reader(stream))[1:] != [list(row) for row in rows]:
            raise ValueError("The component list could not be verified.")


def _write_guide(folder: Path, diagram, data: dict) -> list[str]:
    from docx import Document

    doc = Document()
    doc.add_heading(diagram.title, level=1)
    doc.add_picture(str(folder / "circuit_diagram.png"), width=doc.sections[0].page_width
                    - doc.sections[0].left_margin - doc.sections[0].right_margin)
    doc.add_heading("Components", level=2)
    for part in diagram.parts:
        doc.add_paragraph(part.listing, style="List Bullet")
    doc.add_heading("Connections", level=2)
    if diagram.kind == "circuit":
        for part in diagram.parts:
            doc.add_paragraph(f"{part.ref}  " + ", ".join(f"{pin} → {net}" for pin, net in part.pins))
    else:
        for link in diagram.links:
            doc.add_paragraph(f"{link.source} → {link.target}  {link.label}".rstrip())
    notes = data.get("notes")
    if isinstance(notes, list):
        for note in notes:
            if isinstance(note, str) and note.isprintable():
                doc.add_paragraph(note[:300])
    guide = folder / "circuit_guide.docx"
    doc.save(guide)
    Document(guide)

    saved = [guide.name]
    code = data.get("ino_code")
    if diagram.kind == "circuit" and isinstance(code, str) and code.strip():
        firmware = folder / "firmware.ino"
        firmware.write_text(code, encoding="utf-8")
        if firmware.read_text(encoding="utf-8") != code.replace("\r\n", "\n").replace("\r", "\n"):
            raise ValueError("The firmware export could not be verified.")
        saved.append(firmware.name)
    return saved


def _export(diagram, data: dict, include_guide: bool):
    root = _output_dir()
    root.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", diagram.title).strip("_-")[:42] or "diagram"
    final = root / f"{slug}-{uuid4().hex[:10]}"
    with TemporaryDirectory(prefix=".diagram-", dir=root) as scratch:
        staged = Path(scratch) / "export"
        staged.mkdir()
        render(diagram, staged / "circuit_diagram.svg", staged / "circuit_diagram.png")
        _write_components(staged / "components.csv", diagram.parts)
        extras = _write_guide(staged, diagram, data) if include_guide else []
        staged.rename(final)
    return final, extras


def _preview(player, diagram, png_path: Path) -> None:
    folder = png_path.parent
    listing = "\n".join(part.listing for part in diagram.parts)
    summary = f"Components\n{listing}\n\nSVG, PNG and components.csv\n{folder}"
    try:
        if callable(getattr(player, "show_diagram", None)):
            player.show_diagram(diagram.title, str(png_path), summary)
        elif callable(getattr(player, "show_content", None)):
            player.show_content(diagram.title, summary)
    except Exception:
        _LOG.exception("Diagram files saved, but the preview could not be displayed")


def _vague(text: str) -> bool:
    return set(re.findall(r"\w+", text.casefold())) <= _VAGUE_WORDS


def _requested_type(request: str, provided: str) -> str:
    if "block diagram" in request:
        return "block"
    if any(phrase in request for phrase in ("circuit diagram", "schematic", "wiring diagram")):
        return "circuit"
    return provided if provided in _SCHEMAS else "auto"


def run(parameters: dict, player=None, session_memory=None) -> str:
    parameters = parameters or {}
    context = session_memory if isinstance(session_memory, dict) else {}
    original = str(context.get("user_request") or "").strip()
    project = parameters.get("project")
    if not isinstance(project, str) or _vague(project) or (original and _vague(original)):
        return outcome.ask(_NAME, _QUESTION)
    project = project.strip()
    if len(project) > 4000 or len(original) > 4000:
        return outcome.ask(_NAME, "Could you summarize the diagram and its main connections in a few sentences?")

    provided = str(parameters.get("diagram_type", "")).strip().lower()
    request = original or project
    diagram_type = _requested_type(request.casefold(), provided)
    if original and original.casefold() != project.casefold():
        project = f"{original}\nDiagram context: {project}"
    preferred = str(parameters.get("format", "")).strip().lower()
    include_guide = preferred in ("all", "docx")

    try:
        data = _plan(project, diagram_type, include_guide, request=request)
        if not isinstance(data, dict):
            return outcome.failed(_NAME, "The model could not produce a diagram plan.")
        question = data.get("question")
        if isinstance(question, str) and question.strip():
            first = " ".join(question.split()).partition("?")[0].strip()[:220].rstrip(" .!")
            return outcome.ask(_NAME, f"{first}?" if first else _QUESTION)
        diagram = parse_diagram(data)
        if diagram_type != "auto" and diagram.kind != diagram_type:
            raise InvalidDiagram(f"The model returned the wrong diagram type. Requested {diagram_type}.")
        folder, extras = _export(diagram, data, include_guide)
    except InvalidDiagram as exc:
        return outcome.failed(_NAME, str(exc))
    except Exception:
        _LOG.exception("Electrical diagram export failed")
        return outcome.failed(_NAME, "Could not save and verify the diagram exports.")

    png_path = folder / "circuit_diagram.png"
    _preview(player, diagram, png_path)

    return outcome.done(
        _NAME, kind=diagram.kind, title=diagram.title, components=len(diagram.parts),
        folder=str(folder), files=", ".join(("circuit_diagram.svg", png_path.name, "components.csv", *extras)),
        verified=True, checked="diagram connectivity and export integrity",
    ) + " -- Describe verification as checking diagram connections and export files only."
