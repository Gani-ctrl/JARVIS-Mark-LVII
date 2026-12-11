"""Draw SVG and PNG from the same circuit or block geometry."""
from __future__ import annotations

from collections import Counter, defaultdict
from functools import lru_cache
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from xml.etree import ElementTree as XML

from PIL import Image, ImageDraw, ImageFont

from plugins._electrical_spec import Diagram, Part

INK, MUTED, BLUE, EDGE, PAPER = "#14283b", "#4d6479", "#146582", "#b8ccd9", "#ffffff"
SVG_NS = "http://www.w3.org/2000/svg"


@lru_cache(maxsize=8)
def _font(size: int):
    try:
        return ImageFont.truetype("DejaVuSans.ttf", size)
    except OSError:
        try:
            return ImageFont.load_default(size=size)
        except TypeError:  # Pillow 10.0
            return ImageFont.load_default()


class Drawing:
    def __init__(self, width: int, height: int):
        self.width, self.height = width, height
        self.svg = XML.Element("svg", xmlns=SVG_NS, width=str(width), height=str(height),
                               viewBox=f"0 0 {width} {height}", role="img")
        self.image = Image.new("RGB", (width, height), PAPER)
        self.raster = ImageDraw.Draw(self.image)
        self.box(0, 0, width, height, fill=PAPER, stroke=PAPER, radius=0)

    def line(self, points, color=INK, width=3):
        coords = " ".join(f"{x},{y}" for x, y in points)
        XML.SubElement(self.svg, "polyline", points=coords, fill="none", stroke=color,
                       **{"stroke-width": str(width), "stroke-linejoin": "round",
                          "stroke-linecap": "round"})
        self.raster.line(points, fill=color, width=width, joint="curve")

    def box(self, x, y, width, height, *, fill, stroke=EDGE, radius=8):
        XML.SubElement(self.svg, "rect", x=str(x), y=str(y), width=str(width),
                       height=str(height), rx=str(radius), fill=fill, stroke=stroke)
        self.raster.rounded_rectangle((x, y, x + width, y + height), radius=radius,
                                      fill=fill, outline=stroke, width=1)

    def dot(self, x, y, radius=3, color=BLUE):
        XML.SubElement(self.svg, "circle", cx=str(x), cy=str(y), r=str(radius), fill=color)
        self.raster.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color)

    def text(self, x, y, text, *, size=15, color=INK, anchor="start", max_width=None, min_size=11):
        font = _font(size)
        if max_width is not None:
            while text and self.raster.textlength(text, font=font) > max_width and size > min_size:
                size -= 1
                font = _font(size)
            if self.raster.textlength(text, font=font) > max_width:
                while text and self.raster.textlength(text + "…", font=font) > max_width:
                    text = text[:-1]
                text += "…"
        elem = XML.SubElement(self.svg, "text", x=str(x), y=str(y), fill=color,
                              **{"font-family": "DejaVu Sans, Arial, sans-serif",
                                 "font-size": str(size), "text-anchor": anchor})
        elem.text = text
        self.raster.text((x, y), text, font=font, fill=color,
                         anchor={"start": "ls", "middle": "ms", "end": "rs"}[anchor])

    def save(self, svg_path: Path, png_path: Path):
        XML.ElementTree(self.svg).write(svg_path, encoding="utf-8", xml_declaration=True)
        self.image.save(png_path, format="PNG")
        root = XML.parse(svg_path).getroot()
        with Image.open(png_path) as image:
            image.verify()
            if image.format != "PNG" or image.size != (self.width, self.height):
                raise ValueError("PNG dimensions do not match the diagram.")
        if root.tag != f"{{{SVG_NS}}}svg" or root.get("viewBox") != f"0 0 {self.width} {self.height}":
            raise ValueError("SVG dimensions do not match the diagram.")


def _heading(drawing: Drawing, title: str, caption: str):
    drawing.text(33, 35, caption, size=13, color=BLUE)
    drawing.text(33, 70, title, size=26, max_width=drawing.width - 66)


def _ground(drawing: Drawing, x: int, y: int):
    drawing.line([(x, y), (x, y + 10)])
    for offset, half in enumerate((10, 6, 2)):
        ground_y = y + 10 + offset * 4
        drawing.line([(x - half, ground_y), (x + half, ground_y)], width=2)


# Polylines are relative to the center of the symbol. All two-pin symbols use
# the same terminal positions, so the layout never needs symbol-specific wiring.
_DIODE = (
    ((-42, 0), (-13, 0)),
    ((-13, -11), (12, 0), (-13, 11), (-13, -11)),
    ((12, -12), (12, 12)),
    ((12, 0), (42, 0)),
)
_SYMBOL_STROKES = {
    "resistor": (
        ((-42, 0), (-22, 0), (-18, -8), (-12, 8), (-6, -8), (0, 8),
         (6, -8), (12, 8), (18, -8), (22, 0), (42, 0)),
    ),
    "capacitor": (
        ((-42, 0), (-6, 0)), ((6, 0), (42, 0)), ((-6, -15), (-6, 15)), ((6, -15), (6, 15)),
    ),
    "battery": (
        ((-42, 0), (-6, 0)), ((6, 0), (42, 0)), ((-6, -16), (-6, 16)), ((6, -9), (6, 9)),
    ),
    "inductor": (
        ((-42, 0), (-24, 0), (-22, -6), (-18, -9), (-14, -6), (-12, 0),
         (-10, -6), (-6, -9), (-2, -6), (0, 0), (2, -6), (6, -9), (10, -6), (12, 0),
         (14, -6), (18, -9), (22, -6), (24, 0), (42, 0)),
    ),
    "diode": _DIODE,
    "led": (
        *_DIODE,
        ((-12, -16), (2, -30), (-4, -30)), ((2, -30), (2, -24)),
        ((0, -16), (14, -30), (8, -30)), ((14, -30), (14, -24)),
    ),
    "switch": (((-42, 0), (-15, 0), (12, -13)), ((15, 0), (42, 0))),
}


def _symbol(drawing: Drawing, part: Part, x: int, y: int, reverse=False):
    direction = -1 if reverse else 1
    for line in _SYMBOL_STROKES[part.kind]:
        drawing.line([(x + direction * dx, y + dy) for dx, dy in line])
    if part.kind == "switch":
        drawing.dot(x - 15, y, color=INK)
        drawing.dot(x + 15, y, color=INK)


def _single_loop(parts: tuple[Part, ...]):
    """Use conventional wires when a battery and the other parts form one loop."""
    batteries = [part for part in parts if part.kind == "battery"]
    if len(batteries) != 1 or any(len(part.pins) != 2 for part in parts):
        return None
    if any(count != 2 for count in Counter(net for p in parts for _, net in p.pins).values()):
        return None
    battery = batteries[0]
    net, end = (net for _, net in battery.pins)
    remaining = [part for part in parts if part is not battery]
    ordered = []
    while remaining:
        part = next((p for p in remaining if net in (p.pins[0][1], p.pins[1][1])), None)
        if part is None or part.kind == "module":
            return None
        reverse = part.pins[1][1] == net
        ordered.append((part, reverse))
        net = part.pins[0 if reverse else 1][1]
        remaining.remove(part)
    return (battery, ordered) if net == end else None


def _draw_loop(diagram: Diagram, battery: Part, ordered) -> Drawing:
    width = max(560, 156 * len(ordered) + 100)
    drawing = Drawing(width, 344)
    _heading(drawing, diagram.title, "CIRCUIT DIAGRAM")
    left, right, top, bottom = 55, width - 55, 165, 256
    center = width // 2
    terminals = {battery.pins[0][1]: (left, bottom), battery.pins[1][1]: (right, bottom)}
    last = left
    for index, (part, reverse) in enumerate(ordered, start=1):
        x = left + (right - left) * index // (len(ordered) + 1)
        drawing.line([(last, top), (x - 42, top)])
        left_net = part.pins[int(reverse)][1]
        terminals.setdefault(left_net, ((last + x - 42) // 2, top))
        _symbol(drawing, part, x, top, reverse)
        drawing.text(x, top + 27, part.ref, anchor="middle")
        drawing.text(x, top + 47, part.value or part.kind, size=13, color=MUTED, anchor="middle",
                     max_width=114)
        last = x + 42
    drawing.line([(last, top), (right, top), (right, bottom), (center + 42, bottom)])
    drawing.line([(center - 42, bottom), (left, bottom), (left, top)])
    _symbol(drawing, battery, center, bottom)
    drawing.text(center, bottom + 36, f"{battery.ref}  {battery.value or battery.kind}",
                 anchor="middle", max_width=240)
    if "GND" in terminals:
        ground_x, ground_y = terminals["GND"]
        drawing.dot(ground_x, ground_y)
        _ground(drawing, ground_x, ground_y)
    return drawing


def _net_terminal(drawing: Drawing, x: int, y: int, name: str, anchor: str):
    drawing.dot(x, y)
    # A net label identifies a connection. Fit the whole name even if it needs smaller text.
    dx = 7 if anchor == "start" else -7
    drawing.text(x + dx, y + 5, name, size=12, color=BLUE, anchor=anchor, max_width=128, min_size=1)


def _draw_net_labels(diagram: Diagram) -> Drawing:
    rows = (len(diagram.parts) + 1) // 2
    drawing = Drawing(976, 115 + rows * 146)
    _heading(drawing, diagram.title, "CIRCUIT DIAGRAM  /  MATCHING NET LABELS ARE CONNECTED")
    for index, part in enumerate(diagram.parts):
        x, y = 32 + index % 2 * 463, 95 + index // 2 * 146
        drawing.box(x, y, 449, 134, fill="#f4f8fa")
        drawing.text(x + 15, y + 24, part.listing, max_width=419)
        center = x + 224
        if part.kind == "module":
            _draw_module(drawing, center, y, part)
        elif part.kind == "port":
            terminal_y = y + 71
            _net_terminal(drawing, center - 16, terminal_y, part.pins[0][1], "end")
            drawing.line([(center - 16, terminal_y), (center + 14, terminal_y)])
            if part.pins[0][1] == "GND":
                _ground(drawing, center + 14, terminal_y)
            else:
                drawing.dot(center + 14, terminal_y, color=INK)
        else:
            _symbol(drawing, part, center, y + 81)
            for index, (_, net) in enumerate(part.pins):
                side = (-1, 1)[index]
                anchor = ("end", "start")[index]
                terminal = center + side * 62
                drawing.line([(center + side * 42, y + 81), (terminal, y + 81)])
                _net_terminal(drawing, terminal, y + 81, net, anchor)
                if net == "GND":
                    _ground(drawing, terminal, y + 81)
    return drawing


def _draw_module(drawing: Drawing, center: int, y: int, part: Part):
    drawing.box(center - 68, y + 39, 136, 82, fill=PAPER, stroke=INK)
    for index, (pin, net) in enumerate(part.pins):
        left = index < 3
        side = -1 if left else 1
        pin_y = y + 58 + (index % 3) * 23
        drawing.text(center + side * 62, pin_y + 4, pin, size=12,
                     anchor="start" if left else "end", max_width=60, min_size=1)
        terminal = center + side * 84
        drawing.line([(center + side * 68, pin_y), (terminal, pin_y)], width=2)
        _net_terminal(drawing, terminal, pin_y, net, "end" if left else "start")


def _block_levels(diagram: Diagram) -> dict[str, int]:
    predecessors = {part.ref: set() for part in diagram.parts}
    for link in diagram.links:
        predecessors[link.target].add(link.source)
    try:
        ordered = TopologicalSorter(predecessors).static_order()
        levels = {}
        for ref in ordered:
            levels[ref] = max((levels[parent] + 1 for parent in predecessors[ref]), default=0)
    except CycleError:
        # Preserve input order and route feedback arrows underneath the blocks.
        levels = {part.ref: index for index, part in enumerate(diagram.parts)}
    return levels


def _draw_blocks(diagram: Diagram) -> Drawing:
    levels = _block_levels(diagram)
    columns = defaultdict(list)
    for part in diagram.parts:
        columns[levels[part.ref]].append(part)
    column_width, box_width, box_height = 276, 160, 58
    rows = max(map(len, columns.values()))
    width = max(560, 2 * 38 + (len(columns) - 1) * column_width + box_width)
    bottom = 116 + (rows - 1) * 100 + box_height
    detour_count = sum(levels[link.source] + 1 != levels[link.target] for link in diagram.links)
    drawing = Drawing(width, bottom + 44 + 28 * detour_count)
    _heading(drawing, diagram.title, "BLOCK DIAGRAM")

    positions = {}
    for level, parts in columns.items():
        for index, part in enumerate(parts):
            x = 38 + level * column_width
            y = 116 + (rows - len(parts)) * 50 + index * 100
            positions[part.ref] = x, y

    feedback_y = bottom + 25
    incoming = Counter(link.target for link in diagram.links)
    outgoing = Counter(link.source for link in diagram.links)
    incoming_drawn, outgoing_drawn = Counter(), Counter()
    for link in diagram.links:
        source_x, source_top = positions[link.source]
        target_x, target_top = positions[link.target]
        source_y = source_top + box_height * (outgoing_drawn[link.source] + 1) // (outgoing[link.source] + 1)
        target_y = target_top + box_height * (incoming_drawn[link.target] + 1) // (incoming[link.target] + 1)
        start_x = source_x + box_width
        outgoing_drawn[link.source] += 1
        incoming_drawn[link.target] += 1
        if levels[link.source] + 1 == levels[link.target]:
            bend = (start_x + target_x) // 2
            points = [(start_x, source_y), (bend, source_y), (bend, target_y), (target_x, target_y)]
            label_x, label_y = bend, min(source_y, target_y) - 8
        else:
            # Route long jumps around intermediate blocks as well as feedback.
            points = [(start_x, source_y), (start_x + 12, source_y), (start_x + 12, feedback_y),
                      (target_x - 12, feedback_y), (target_x - 12, target_y), (target_x, target_y)]
            label_x, label_y = (start_x + target_x) // 2, feedback_y - 6
            feedback_y += 28
        drawing.line(points, color=BLUE, width=2)
        drawing.line([(target_x - 9, target_y - 4), (target_x, target_y),
                      (target_x - 9, target_y + 4)], color=BLUE, width=2)
        if link.label:
            drawing.text(label_x, label_y, link.label, size=12, color=BLUE, anchor="middle",
                         max_width=110)
    for part in diagram.parts:
        x, y = positions[part.ref]
        drawing.box(x, y, box_width, box_height, fill="#f0f7fa", stroke=BLUE)
        drawing.text(x + box_width // 2, y + (26 if part.value else 35), part.label, anchor="middle",
                     max_width=box_width - 16)
        if part.value:
            drawing.text(x + box_width // 2, y + 44, part.value, size=12, color=MUTED,
                         anchor="middle", max_width=box_width - 16)
    return drawing


def render(diagram: Diagram, svg_path: Path, png_path: Path) -> None:
    if diagram.kind == "block":
        drawing = _draw_blocks(diagram)
    else:
        loop = _single_loop(diagram.parts)
        drawing = _draw_loop(diagram, *loop) if loop else _draw_net_labels(diagram)
    drawing.save(svg_path, png_path)
