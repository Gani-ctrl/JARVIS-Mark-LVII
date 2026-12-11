from __future__ import annotations

import csv
import json
import os
import shutil
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch
from xml.etree import ElementTree as XML

from PIL import Image

from core import gemini
from core.plugin_loader import discover_plugins
from plugins import circuit_diagram
from plugins._electrical_render import SVG_NS, render
from plugins._electrical_spec import InvalidDiagram, parse_diagram

LED_CIRCUIT = {
    "kind": "circuit",
    "title": "5 V LED & resistor",
    "components": [
        {"id": "V1", "kind": "battery", "label": "Battery", "value": "5 V",
         "pins": {"a": "VCC", "b": "GND"}},
        {"id": "R1", "kind": "resistor", "label": "Resistor", "value": "330 Ω",
         "pins": {"a": "VCC", "b": "LED_A"}},
        {"id": "D1", "kind": "led", "label": "LED", "pins": {"b": "GND", "a": "LED_A"}},
    ],
}
BLOCKS = {
    "kind": "block",
    "title": "Temperature monitor",
    "components": [
        {"id": "B1", "label": "Temperature sensor"},
        {"id": "B2", "label": "ESP32"},
        {"id": "B3", "label": "OLED"},
    ],
    "links": [
        {"from": "B1", "to": "B2", "label": "I2C"},
        {"from": "B2", "to": "B3", "label": "SPI"},
    ],
}
PROJECT = "Draw a series circuit with a 5 V battery, 330 ohm resistor and LED."


class ElectricalDiagramTests(unittest.TestCase):
    def setUp(self):
        workspace = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(workspace) / "exports"
        self.enterContext(patch.dict(os.environ, {"JARVIS_DIAGRAM_DIR": str(self.root)}))

    def test_registered_tool_saves_verified_files_and_previews_them(self):
        plugin_dir = self.root.parent / "plugins"
        plugin_dir.mkdir()
        for source in Path(circuit_diagram.__file__).parent.glob("*electrical*.py"):
            shutil.copyfile(source, plugin_dir / source.name)
        shutil.copyfile(circuit_diagram.__file__, plugin_dir / "circuit_diagram.py")
        player = Mock()
        with patch.dict(sys.modules), patch.object(gemini, "text", return_value=json.dumps(LED_CIRCUIT)) as plan:
            registry = discover_plugins(plugin_dir, set(), logger=lambda message: None)
            self.assertIn("circuit_diagram", [entry["name"] for entry in registry.get_tool_declarations()])
            result = registry.run("circuit_diagram", {"project": PROJECT}, player)

        self.assertIn(PROJECT, plan.call_args.args[0])
        self.assertTrue(result.startswith("status=done "), result)
        self.assertIn("verified=true", result)
        self.assertIn('checked="diagram connectivity and export integrity"', result)
        folder, = self.root.iterdir()
        self.assertEqual({f.name for f in folder.iterdir()},
                         {"circuit_diagram.svg", "circuit_diagram.png", "components.csv"})
        svg = XML.parse(folder / "circuit_diagram.svg").getroot()
        self.assertTrue(svg.findall(f"{{{SVG_NS}}}polyline"))
        self.assertIn(LED_CIRCUIT["title"], [node.text for node in svg.findall(f"{{{SVG_NS}}}text")])
        with Image.open(folder / "circuit_diagram.png") as image:
            self.assertEqual(image.format, "PNG")
            self.assertEqual(image.size, (int(svg.attrib["width"]), int(svg.attrib["height"])))
            self.assertTrue(any(low < high for low, high in image.getextrema()))
        with (folder / "components.csv").open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual([row["Reference"] for row in rows], ["V1", "R1", "D1"])
        self.assertEqual(rows[1]["Value"], "330 Ω")
        title, preview, summary = player.show_diagram.call_args.args
        self.assertEqual((title, Path(preview)), (LED_CIRCUIT["title"], folder / "circuit_diagram.png"))
        self.assertIn("R1  Resistor (330 Ω)", summary)

    def test_underspecified_request_asks_and_followup_can_finish(self):
        with patch.object(gemini, "text", return_value=json.dumps(LED_CIRCUIT)) as plan:
            answer = circuit_diagram.run({"project": "Please draw a simple circuit diagram!"})
            self.assertTrue(answer.startswith("status=ask "), answer)
            self.assertFalse(self.root.exists())
            plan.assert_not_called()
            result = circuit_diagram.run({"project": "Draw a simple circuit diagram. " + PROJECT})
        self.assertTrue(result.startswith("status=done "), result)

    def test_planner_can_ask_one_specific_question(self):
        with patch.object(gemini, "text", return_value=json.dumps({
            "question": "Which controller should I show? Which supply?"
        })):
            answer = circuit_diagram.run({"project": "Draw my sensor controller board."})
        self.assertIn("Which controller should I show?", answer)
        self.assertNotIn("Which supply", answer)
        self.assertFalse(self.root.exists())

    def test_plan_uses_one_json_object_when_the_model_adds_trailing_prose(self):
        reply = "Here is the plan:\n" + json.dumps(LED_CIRCUIT) + "\nExample: {}"
        with patch.object(gemini, "text", return_value=reply):
            answer = circuit_diagram.run({"project": PROJECT})
        self.assertTrue(answer.startswith("status=done "), answer)

    def test_missing_plan_and_bad_pin_connections_do_not_write_files(self):
        broken = deepcopy(LED_CIRCUIT)
        broken["components"][2]["pins"]["b"] = "MISSING"
        for plan in (None, broken):
            with self.subTest(plan=plan), patch.object(gemini, "text", return_value=json.dumps(plan)):
                answer = circuit_diagram.run({"project": PROJECT})
                self.assertTrue(answer.startswith("status=failed "), answer)
                self.assertFalse(self.root.exists())

    def test_partial_export_is_rolled_back(self):
        def fail_after_svg(diagram, svg, png):
            svg.write_text("<svg>", encoding="utf-8")
            raise OSError("Simulated write failure")

        with patch.object(gemini, "text", return_value=json.dumps(LED_CIRCUIT)), \
                patch.object(circuit_diagram, "render", side_effect=fail_after_svg), \
                self.assertLogs(circuit_diagram.__name__, "ERROR"):
            answer = circuit_diagram.run({"project": PROJECT})
        self.assertTrue(answer.startswith("status=failed "), answer)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_block_diagram_exports_forward_and_feedback_routes_inside_canvas(self):
        for last_link in ({"from": "B1", "to": "B3", "label": "Direct"},
                          {"from": "B3", "to": "B1", "label": "Feedback"}):
            with self.subTest(link=last_link):
                plan = deepcopy(BLOCKS)
                plan["links"].append(last_link)
                self.root.mkdir(exist_ok=True)
                svg_path, png_path = self.root / "diagram.svg", self.root / "diagram.png"
                render(parse_diagram(plan), svg_path, png_path)
                svg = XML.parse(svg_path).getroot()
                labels = {element.text for element in svg.findall(f"{{{SVG_NS}}}text")}
                self.assertTrue({"I2C", "SPI", last_link["label"]} <= labels)
                height = int(svg.attrib["height"])
                for element in svg.findall(f"{{{SVG_NS}}}polyline"):
                    for point in element.attrib["points"].split():
                        x, y = map(int, point.split(","))
                        self.assertTrue(0 <= x < int(svg.attrib["width"]) and 0 <= y < height)

    def test_branch_circuit_preserves_shared_net_labels(self):
        plan = deepcopy(LED_CIRCUIT)
        plan["components"].append({"id": "C1", "kind": "capacitor", "value": "100 nF",
                                   "pins": {"a": "VCC", "b": "GND"}})
        self.root.mkdir()
        svg_path = self.root / "branch.svg"
        render(parse_diagram(plan), svg_path, self.root / "branch.png")
        labels = [element.text for element in XML.parse(svg_path).getroot().findall(f"{{{SVG_NS}}}text")]
        self.assertEqual(labels.count("VCC"), 3)
        self.assertEqual(labels.count("GND"), 3)
        self.assertIn("C1  capacitor (100 nF)", labels)

    def test_net_labels_stay_distinct_and_zero_means_ground(self):
        first, second = "WWWWWWWWWWWWWA", "WWWWWWWWWWWWWB"
        plan = deepcopy(LED_CIRCUIT)
        plan["components"][0]["pins"] = {"a": first, "b": "0"}
        plan["components"][1]["pins"] = {"a": first, "b": second}
        plan["components"][2]["pins"] = {"a": second, "b": "GND"}
        plan["components"].append({"id": "P1", "kind": "port", "pins": {"net": first}})
        diagram = parse_diagram(plan)
        self.assertEqual(diagram.parts[0].pins[1], ("b", "GND"))
        self.root.mkdir()
        svg = self.root / "nets.svg"
        render(diagram, svg, self.root / "nets.png")
        labels = [element.text for element in XML.parse(svg).getroot().findall(f"{{{SVG_NS}}}text")]
        self.assertEqual(labels.count(first), 3)
        self.assertEqual(labels.count(second), 2)
        self.assertEqual(labels.count("GND"), 2)

    def test_generic_user_request_asks_even_if_the_model_invented_components(self):
        tool_request = {"project": "A battery, resistor and light bulb", "diagram_type": "circuit"}
        with patch.object(gemini, "text", return_value=json.dumps(LED_CIRCUIT)) as planner:
            result = circuit_diagram.run(tool_request, session_memory={"user_request": "Can you draw a circuit diagram?"})
        self.assertTrue(result.startswith("status=ask "), result)
        self.assertFalse(self.root.exists())
        planner.assert_not_called()

    def test_explicit_type_survives_a_tool_argument_that_omits_the_word_diagram(self):
        request = {"project": "Temperature sensor, controller and display", "diagram_type": "block"}
        with patch.object(gemini, "text", return_value=json.dumps(LED_CIRCUIT)):
            mismatched = circuit_diagram.run(request)
        self.assertIn("wrong diagram type", mismatched)
        self.assertFalse(self.root.exists())

        with patch.object(gemini, "text", return_value=json.dumps(BLOCKS)) as planner:
            result = circuit_diagram.run(request)
        self.assertTrue(result.startswith("status=done action=circuit_diagram kind=block"), result)
        prompt, = planner.call_args.args
        self.assertIn('"kind":"block"', prompt)
        self.assertNotIn('"kind":"circuit"', prompt)

    def test_stated_block_connections_are_drawn_without_inventing_a_feedback_link(self):
        project = "Draw a block diagram. The sensor feeds the controller over I2C. The controller feeds the display."
        plan = circuit_diagram._explicit_block_plan(project)
        self.assertEqual(plan["links"], [
            {"from": "B1", "to": "B2", "label": "I2C"},
            {"from": "B2", "to": "B3", "label": ""},
        ])
        with patch.object(gemini, "text") as planner:
            result = circuit_diagram.run({"project": "A temperature monitor", "diagram_type": "block"},
                                         session_memory={"user_request": project})
        self.assertTrue(result.startswith("status=done action=circuit_diagram kind=block"), result)
        planner.assert_not_called()
        folder, = self.root.iterdir()
        svg = XML.parse(folder / "circuit_diagram.svg").getroot()
        self.assertEqual(len(svg.findall(f"{{{SVG_NS}}}polyline")), 4)

    def test_esp32_block_request_exports_only_the_required_artifacts(self):
        with patch.object(gemini, "text", return_value=json.dumps(BLOCKS)):
            answer = circuit_diagram.run({"project": "Draw a temperature display controlled by an ESP32"})
        self.assertTrue(answer.startswith("status=done "), answer)
        folder, = self.root.iterdir()
        self.assertEqual({file.name for file in folder.iterdir()},
                         {"circuit_diagram.svg", "circuit_diagram.png", "components.csv"})

    def test_explicit_document_format_keeps_legacy_guide(self):
        with patch.object(gemini, "text", return_value=json.dumps(LED_CIRCUIT)):
            answer = circuit_diagram.run({"project": PROJECT, "format": "docx"})
        self.assertTrue(answer.startswith("status=done "), answer)
        folder, = self.root.iterdir()
        self.assertTrue((folder / "circuit_guide.docx").is_file())

    def test_unknown_block_references_are_rejected(self):
        plan = deepcopy(BLOCKS)
        plan["links"][0]["from"] = "B9"
        with self.assertRaisesRegex(InvalidDiagram, "existing blocks"):
            parse_diagram(plan)


class ElectricalIntentTests(unittest.TestCase):
    def test_pipeline_offers_diagram_tool_for_request_and_clarification(self):
        from types import SimpleNamespace

        from providers.engine_pipeline import PipelineEngine

        config = SimpleNamespace(tools=[{"function_declarations": [circuit_diagram.PLUGIN]}])
        model = SimpleNamespace(caps={"tools": True, "tool_format": "openai"})
        engine = PipelineEngine(model, config=config)
        engine._history.append({"role": "user", "content": "Draw a circuit diagram."})
        self.assertEqual(engine._tools_for_turn()[0]["function"]["name"], "circuit_diagram")

        engine._history.extend([
            {"role": "tool", "name": "circuit_diagram",
             "content": "status=ask action=circuit_diagram question=Which circuit?"},
            {"role": "assistant", "content": "Which circuit should I draw?"},
            {"role": "user", "content": "The one with the blinking light."},
        ])
        self.assertEqual(engine._tools_for_turn()[0]["function"]["name"], "circuit_diagram")
        engine._history.append({"role": "user", "content": "Set a timer for 10 minutes."})
        self.assertEqual(engine._tools_for_turn(), [])
