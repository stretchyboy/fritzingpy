"""Read, modify and write Fritzing sketches (.fzz)."""
import math
import re
import xml.etree.ElementTree as ET
import zipfile

from .parts import IDENTITY, UNITS_PER_MM, PartLibrary, apply
from .router import COMFORT, RoutingError, route

POTENTIOMETER = "alps-starter-pot9mm"
PUSHBUTTON = "20A9BBEE34_ST"

# instances which are not components with pins
_IGNORED = {"WireModuleID", "HoleModuleID", "ViaModuleID", "NoteModuleID",
            "LogoTextModuleID", "newLogoImageModuleID"}
_LAYERS = {"bottom": ("copper0trace", "#f28a00"), "top": ("copper1trace", "#ffcb33")}
_TRACE_WIDTH = 2.16  # 24 mil
_CLEARANCE = 1.35  # 15 mil
_SPREAD_PASSES = 3


def _matrix(geometry):
    transform = None if geometry is None else geometry.find("transform")
    if transform is None:
        return IDENTITY
    return tuple(float(transform.get(k)) for k in ("m11", "m12", "m21", "m22", "m31", "m32"))


def _number(value):
    return f"{value:.6g}"


class Pin:
    def __init__(self, part, number, connector_id, name):
        self.part, self.number, self.id, self.name = part, number, connector_id, name

    @property
    def ref(self):
        return f"{self.part.title}.{self.number}"

    @property
    def pad(self):
        """(x, y, radius) of the PCB pad in sketch units, or None."""
        view = self.part.element.find("views/pcbView")
        definition = self.part.definition
        pad = definition and definition.pads.get(self.id)
        if view is None or pad is None:
            return None
        return self.part._place(pad)

    @property
    def used(self):
        """True if a wire or trace is attached in any view."""
        wires = self.part.sketch._wire_indexes()
        return any(
            connect.get("modelIndex") in wires
            for connector in self.part.element.findall("views/*/connectors/connector")
            if connector.get("connectorId") == self.id
            for connect in connector.findall("connects/connect"))

    def __repr__(self):
        return f"<Pin {self.ref} {self.name!r}>"


class Part:
    """A component of a sketch; index it by pin number (from 1) or pin name."""

    def __init__(self, sketch, element):
        self.sketch, self.element = sketch, element

    @property
    def title(self):
        return self.element.findtext("title", "")

    @property
    def module_id(self):
        return self.element.get("moduleIdRef")

    @property
    def definition(self):
        return self.sketch.library.get(self.module_id)

    @property
    def pins(self):
        definition = self.definition
        if definition is None:
            return []
        pins = []
        for position, (connector_id, name) in enumerate(definition.connectors, 1):
            match = re.match(r"connector(\d+)$", connector_id)
            number = int(match.group(1)) + 1 if match else position
            pins.append(Pin(self, number, connector_id, name))
        return pins

    def _place(self, pad):
        """(x, y, radius) in sketch units of a Pad of this part's footprint."""
        geometry = self.element.find("views/pcbView/geometry")
        x, y = apply(_matrix(geometry), pad.x, pad.y)
        return float(geometry.get("x")) + x, float(geometry.get("y")) + y, pad.radius

    def __getitem__(self, key):
        pins = self.pins
        for pin in pins:
            if pin.number == key or str(pin.number) == key:
                return pin
        for pin in pins:
            if isinstance(key, str) and key.lower() in (pin.name.lower(), pin.id.lower()):
                return pin
        raise KeyError(f"{self.title} ({self.module_id}) has no pin {key!r}")

    def __repr__(self):
        return f"<Part {self.title} {self.module_id}>"


class Sketch:
    """A .fzz sketch.

    parts_dirs lists ``fritzing-parts`` folders; it defaults to the
    FRITZING_PARTS environment variable, then /usr/share/fritzing/parts.
    """

    def __init__(self, path, parts_dirs=None):
        with zipfile.ZipFile(path) as archive:
            self._files = {name: archive.read(name) for name in archive.namelist()}
        self._fz_name = next(n for n in self._files if n.endswith(".fz"))
        self.root = ET.fromstring(self._files[self._fz_name])
        self._instances = self.root.find("instances")
        self.library = PartLibrary(self._files, parts_dirs)
        self.aliases = {}

    # -- reading ---------------------------------------------------------

    @property
    def parts(self):
        return [Part(self, i) for i in self._instances
                if i.get("moduleIdRef") not in _IGNORED
                and i.find("views/pcbView") is not None
                and i.find("views/pcbView").get("layer") != "board"]

    def part(self, title):
        for part in self.parts:
            if part.title == title:
                return part
        raise KeyError(f"no part titled {title!r}")

    def pins(self):
        return [pin for part in self.parts for pin in part.pins]

    def free_pins(self, title):
        """Unused pins of a part, in pin order."""
        return [pin for pin in self.part(title).pins if not pin.used]

    def __getitem__(self, ref):
        """Look up a pin by alias, "TITLE.NUMBER" or "TITLE.NAME"."""
        ref = self.aliases.get(ref, ref)
        for part in self.parts:
            if ref.startswith(part.title + "."):
                return part[ref[len(part.title) + 1:]]
        raise KeyError(f"no pin {ref!r}")

    def alias(self, name, ref):
        self.aliases[name] = self[ref].ref

    def load_aliases(self, path):
        """Read "TITLE.PIN = name" lines; blank names are skipped."""
        with open(path, encoding="utf-8") as lines:
            for line in lines:
                ref, _, name = line.split("#")[0].partition("=")
                if name.strip():
                    self.alias(name.strip(), ref.strip())

    @property
    def origin(self):
        """Top left corner of the board, or (0, 0) without a board."""
        geometry = self._board_geometry()
        if geometry is None:
            return 0.0, 0.0
        return float(geometry.get("x")), float(geometry.get("y"))

    def _board_geometry(self):
        for instance in self._instances:
            view = instance.find("views/pcbView")
            if view is not None and view.get("layer") == "board":
                return view.find("geometry")
        return None

    def _wire_indexes(self):
        return {i.get("modelIndex") for i in self._instances
                if i.get("moduleIdRef") == "WireModuleID"}

    # -- modifying -------------------------------------------------------

    def _new_instance(self, module_id, path, title):
        indexes = [int(i.get("modelIndex")) for i in self._instances]
        instance = ET.SubElement(self._instances, "instance", moduleIdRef=module_id,
                                 modelIndex=str(max(indexes, default=0) + 1), path=path)
        ET.SubElement(instance, "title").text = title
        ET.SubElement(instance, "views")
        return instance

    def add(self, part, title, x, y, rotation=0, properties=None):
        """Place a part on the top of the board.

        part is a moduleIdRef or a PartDef from self.library. properties sets
        values such as {"resistance": "10k"}.

        x and y give the position of its center in mm from the board's top
        left corner, and rotation is in degrees clockwise.
        """
        if any(i.findtext("title") == title for i in self._instances):
            raise ValueError(f"there is already a part titled {title!r}")
        module_id = getattr(part, "module_id", part)
        definition = self.library.get(module_id)
        if definition is None or not all(definition.size):
            raise ValueError(f"cannot find the part {module_id!r} and its PCB "
                             "footprint; check parts_dirs")
        instance = self._new_instance(module_id, definition.path, title)
        for name, value in (properties or {}).items():
            ET.SubElement(instance, "property", name=name, value=value)
        half_w, half_h = definition.size[0] / 2, definition.size[1] / 2
        left = self.origin[0] + x * UNITS_PER_MM - half_w
        top = self.origin[1] + y * UNITS_PER_MM - half_h
        cos, sin = math.cos(math.radians(rotation)), math.sin(math.radians(rotation))
        offset_x = half_w - cos * half_w + sin * half_h
        offset_y = half_h - sin * half_w - cos * half_h
        for view, layer in (("breadboardView", "breadboard"), ("pcbView", "copper0"),
                            ("schematicView", "schematic")):
            element = ET.SubElement(instance.find("views"), view, layer=layer)
            geometry = ET.SubElement(element, "geometry", z="5.5",
                                     x=_number(left), y=_number(top))
            if view == "pcbView" and rotation % 360:
                ET.SubElement(geometry, "transform", {
                    "m11": _number(cos), "m12": _number(sin), "m13": "0",
                    "m21": _number(-sin), "m22": _number(cos), "m23": "0",
                    "m31": _number(offset_x), "m32": _number(offset_y), "m33": "1"})
        return Part(self, instance)

    def connect(self, a, b, layer="bottom", *, routed=True, autoroutable=True):
        """Connect two pins (Pin objects or references)."""
        self.connect_all([(a, b)], layer, routed=routed, autoroutable=autoroutable)

    def connect_all(self, pairs, layer="bottom", *, routed=True, autoroutable=True):
        """Connect each (pin, pin) pair.

        With routed=False, leave connections for Fritzing's autorouter.
        Otherwise, route traces on one layer, optionally marking them
        autoroutable. Nothing is changed unless every pair can be routed.
        """
        trace_layer, color = _LAYERS[layer]
        nets = []
        for pair in pairs:
            a, b = (p if isinstance(p, Pin) else self[p] for p in pair)
            for pin in (a, b):
                if pin.pad is None:
                    raise ValueError(f"the PCB position of {pin.ref} is unknown")
            nets.append((a, b))

        if not routed:
            for a, b in nets:
                for pin in (a, b):
                    for view in ("breadboardView", "schematicView", "pcbView"):
                        if pin.part.element.find(f"views/{view}") is None:
                            raise ValueError(f"{pin.ref} has no {view}")
            for a, b in nets:
                self._add_unrouted(a, b)
            return

        bounds, tried = self._bounds(), set()
        order = list(range(len(nets)))

        def find(n, planned, comfort):
            ends = tuple(pin.pad[:2] for pin in nets[n])
            return route(*ends, self._obstacles(trace_layer, ends, planned),
                         bounds, comfort)

        # First pack everything in, which leaves the most room to connect...
        while True:
            tried.add(tuple(order))
            paths, planned = {}, []
            try:
                for n in order:
                    paths[n] = find(n, planned, 0)
                    planned += zip(paths[n], paths[n][1:])
                break
            except RoutingError:
                order.remove(n)
                order.insert(0, n)
                if tuple(order) in tried or len(tried) > 3 * len(nets):
                    a, b = nets[n]
                    raise RoutingError(f"no room on the {layer} layer to connect "
                                       f"{a.ref} to {b.ref}") from None

        # ...then spread the traces out, moving one at a time into free space.
        for _ in range(_SPREAD_PASSES):
            for n in order:
                others = [segment for m, path in paths.items() if m != n
                          for segment in zip(path, path[1:])]
                try:
                    paths[n] = find(n, others, COMFORT)
                except RoutingError:
                    pass  # keep the path it has

        for n, (a, b) in enumerate(nets):
            self._add_trace(a, b, paths[n], trace_layer, color, autoroutable)

    def _add_trace(self, a, b, path, trace_layer, color, autoroutable):
        title_number = sum(i.get("moduleIdRef") == "WireModuleID" for i in self._instances)
        wires = []
        for (x1, y1), (x2, y2) in zip(path, path[1:]):
            title_number += 1
            wire = self._new_instance("WireModuleID", ":/resources/parts/core/wire.fzp",
                                      f"Trace{title_number}")
            view = ET.SubElement(wire.find("views"), "pcbView", layer=trace_layer)
            if trace_layer == "copper0trace":
                view.set("bottom", "true")
            ET.SubElement(view, "geometry", z="6.5", x=_number(x1), y=_number(y1),
                          x1="0", y1="0", x2=_number(x2 - x1), y2=_number(y2 - y1),
                          wireFlags=str(4 | (32 if autoroutable else 0)))
            ET.SubElement(view, "wireExtras", mils="24", color=color,
                          opacity="1", banded="0")
            wires.append(wire)

        def end(instance, connector_id):
            view = instance.find("views/pcbView")
            return instance.get("modelIndex"), connector_id, view

        chain = [(end(a.part.element, a.id), end(wires[0], "connector0"))]
        chain += [(end(w, "connector1"), end(n, "connector0")) for w, n in zip(wires, wires[1:])]
        chain.append((end(wires[-1], "connector1"), end(b.part.element, b.id)))
        for first, second in chain:
            self._link(first, second)
            self._link(second, first)

    def _add_unrouted(self, a, b):
        number = sum(i.get("moduleIdRef") == "WireModuleID" for i in self._instances)
        wire = self._new_instance("WireModuleID", ":/resources/parts/core/wire.fzp",
                                  f"Wire{number + 1}")
        x1, y1 = a.pad[:2]
        x2, y2 = b.pad[:2]
        for view_name, layer in (("schematicView", "schematicTrace"),
                                 ("breadboardView", "breadboardWire"),
                                 ("pcbView", "copper1trace")):
            view = ET.SubElement(wire.find("views"), view_name, layer=layer)
            ET.SubElement(view, "geometry", z="5.5", x=_number(x1), y=_number(y1),
                          x1="0", y1="0", x2=_number(x2 - x1), y2=_number(y2 - y1),
                          wireFlags="128")
            ET.SubElement(view, "wireExtras", mils="10", color="#404040",
                          opacity="1", banded="0")
            for pin, connector_id in ((a, "connector0"), (b, "connector1")):
                part_view = pin.part.element.find(f"views/{view_name}")
                part_end = pin.part.element.get("modelIndex"), pin.id, part_view
                wire_end = wire.get("modelIndex"), connector_id, view
                self._link(part_end, wire_end)
                self._link(wire_end, part_end)

    @staticmethod
    def _link(source, target):
        _, connector_id, view = source
        index, target_id, target_view = target
        connectors = view.find("connectors")
        if connectors is None:
            connectors = ET.SubElement(view, "connectors")
        for connector in connectors:
            if connector.get("connectorId") == connector_id:
                break
        else:
            connector = ET.SubElement(connectors, "connector", connectorId=connector_id,
                                      layer=view.get("layer"))
            ET.SubElement(connector, "geometry", x="0", y="0")
        connects = connector.find("connects")
        if connects is None:
            connects = ET.SubElement(connector, "connects")
        ET.SubElement(connects, "connect", connectorId=target_id, modelIndex=index,
                      layer=target_view.get("layer"))

    def _obstacles(self, trace_layer, ends, planned):
        """Everything a new trace between ends must keep away from."""
        pad_margin = _TRACE_WIDTH / 2 + _CLEARANCE
        obstacles = []
        for pin in self.pins():
            pad = pin.pad
            if pad and all(math.dist(pad[:2], end) > 0.1 for end in ends):
                obstacles.append((*pad[:2], *pad[:2], pad[2] + pad_margin))
        for part in self.parts:
            for hole in part.definition.holes if part.definition else []:
                x, y, radius = part._place(hole)
                obstacles.append((x, y, x, y, radius + pad_margin))
        segments = list(planned)
        for instance in self._instances:
            view = instance.find("views/pcbView")
            if view is None:
                continue
            geometry = view.find("geometry")
            module_id = instance.get("moduleIdRef")
            if (module_id == "WireModuleID" and view.get("layer") == trace_layer
                    and int(geometry.get("wireFlags", "4")) & 4):
                x, y = float(geometry.get("x")), float(geometry.get("y"))
                far = x + float(geometry.get("x2")), y + float(geometry.get("y2"))
                segments.append(((x, y), far))
            elif module_id in ("HoleModuleID", "ViaModuleID"):
                size = next((p.get("value") for p in instance.findall("property")
                             if p.get("name") == "hole size"), "3.2mm,0.5mm")
                hole, ring = (float(re.match(r"[\d.]+", v).group()) *
                              (90 if v.endswith("in") else UNITS_PER_MM)
                              for v in size.split(","))
                radius = hole / 2 + ring
                center = (float(geometry.get("x")) + 2 + radius,
                          float(geometry.get("y")) + 2 + radius)
                obstacles.append((*center, *center, radius + pad_margin))
        for segment in segments:
            # traces already on either pin belong to the same net
            if all(math.dist(p, end) > 0.1 for p in segment for end in ends):
                obstacles.append((*segment[0], *segment[1], _TRACE_WIDTH + _CLEARANCE))
        return obstacles

    def _bounds(self):
        """The area traces may use: the board, else the parts plus a margin."""
        margin = _TRACE_WIDTH / 2 + _CLEARANCE
        board = self.root.find("boards/board")
        if board is not None and self._board_geometry() is not None:
            left, top = self.origin
            width, height = (
                float(re.match(r"[\d.]+", board.get(k)).group()) * UNITS_PER_MM *
                {"mm": 1, "cm": 10, "in": 25.4}[board.get(k)[-2:]]
                for k in ("width", "height"))
            return left + margin, top + margin, left + width - margin, top + height - margin
        xs, ys = zip(*(pin.pad[:2] for pin in self.pins() if pin.pad))
        return min(xs) - 90, min(ys) - 90, max(xs) + 90, max(ys) + 90

    # -- writing ---------------------------------------------------------

    def save(self, path):
        self._files[self._fz_name] = ET.tostring(self.root, encoding="UTF-8",
                                                 xml_declaration=True)
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, data in self._files.items():
                archive.writestr(name, data)
