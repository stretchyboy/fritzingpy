"""List the pins of a template sketch: python -m fritzingpy template.fzz"""
import argparse
import keyword
import re

from .parts import PartLibrary
from .sketch import Sketch


def _identifier(text):
    name = re.sub(r"\W", "_", text).upper()
    return "_" + name if name[:1].isdigit() or keyword.iskeyword(name) else name


def python_code(sketch):
    """Python constants for every pin, plus one for each alias."""
    lines, seen = ['"""Pins of the template sketch, for use with fritzingpy."""'], set()
    entries = [(pin.ref, pin.ref, f"{pin.name}{' (in use)' if pin.used else ''}")
               for pin in sketch.pins()]
    entries += [(name, ref, "alias") for name, ref in sketch.aliases.items()]
    for label, ref, comment in entries:
        name = _identifier(label)
        while name in seen:
            name += "_"
        seen.add(name)
        comment = " ".join(comment.split())
        lines.append(f"{name} = {ref!r}  # {comment}")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m fritzingpy", description=__doc__)
    parser.add_argument("template", nargs="?", help=".fzz file to read")
    parser.add_argument("--find", metavar="TEXT", help="search the parts library")
    parser.add_argument("--parts", action="append", help="fritzing-parts folder")
    parser.add_argument("--aliases", help='file of "TITLE.PIN = name" lines')
    parser.add_argument("--write-aliases", metavar="FILE",
                        help="write an alias file for you to fill in")
    parser.add_argument("--write-python", metavar="FILE",
                        help="write Python constants for the pins")
    args = parser.parse_args(argv)

    if args.find:
        for part in PartLibrary(parts_dirs=args.parts).find(args.find):
            print(f"{part.module_id}  {part.title}\n    {part.path}")
        return
    if not args.template:
        parser.error("a template is required")
    sketch = Sketch(args.template, args.parts)
    if args.aliases:
        sketch.load_aliases(args.aliases)
    names = {ref: name for name, ref in sketch.aliases.items()}
    for part in sketch.parts:
        print(f"{part.title}  ({part.module_id})")
        if part.definition is None:
            print("    part definition not found; use --parts")
        for pin in part.pins:
            used = "in use" if pin.used else ""
            print(f"    {pin.ref:<12} {pin.name:<16} {used:<7} {names.get(pin.ref, '')}".rstrip())

    # "x" mode so that names you have already filled in are never overwritten
    if args.write_aliases:
        with open(args.write_aliases, "x", encoding="utf-8") as out:
            for pin in sketch.pins():
                note = " (in use)" if pin.used else ""
                out.write(f"{pin.ref} = {names.get(pin.ref, '')}  # {pin.name}{note}\n")
    if args.write_python:
        with open(args.write_python, "w", encoding="utf-8") as out:
            out.write(python_code(sketch))


if __name__ == "__main__":
    main()
