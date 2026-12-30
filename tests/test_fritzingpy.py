"""Tests using a tiny made-up parts library, so Fritzing is not needed."""
import contextlib
import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fritzingpy import PartLibrary, RoutingError, Sketch  # noqa: E402
from fritzingpy.__main__ import main, python_code  # noqa: E402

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


if __name__ == "__main__":
    unittest.main()
