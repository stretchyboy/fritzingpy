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
  Pass `routed=False` to leave connections for Fritzing's autorouter instead.
  Python-routed traces are autoroutable by default; pass `autoroutable=False`
  to set Fritzing's "Do not autoroute" flag.

[`examples/pots_and_buttons.py`](examples/pots_and_buttons.py) places 8 pots and
6 buttons using the TT P0915N-FC15BR10K and Omron B3F-1000 panel parts
embedded in the Microswirl template, and connects their signal pins to `J1`
and `J2`. It connects pot grounds and mounting pins and button grounds to
`J3.1`, and pot supplies to `J3.2` (3.3 V), matching the two-control example.
All connections are unrouted by default. Use `--route` to route the signals in
Python, and add `--do-not-autoroute` to exclude those traces from Fritzing's
autorouter; ground and supply remain unrouted. The positions suit a 120 x 90 mm
board, so change them to suit your template.

[`examples/microswirl_top_panel.py`](examples/microswirl_top_panel.py) is a
specific panel layout. Run it without arguments; `main()` uses the sibling
Microswirl participant pack's `template.fzz` and writes
`MEG_microswirl.fzz`, routing signals with the "Do not autoroute" flag. It
overwrites that file, so any manual changes or copper fills saved in it are
lost.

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

* Python-routed traces are wired only in the PCB view. Unrouted connections
  also appear in the breadboard and schematic views.
* The router is simple: traces on one layer only, with no vias. Traces cannot
  cross, so where you put parts and which pins you pick matters. It raises
  `RoutingError`, leaving the sketch unchanged, if it cannot connect everything.
  It keeps at least 15 mil (0.381 mm) from its modelled obstacles, and about
  1.5 mm more where there is room, but does not check copper fills or every
  possible footprint shape.
* Run Fritzing's Design Rules Check before ordering a board.

## Tests

```sh
python -m unittest discover tests
```
