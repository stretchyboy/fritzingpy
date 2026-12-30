"""Add 8 pots and 8 buttons to a template and wire them to its headers.

    python examples/pots_and_buttons.py template.fzz out.fzz

Each pot's middle leg goes to the next free pin of the POT_HEADER part, and
each button to the next free pin of BUTTON_HEADER, over the bottom layer.
Change the positions (mm from the board's top left) to suit your board.
"""
import argparse

from fritzingpy import POTENTIOMETER, PUSHBUTTON, Sketch

POT_HEADER, BUTTON_HEADER = "J2", "J3"


def build(sketch):
    pot_pins = sketch.free_pins(POT_HEADER)
    button_pins = sketch.free_pins(BUTTON_HEADER)
    if len(pot_pins) < 8 or len(button_pins) < 8:
        raise SystemExit(f"{POT_HEADER} and {BUTTON_HEADER} each need 8 free pins")

    pots, buttons = [], []
    for i in range(8):
        column, row = i % 4, i // 4
        pots.append(sketch.add(POTENTIOMETER, f"P{i + 1}",
                               x=15 + 24 * column, y=14 + 22 * row))
    for i in range(8):
        buttons.append(sketch.add(PUSHBUTTON, f"S{i + 1}", x=10 + 12.5 * i, y=60))

    # Place everything before routing, so that traces avoid every pad.
    sketch.connect_all(
        [(pot["wiper"], pin) for pot, pin in zip(pots, pot_pins)] +
        [(button[1], pin) for button, pin in zip(buttons, button_pins)],
        layer="bottom")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template")
    parser.add_argument("output")
    parser.add_argument("--parts", help="fritzing-parts folder")
    args = parser.parse_args()
    sketch = Sketch(args.template, args.parts)
    build(sketch)
    sketch.save(args.output)


if __name__ == "__main__":
    main()
