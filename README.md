# fritzingpy
Python library for algorythmic circuit knowledge and modiifcation.

Read a template Fritzing sketch (`.fzz`), list its header pins, then place parts
and wire them to those pins from Python. It needs Python 3.9+ and the parts
library of a Fritzing install, and has no other dependencies.

```sh
pip install -e .
```

The library is looked for in `/usr/share/fritzing/parts`. Anywhere else (the
`fritzing-parts` folder of your install), set `FRITZING_PARTS`, or pass `--parts`
on the command line or `parts_dirs=` to `Sketch`.

## 1. List and name the pins

```sh
python -m fritzingpy template.fzz
python -m fritzingpy template.fzz --write-aliases names.txt   # then fill it in
python -m fritzingpy template.fzz --aliases names.txt --write-python pins.py
```

Pins are called `TITLE.NUMBER` (`J2.2`), and are marked `in use` when something
is already wired to them. In `names.txt` write your own names after the `=`:

```
J2.1 =   # Pin 1 (in use)
J2.2 = knob 1   # Pin 2
```

`pins.py` has a constant for every pin and name (`J2_2`, `KNOB_1`).

## 2. Add parts and connect them

```python
from fritzingpy import POTENTIOMETER, Sketch

sketch = Sketch("template.fzz")
sketch.load_aliases("names.txt")

free = sketch.free_pins("J2")          # J2.2, J2.3, ... if J2.1 is in use
pairs = []
for i in range(4):
    pot = sketch.add(POTENTIOMETER, f"P{i + 1}", x=14 + 19 * i, y=15, rotation=0)
    pairs.append((pot["wiper"], free[i]))

sketch.connect_all(pairs, layer="bottom")
sketch.save("out.fzz")
```

* `x`, `y` are the centre of the part in mm from the board's top left corner.
  Parts go on the top of the board; `rotation` is in degrees clockwise.
* `part[2]` or `part["wiper"]` is a pin. `sketch["knob 1"]` is a named pin.
* `connect(a, b)` routes one trace. `connect_all(pairs)` routes many, changing
  the order if one gets boxed in. Add all parts first, so traces avoid them.

[`examples/pots_and_buttons.py`](examples/pots_and_buttons.py) places 8 pots and
8 buttons and wires their signal pins to `J2` and `J3`. Its positions suit a
150 x 90 mm board with `J2` under the left half and `J3` under the right, so
change them to suit your template.

## Other parts

Any part in the library can be used, by its `moduleIdRef`:

```sh
python -m fritzingpy --find resistor
```

```python
from fritzingpy import PartLibrary

library = PartLibrary()
library.find("potentiometer")     # search moduleIdRef, title and family
library.from_svg("example.svg")   # parts which draw with this SVG file
part = library.get("20A9BBEE34_ST")
part.module_id, part.title, part.connectors, part.pads, part.path
sketch.add(part, "S1", x=50, y=50)
```

`moduleIdRef` is how Fritzing identifies a part. It is stored in the part's
`.fzp` file (which `parts.db` indexes), not in its SVG, so it is read from
there, along with the path of that file on this computer.

## Limitations

* Only the PCB view is wired. No breadboard or schematic connections are made.
* The router is simple: traces on one layer only, with no vias. Traces cannot
  cross, so where you put parts and which pins you pick matters. It raises
  `RoutingError`, leaving the sketch unchanged, if it cannot connect everything.
* Run Fritzing's Design Rules Check before ordering a board.

## Tests

```sh
python -m unittest discover tests
```
