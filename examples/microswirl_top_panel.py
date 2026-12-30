"""Add 8 pots and 6 buttons to a template and connect them to its headers.

    python examples/microswirl_top_panel.py

Each pot's middle leg goes to the next free pin of the POT_HEADER part, and
each button to the next free pin of BUTTON_HEADER. Signals are routed on the
bottom layer and excluded from autorouting. Pot ground, mounting pins and
supply, and button ground connect to J3 as unrouted nets.
"""
import xml.etree.ElementTree as ET
from pathlib import Path

from fritzingpy import Sketch
from fritzingpy.parts import UNITS_PER_MM

POTENTIOMETER = "microswirl-tt-p0915n-fc15br10k"
PUSHBUTTON = "microswirl-inspection-v2-switch"
POT_HEADER, BUTTON_HEADER = "J1", "J2"


def add_label(part, x_offset, y_offset):
    x_offset *= UNITS_PER_MM
    y_offset *= UNITS_PER_MM
    for view_name in ("schematicView", "pcbView"):
        view = part.element.find(f"views/{view_name}")
        geometry = view.find("geometry")
        label = ET.SubElement(
            view, "titleGeometry", visible="true",
            x=str(float(geometry.get("x")) + x_offset),
            y=str(float(geometry.get("y")) + y_offset),
            z="12.5", xOffset=str(x_offset), yOffset=str(y_offset),
            fontSize="5", textColor="#ffffff")
        ET.SubElement(label, "displayKey", key="")


def build(sketch, *, routed=False, autoroutable=True):
    pot_pins = sketch.free_pins(POT_HEADER)
    button_pins = sketch.free_pins(BUTTON_HEADER)
    if len(pot_pins) < 8:
        raise SystemExit(f"{POT_HEADER} needs 8 free pins")

    if len(button_pins) < 6:
        raise SystemExit(f"{BUTTON_HEADER} needs 6 free pins")

    ground, supply = sketch["J3.1"], sketch["J3.2"]

    # A 4 x 2 bank of pots on the zigzag pattern up and down so they all fit
    # 6 buttons
    pots, buttons = [], []
    for i in range(8):
        '''
        #column, row = divmod(i, 2)
        row, column = divmod(i, 4)
                
        pots.append(sketch.add(POTENTIOMETER, f"p{i + 1}",
                               x= 30 + 20 * column, y=15 + 20 * row))
        
        '''
        column = i
        row = i %2
        pots.append(sketch.add(POTENTIOMETER, f"P{i + 1}",
                               x= 20 + 12.5 * column, y=15 + 20 * row))
        add_label(pots[-1], 0, 0)
    for i in range(6):
        column = i
        row = 0
        buttons.append(sketch.add(PUSHBUTTON, f"B{i + 1}",
                                      x= 22.5 + 15 * column, y=75 - 20 * row))
        add_label(buttons[-1], 2, -1.5)

    # Place everything before routing, so that traces avoid every pad.
    sketch.connect_all(
        [(pot["2 Wiper"], pin) for pot, pin in zip(pots, pot_pins)] +
        [(button["3 Signal"], pin) for button, pin in zip(buttons, button_pins)],
        layer="bottom", routed=routed, autoroutable=autoroutable)
    sketch.connect_all(
        [(ground, pot[pin]) for pot in pots
         for pin in ("1 GND", "MP1 GND", "MP2 GND")] +
        [(supply, pot["3 Supply"]) for pot in pots] +
        [(ground, button["1 GND"]) for button in buttons],
        routed=False)


def main():
    folder = Path(__file__).resolve().parents[2] / "Microswirl participant pack" / "Fritzing"
    output = folder / "MEG_microswirl.fzz"
    # if output.exists():
    #    raise FileExistsError(f"Refusing to overwrite {output}")
    sketch = Sketch(folder / "template.fzz")
    build(sketch, routed=True, autoroutable=False)
    sketch.save(output)


if __name__ == "__main__":
    main()
