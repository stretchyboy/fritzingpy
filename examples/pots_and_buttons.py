"""Add 8 pots and 6 buttons to a template and connect them to its headers.

    python examples/pots_and_buttons.py template.fzz out.fzz

Each pot's middle leg goes to the next free pin of the POT_HEADER part, and
each button to the next free pin of BUTTON_HEADER. Connections are left
unrouted for Fritzing unless --route is specified for the signals. Pot ground,
mounting pins and supply, and button ground connect to J3 as unrouted nets.
The positions (mm from the board's top left) suit a 120 x 90 mm board with
POT_HEADER below the left half and BUTTON_HEADER below the right half.
"""
import argparse

from fritzingpy import Sketch

POTENTIOMETER = "microswirl-tt-p0915n-fc15br10k"
PUSHBUTTON = "microswirl-inspection-v2-switch"
POT_HEADER, BUTTON_HEADER = "J1", "J2"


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
        column = i
        row = i %2
        pots.append(sketch.add(POTENTIOMETER, f"P{i + 1}",
                               x= 20 + 12.5 * column, y=15 + 20 * row))
    for i in range(6):
        column = i
        row = 0
        buttons.append(sketch.add(PUSHBUTTON, f"S{i + 1}",
                                      x= 20 + 12.5 * column, y=70 - 20 * row))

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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template")
    parser.add_argument("output")
    parser.add_argument("--parts", help="fritzing-parts folder")
    parser.add_argument("--route", action="store_true", help="route PCB traces in Python")
    parser.add_argument("--do-not-autoroute", action="store_true",
                        help="exclude Python-created PCB traces from Fritzing's autorouter")
    args = parser.parse_args()
    if args.do_not_autoroute and not args.route:
        parser.error("--do-not-autoroute requires --route")
    sketch = Sketch(args.template, args.parts)
    build(sketch, routed=args.route, autoroutable=not args.do_not_autoroute)
    sketch.save(args.output)


if __name__ == "__main__":
    main()
