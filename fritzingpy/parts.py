"""Part definitions: the data Fritzing keeps in .fzp and footprint SVG files.

All lengths are in Fritzing scene units (90 per inch).
"""
import math
import os
import re
import xml.etree.ElementTree as ET
from collections import namedtuple
from pathlib import Path

DPI = 90
UNITS_PER_MM = DPI / 25.4
IDENTITY = (1, 0, 0, 1, 0, 0)

Pad = namedtuple("Pad", "x y radius")
# connectors: [(id, name)] in pin order; pads: {id: Pad}; size: (width, height)
# holes: Pads of copper which is not a connector, such as mounting holes
PartDef = namedtuple("PartDef", "module_id title family properties connectors "
                                "pads size path holes")

_SUBFOLDERS = ("core", "user", "contrib", "obsolete")
_HEADER = re.compile(r"generic_(double_row_)?(?:fe)?male_pin_header_(\d+)_100mil$")


def apply(matrix, x, y):
    a, b, c, d, e, f = matrix
    return a * x + c * y + e, b * x + d * y + f


def _multiply(m, n):
    """Matrix which applies n first, then m."""
    a, b = apply(m[:4] + (0, 0), n[0], n[1])
    c, d = apply(m[:4] + (0, 0), n[2], n[3])
    return (a, b, c, d) + apply(m, n[4], n[5])


def _svg_transform(text):
    result = IDENTITY
    for name, args in re.findall(r"(\w+)\s*\(([^)]*)\)", text or ""):
        v = [float(n) for n in re.split(r"[\s,]+", args.strip())]
        if name == "matrix":
            m = tuple(v)
        elif name == "translate":
            m = (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0)
        elif name == "scale":
            m = (v[0], 0, 0, v[-1], 0, 0)
        elif name == "rotate":
            cos, sin = math.cos(math.radians(v[0])), math.sin(math.radians(v[0]))
            cx, cy = v[1:3] if len(v) > 2 else (0, 0)
            m = _multiply((cos, sin, -sin, cos, cx, cy), (1, 0, 0, 1, -cx, -cy))
        else:
            raise ValueError(f"unsupported SVG transform: {name}")
        result = _multiply(result, m)
    return result


def _length(text, illustrator):
    number, unit = re.match(r"\s*([-+\d.eE]+?)\s*([a-z]*)\s*$", text).groups()
    per_inch = {"in": 1, "cm": 2.54, "mm": 25.4, "mil": 1000, "pt": 72, "pc": 6}
    # Fritzing reads Adobe Illustrator pixels as points
    pixels = 72 if illustrator else DPI
    return float(number) / per_inch.get(unit, pixels) * DPI


def _shape(element):
    """(center x, center y, radius) of the first simple shape in element."""
    for node in element.iter():
        tag = node.tag.split("}")[-1]
        get = lambda name: float(node.get(name, 0))
        stroke = float(re.sub("[a-z]+$", "", node.get("stroke-width", "0"))) / 2
        if tag == "circle":
            return get("cx"), get("cy"), get("r") + stroke
        if tag == "ellipse":
            return get("cx"), get("cy"), max(get("rx"), get("ry")) + stroke
        if tag == "rect":
            w, h = get("width"), get("height")
            return get("x") + w / 2, get("y") + h / 2, max(w, h) / 2 + stroke
    return None


def read_svg(data, svg_ids):
    """Return (size, {key: Pad}, other copper Pads).

    svg_ids is a {key: element id} mapping.
    """
    root = ET.fromstring(data)
    illustrator = b"Adobe Illustrator" in data[:600]
    width = _length(root.get("width"), illustrator)
    height = _length(root.get("height"), illustrator)
    box = root.get("viewBox")
    vx, vy, vw, vh = [float(n) for n in re.split(r"[\s,]+", box.strip())] if box \
        else (0, 0, width, height)
    found = {}

    def walk(node, matrix):
        matrix = _multiply(matrix, _svg_transform(node.get("transform")))
        if node.get("id"):
            found.setdefault(node.get("id"), (node, matrix))
        for child in node:
            walk(child, matrix)

    scale = width / vw
    walk(root, (scale, 0, 0, height / vh, -vx * scale, -vy * height / vh))

    def pad(node, matrix):
        shape = _shape(node)
        if shape:
            x, y = apply(matrix, shape[0], shape[1])
            radius = shape[2] * math.sqrt(abs(matrix[0] * matrix[3] - matrix[1] * matrix[2]))
            return Pad(x, y, radius)
        return None

    pads = {key: pad(*found[svg_id]) for key, svg_id in svg_ids.items() if svg_id in found}
    copper = {node for key in ("copper0", "copper1") if key in found
              for node in found[key][0].iter()}
    used = set(svg_ids.values())
    holes = [pad(node, matrix) for key, (node, matrix) in found.items()
             if node in copper and key not in used and node.tag.endswith("circle")]
    return (width, height), {k: v for k, v in pads.items() if v}, holes


def _generic_header(module_id, double, count):
    """Fritzing generates these parts on the fly, so there are no files to read."""
    rows = count // 2 if double else count
    pads = {}
    for i in range(count):
        column, row = (0, i) if i < rows else (1, count - 1 - i)
        pads[f"connector{i}"] = Pad(6.3 + 9 * column, 6.3 + 9 * row, 3.5)
    connectors = [(f"connector{i}", f"Pin {i + 1}") for i in range(count)]
    title = f"Generic pin header - {count} pins"
    size = (21.6 if double else 12.6, 9 * rows + 3.6)
    return PartDef(module_id, title, "pin header", {}, connectors, pads, size,
                   f"{module_id}.fzp", [])


def _pin_order(connector):
    match = re.match(r"connector(\d+)$", connector[0])
    return int(match.group(1)) if match else math.inf


def _family(root):
    return next((p.text or "" for p in root.iterfind("properties/property")
                 if p.get("name") == "family"), "")


class PartLibrary:
    """Finds parts among those embedded in a sketch, then in parts folders.

    A parts folder is the ``fritzing-parts`` folder of a Fritzing install.
    """

    def __init__(self, embedded=None, parts_dirs=None):
        if parts_dirs is None:
            env = os.environ.get("FRITZING_PARTS")
            parts_dirs = env.split(os.pathsep) if env else ["/usr/share/fritzing/parts"]
        elif isinstance(parts_dirs, (str, Path)):
            parts_dirs = [parts_dirs]
        self.dirs = [Path(d) for d in parts_dirs]
        self.embedded = embedded or {}
        self._index = None
        self._cache = {}

    @property
    def index(self):
        """{moduleIdRef: (file path or embedded name, .fzp XML)}"""
        if self._index is None:
            self._index = {}
            for name, data in self.embedded.items():
                if name.endswith(".fzp"):
                    self._add_to_index(name, data)
            for folder in self.dirs:
                for sub in _SUBFOLDERS:
                    for path in sorted((folder / sub).glob("*.fzp")):
                        self._add_to_index(path, path.read_bytes())
        return self._index

    def _add_to_index(self, source, data):
        try:
            root = ET.fromstring(data)
        except ET.ParseError:
            return
        if root.get("moduleId"):
            self._index.setdefault(root.get("moduleId"), (source, root))

    def find(self, text):
        """PartDefs whose moduleIdRef, title or family contains text."""
        text = text.lower()
        return [self.get(module_id) for module_id, (_, root) in self.index.items()
                if any(text in value.lower() for value in
                       (module_id, root.findtext("title", ""), _family(root)))]

    def from_svg(self, svg):
        """PartDefs which use the SVG file (a name or path) in any view.

        SVG files do not record a moduleIdRef, and several parts may share one.
        """
        name = Path(svg).name
        return [self.get(module_id) for module_id, (_, root) in self.index.items()
                if any(Path(layers.get("image", "")).name == name
                       for layers in root.iterfind("views/*/layers"))]

    def _svg(self, source, image):
        if isinstance(source, str):
            data = self.embedded.get("svg." + image.replace("/", "."))
            if data:
                return data
        for folder in self.dirs:
            for sub in _SUBFOLDERS:
                path = folder / "svg" / sub / image
                if path.is_file():
                    return path.read_bytes()
        return None

    def get(self, module_id):
        """Return the PartDef for module_id, or None if it cannot be found."""
        if module_id not in self._cache:
            self._cache[module_id] = self._load(module_id)
        return self._cache[module_id]

    def _load(self, module_id):
        if module_id not in self.index:
            match = _HEADER.match(module_id)
            return match and _generic_header(module_id, match.group(1), int(match.group(2)))
        source, root = self.index[module_id]
        connectors, svg_ids = [], {}
        for node in root.findall("connectors/connector"):
            connectors.append((node.get("id"), node.get("name", "")))
            pin = node.find("views/pcbView/p")
            if pin is not None:
                svg_ids[node.get("id")] = pin.get("svgId")
        connectors.sort(key=_pin_order)
        size, pads, holes = (0, 0), {}, []
        layers = root.find("views/pcbView/layers")
        if layers is not None:
            svg = self._svg(source, layers.get("image"))
            if svg:
                try:
                    size, pads, holes = read_svg(svg, svg_ids)
                except (ValueError, AttributeError, ET.ParseError):
                    pass  # unreadable footprint: the pins can still be listed
        properties = {p.get("name"): p.text or ""
                      for p in root.iterfind("properties/property")}
        return PartDef(module_id, root.findtext("title", ""), _family(root), properties,
                       connectors, pads, size, str(source), holes)
