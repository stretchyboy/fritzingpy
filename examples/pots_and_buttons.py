"""Add 8 pots and 8 buttons to a template and wire them to its headers.

    python examples/pots_and_buttons.py template.fzz out.fzz

Each pot's middle leg goes to the next free pin of the POT_HEADER part, and
each button to the next free pin of BUTTON_HEADER, over the bottom layer.
The positions (mm from the board's top left) suit a 150 x 90 mm board with
POT_HEADER below the left half and BUTTON_HEADER below the right half.
"""
import argparse

from fritzingpy import POTENTIOMETER, PUSHBUTTON, Sketch

POT_HEADER, BUTTON_HEADER = "J2", "J3"


def build(sketch):
    pot_pins = sketch.free_pins(POT_HEADER)
    button_pins = sketch.free_pins(BUTTON_HEADER)
    if len(pot_pins) < 8 or len(button_pins) < 8:
        raise SystemExit(f"{POT_HEADER} and {BUTTON_HEADER} each need 8 free pins")

    # A 4 x 2 bank of pots on the left and of buttons on the right, so that
    # each bank can sit above its header: traces on one layer cannot cross.
    pots, buttons = [], []
    for i in range(8):
        row, column = divmod(i, 4)
        pots.append(sketch.add(POTENTIOMETER, f"P{i + 1}",
                               x=14 + 19 * column, y=14 + 22 * row))
        buttons.append(sketch.add(PUSHBUTTON, f"S{i + 1}",
                                  x=94 + 14 * column, y=18 + 20 * row))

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
