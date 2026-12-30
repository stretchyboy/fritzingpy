"""Tests using a tiny made-up parts library, so Fritzing is not needed."""
import contextlib
import io
import sys
import tempfile
import unittest
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fritzingpy import PartLibrary, RoutingError, Sketch  # noqa: E402
from fritzingpy.__main__ import main, python_code  # noqa: E402
from fritzingpy.router import _segment_distance, route  # noqa: E402
from examples import microswirl_top_panel  # noqa: E402
from examples.pots_and_buttons import POTENTIOMETER, PUSHBUTTON, build  # noqa: E402

FZP = """<module moduleId="FakePot_1">
<title>Fake Potentiometer</title>
<properties><property name="family">fake pot</property></properties>
<views><pcbView><layers image="pcb/fake.svg"/></pcbView></views>
<connectors>
<connector id="connector0" name="ccw"><views><pcbView><p svgId="pad0"/></pcbView></views></connector>
<connector id="connector1" name="wiper"><views><pcbView><p svgId="pad1"/></pcbView></views></connector>
</connectors></module>"""

SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="0.4in" height="0.2in" viewBox="0 0 400 200">
<g id="copper1"><g id="copper0">
<circle id="pad0" cx="100" cy="100" r="30" stroke-width="20"/>
<circle id="pad1" cx="200" cy="100" r="30" stroke-width="20"/>
<circle id="mount" cx="300" cy="100" r="30" stroke-width="20"/>
</g></g></svg>"""

# J1 and J2 are 4 pin headers along the bottom; J1.1 is already wired to J2.1
FZ = """<module><boards><board width="50mm" height="50mm"/></boards><instances>
<instance moduleIdRef="Board" modelIndex="1"><title>PCB1</title><views>
<pcbView layer="board"><geometry x="0" y="0"/></pcbView></views></instance>
<instance moduleIdRef="generic_female_pin_header_4_100mil" modelIndex="2"><title>J1</title><views>
<pcbView layer="copper0"><geometry x="20" y="150"/><connectors><connector connectorId="connector0">
<connects><connect connectorId="connector0" modelIndex="4" layer="copper0trace"/></connects>
</connector></connectors></pcbView></views></instance>
<instance moduleIdRef="generic_female_pin_header_4_100mil" modelIndex="3"><title>J2</title><views>
<pcbView layer="copper0"><geometry x="100" y="150"/></pcbView></views></instance>
<instance moduleIdRef="WireModuleID" modelIndex="4"><title>Wire1</title><views>
<pcbView layer="copper0trace"><geometry x="26.3" y="156.3" x2="80" y2="0"/></pcbView></views></instance>
</instances></module>"""


class FritzingTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.parts = self.dir / "parts"
        (self.parts / "core").mkdir(parents=True)
        (self.parts / "svg" / "core" / "pcb").mkdir(parents=True)
        (self.parts / "core" / "fake.fzp").write_text(FZP)
        (self.parts / "svg" / "core" / "pcb" / "fake.svg").write_text(SVG)
        self.template = self.dir / "template.fzz"
        with zipfile.ZipFile(self.template, "w") as archive:
            archive.writestr("template.fz", FZ)
        self.sketch = Sketch(self.template, self.parts)

    def traces(self, sketch):
        return [i for i in sketch.root.find("instances")
                if i.get("moduleIdRef") == "WireModuleID"]

    def test_route_leaves_extra_space_when_there_is_room(self):
        obstacle = (22.5, 1.5, 22.5, 1.5, 1)
        gaps = []
        for comfort in (0, 5):
            path = route((0, 0), (45, 0), [obstacle], (-20, -20, 65, 20), comfort)
            gaps.append(min(_segment_distance(*a, *b, *obstacle[:4])
                            for a, b in zip(path, path[1:])))
        self.assertLess(gaps[0], 2)
        self.assertGreater(gaps[1], 4)

    def test_connect_spreads_traces_after_connecting_them(self):
        self.sketch.add("FakePot_1", "P1", x=30, y=10)
        comforts = []

        def record(start, goal, obstacles, bounds, comfort):
            comforts.append(comfort)
            if comfort and len(comforts) == 2:
                raise RoutingError("cannot improve")
            return route(start, goal, obstacles, bounds, comfort)

        with patch("fritzingpy.sketch.route", record):
            self.sketch.connect("P1.2", "J2.2")
        self.assertEqual(comforts[0], 0)
        self.assertGreater(comforts[-1], 0)
        self.assertTrue(self.sketch["J2.2"].used)

    def test_route_avoids_obstacles_between_grid_points_and_at_goal(self):
        for goal, obstacle in (((9, 0), (1.125, 0, 1.125, 0, 0.4)),
                               ((4, 0), (3.75, 0, 3.75, 0, 0.1)),
                               ((9, 0), (1.125, -0.5, 1.125, 0.5, 0.1))):
            with self.subTest(goal=goal):
                path = route((0, 0), goal, [obstacle], (-5, -5, 12, 5))
                for a, b in zip(path, path[1:]):
                    self.assertGreaterEqual(
                        _segment_distance(*a, *b, *obstacle[:4]), obstacle[4])

    def test_pins_and_usage(self):
        self.assertEqual(len(self.sketch.pins()), 8)
        self.assertEqual([p.ref for p in self.sketch.free_pins("J1")], ["J1.2", "J1.3", "J1.4"])
        self.assertTrue(self.sketch["J1.1"].used)

    def test_aliases_and_generated_python(self):
        names = self.dir / "names.txt"
        names.write_text("J2.2 = knob 1  # comment\nJ2.3 =\n")
        self.sketch.load_aliases(names)
        self.assertEqual(self.sketch["knob 1"].ref, "J2.2")
        constants = {}
        exec(python_code(self.sketch), constants)
        self.assertEqual(constants["J2_2"], "J2.2")
        self.assertEqual(constants["KNOB_1"], "J2.2")

    def test_command_line(self):
        names, code = self.dir / "names.txt", self.dir / "pins.py"
        arguments = [str(self.template), "--parts", str(self.parts),
                     "--write-aliases", str(names), "--write-python", str(code)]
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            main(arguments)
        self.assertIn("J1.1", output.getvalue())
        self.assertIn("in use", output.getvalue())
        self.assertIn("J2.4 =", names.read_text())
        self.assertIn("J2_4 = 'J2.4'", code.read_text())
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(FileExistsError):
            main(arguments)

    def test_find_parts(self):
        library = PartLibrary(parts_dirs=self.parts)
        for found in (library.find("potentio"), library.from_svg("fake.svg")):
            self.assertEqual([p.module_id for p in found], ["FakePot_1"])
        part = library.get("FakePot_1")
        self.assertEqual(part.path, str(self.parts / "core" / "fake.fzp"))
        self.assertEqual(len(part.holes), 1)
        self.assertAlmostEqual(part.pads["connector0"].x, 9)
        self.assertAlmostEqual(part.pads["connector0"].radius, 3.6)

    def test_add(self):
        definition = self.sketch.library.get("FakePot_1")
        pot = self.sketch.add(definition, "P1", x=10, y=10, rotation=180,
                              properties={"value": "10k"})
        self.assertEqual(pot.module_id, "FakePot_1")
        self.assertEqual(pot.element.find("property").get("value"), "10k")
        # pad0 is 9 units left of centre, so half a turn puts it on the right
        x, y, _ = pot["ccw"].pad
        self.assertAlmostEqual(x, 10 * 90 / 25.4 + 9, places=2)
        self.assertAlmostEqual(y, 10 * 90 / 25.4, places=2)
        with self.assertRaises(ValueError):
            self.sketch.add("FakePot_1", "P1", x=20, y=20)

    def test_connect_records_both_ends_and_survives_saving(self):
        pot = self.sketch.add("FakePot_1", "P1", x=30, y=10)
        self.sketch.connect(pot["wiper"], "J2.2")
        self.sketch.save(self.dir / "out.fzz")
        saved = Sketch(self.dir / "out.fzz", self.parts)
        self.assertTrue(saved["P1.wiper"].used)
        self.assertTrue(saved["J2.2"].used)
        self.assertFalse(saved["J2.1"].used)
        traces = self.traces(saved)[1:]
        self.assertTrue(traces)
        for trace in traces:
            view = trace.find("views/pcbView")
            self.assertEqual(view.get("layer"), "copper0trace")
            self.assertEqual(len(view.findall("connectors/connector")), 2)

    def test_failed_routing_changes_nothing(self):
        self.sketch.add("FakePot_1", "P1", x=30, y=10)
        self.sketch.add("FakePot_1", "P2", x=200, y=200)  # off the board
        before = len(list(self.sketch.root.iter()))
        with self.assertRaises(RoutingError):
            self.sketch.connect_all([("P1.2", "J2.2"), ("P2.2", "J2.3")])
        self.assertEqual(len(list(self.sketch.root.iter())), before)

    def test_unrouted_connections_survive_saving(self):
        pot = self.sketch.add("FakePot_1", "P1", x=30, y=10)
        views = self.sketch.part("J2").element.find("views")
        for name, layer in (("breadboardView", "breadboard"),
                            ("schematicView", "schematic")):
            view = ET.SubElement(views, name, layer=layer)
            ET.SubElement(view, "geometry", x="100", y="150")
        self.sketch.connect(pot["wiper"], "J2.2", routed=False)
        self.sketch.save(self.dir / "out.fzz")
        saved = Sketch(self.dir / "out.fzz", self.parts)
        self.assertTrue(saved["P1.wiper"].used)
        self.assertTrue(saved["J2.2"].used)
        wire = self.traces(saved)[-1]
        for name in ("breadboardView", "schematicView", "pcbView"):
            view = wire.find(f"views/{name}")
            self.assertEqual(view.find("geometry").get("wireFlags"), "128")
            self.assertEqual(len(view.findall("connectors/connector")), 2)
        self.assertFalse(int(wire.find("views/pcbView/geometry").get("wireFlags")) & 4)

    def test_unrouted_missing_view_does_not_change_sketch(self):
        self.sketch.add("FakePot_1", "P1", x=30, y=10)
        before = ET.tostring(self.sketch.root)
        with self.assertRaisesRegex(ValueError, "breadboardView"):
            self.sketch.connect("P1.2", "J2.2", routed=False)
        self.assertEqual(ET.tostring(self.sketch.root), before)

    def test_trace_autoroutable_flag(self):
        self.sketch.add("FakePot_1", "P1", x=30, y=10)
        self.sketch.connect("P1.2", "J2.2")
        for wire in self.traces(self.sketch)[1:]:
            self.assertEqual(wire.find("views/pcbView/geometry").get("wireFlags"), "36")

    def test_trace_can_be_excluded_from_autorouting(self):
        self.sketch.add("FakePot_1", "P1", x=30, y=10)
        self.sketch.connect("P1.2", "J2.2", autoroutable=False)
        for wire in self.traces(self.sketch)[1:]:
            self.assertEqual(wire.find("views/pcbView/geometry").get("wireFlags"), "4")

    def test_pots_and_buttons_example_uses_panel_signal_pins(self):
        pot = (FZP.replace("FakePot_1", POTENTIOMETER)
               .replace('name="ccw"', 'name="1 GND"')
               .replace('name="wiper"', 'name="2 Wiper"')
               .replace("</connectors>",
                        '<connector id="connector2" name="3 Supply"><views>'
                        '<pcbView><p svgId="mount"/></pcbView></views></connector>'
                        '<connector id="connector3" name="MP1 GND"><views>'
                        '<pcbView><p svgId="pad0"/></pcbView></views></connector>'
                        '<connector id="connector4" name="MP2 GND"><views>'
                        '<pcbView><p svgId="pad1"/></pcbView></views></connector></connectors>'))
        button = FZP.replace("FakePot_1", PUSHBUTTON).replace('name="ccw"', 'name="1 GND"').replace(
            "</connectors>", '<connector id="connector2" name="3 Signal"><views>'
            '<pcbView><p svgId="mount"/></pcbView></views></connector></connectors>')
        (self.parts / "core" / "panel-pot.fzp").write_text(pot)
        (self.parts / "core" / "panel-button.fzp").write_text(button)
        header_fz = FZ.replace("female_pin_header_4", "female_pin_header_10", 1).replace(
            "female_pin_header_4", "female_pin_header_8", 1).replace(
            "</instances>", '<instance moduleIdRef="generic_female_pin_header_4_100mil" '
            'modelIndex="5"><title>J3</title><views><pcbView layer="copper0">'
            '<geometry x="120" y="120"/></pcbView></views></instance></instances>')
        with zipfile.ZipFile(self.template, "w") as archive:
            archive.writestr("template.fz", header_fz)
        sketch = Sketch(self.template, self.parts)
        for header in ("J1", "J2", "J3"):
            views = sketch.part(header).element.find("views")
            for name, layer in (("breadboardView", "breadboard"),
                                ("schematicView", "schematic")):
                view = ET.SubElement(views, name, layer=layer)
                ET.SubElement(view, "geometry", x="0", y="0")

        build(sketch)
        sketch.save(self.dir / "panel.fzz")
        saved = Sketch(self.dir / "panel.fzz", self.parts)
        for i in range(1, 9):
            self.assertEqual(saved.part(f"P{i}").module_id, POTENTIOMETER)
            self.assertTrue(saved[f"P{i}.2"].used)
        for i in range(1, 7):
            self.assertEqual(saved.part(f"S{i}").module_id, PUSHBUTTON)
            self.assertTrue(saved[f"S{i}.3"].used)
        parts = {i.get("modelIndex"): i.findtext("title")
                 for i in saved.root.findall("instances/instance")}
        links = set()
        for wire in self.traces(saved)[1:]:
            view = wire.find("views/pcbView")
            self.assertEqual(view.find("geometry").get("wireFlags"), "128")
            ends = []
            for connector in view.findall("connectors/connector"):
                target = connector.find("connects/connect")
                ends.append((parts[target.get("modelIndex")], target.get("connectorId")))
            links.add(frozenset(ends))
        expected = set()
        for i in range(1, 9):
            expected.add(frozenset(((f"P{i}", "connector1"), ("J1", f"connector{i}"))))
            for pin in (0, 3, 4):
                expected.add(frozenset(((f"P{i}", f"connector{pin}"), ("J3", "connector0"))))
            expected.add(frozenset(((f"P{i}", "connector2"), ("J3", "connector1"))))
        for i in range(1, 7):
            expected.add(frozenset(((f"S{i}", "connector2"), ("J2", f"connector{i-1}"))))
            expected.add(frozenset(((f"S{i}", "connector0"), ("J3", "connector0"))))
        self.assertEqual(links, expected)

    def test_pots_and_buttons_requires_six_free_button_pins(self):
        sketch = Mock()
        sketch.free_pins.side_effect = [list(range(8)), list(range(5))]
        with self.assertRaisesRegex(SystemExit, "J2 needs 6 free pins"):
            build(sketch)
        sketch.add.assert_not_called()

    def test_microswirl_labels_follow_part_positions(self):
        for title, offset in (("P1", (6, -4)), ("S1", (2, -3.5))):
            part = self.sketch.add("FakePot_1", title, x=20, y=15)
            microswirl_top_panel.add_label(part, *offset)
            for name in ("schematicView", "pcbView"):
                view = part.element.find(f"views/{name}")
                geometry, label = view.find("geometry"), view.find("titleGeometry")
                self.assertEqual(label.get("visible"), "true")
                self.assertEqual(label.get("fontSize"), "5")
                self.assertEqual(label.get("textColor"), "#ffffff")
                self.assertIsNotNone(label.find('displayKey[@key=""]'))
                self.assertAlmostEqual(float(label.get("x")) - float(geometry.get("x")),
                                       offset[0] * 90 / 25.4)
                self.assertAlmostEqual(float(label.get("y")) - float(geometry.get("y")),
                                       offset[1] * 90 / 25.4)
            self.assertIsNone(part.element.find("views/breadboardView/titleGeometry"))

    def test_microswirl_main_uses_fixed_paths_and_routing(self):
        folder = Path(microswirl_top_panel.__file__).resolve().parents[2] / \
            "Microswirl participant pack" / "Fritzing"
        with patch.object(microswirl_top_panel, "Sketch") as sketch, \
                patch.object(microswirl_top_panel, "build") as build_panel:
            microswirl_top_panel.main()
        sketch.assert_called_once_with(folder / "template.fzz")
        build_panel.assert_called_once_with(sketch.return_value, routed=True, autoroutable=False)
        sketch.return_value.save.assert_called_once_with(
            folder / "MEG_microswirl.fzz")


if __name__ == "__main__":
    unittest.main()
