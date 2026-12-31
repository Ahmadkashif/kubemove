"""Command line: check, fix and demo."""
import argparse
import difflib
import json
import sys
from dataclasses import asdict
from pathlib import Path

from .api import load
from .plan import read

LABEL = {"fixed": "REFUSED", "ask": "REFUSED", "stuck": "REFUSED", "later": "later", "unreadable": "CANNOT READ", "fine": "ok", "custom": "not checked"}
SIGN = {"rename": "rename", "move": "move", "remove": "remove", "add": "add", "set": "set", "ask": "YOU DECIDE", "quiet": "now acts differently"}


def release(text):
    parts = text.lstrip("v").split(".")
    if len(parts) < 2 or parts[0] != "1" or not parts[1].isdigit():
        raise argparse.ArgumentTypeError("write a release as 1.32")
    minor, api = int(parts[1]), load()
    if not api.first < minor <= api.last:
        raise argparse.ArgumentTypeError(f"known releases are 1.{api.first + 1} to 1.{api.last}")
    return minor


def find(paths):
    for name in paths:
        path = Path(name)
        if path.is_dir():
            yield from sorted(p for p in path.rglob("*") if p.suffix in (".yaml", ".yml") and p.is_file())
        else:
            yield path


def show(path, items, minor, everything):
    for item in items:
        plain = item.state in ("fine", "custom") or (item.state == "later" and not item.already)
        if plain and not everything and item.state != "later":
            continue
        head = f"{LABEL[item.state]:<12} {path}:{item.line}  {item.kind} {item.name}".rstrip()
        print(head)
        if item.state == "unreadable":
            print(f"    {item.text}")
        if item.state == "later":
            print(f"    works in 1.{minor}, but {item.old} goes away in 1.{item.gone}")
        elif item.gone:
            print(f"    {item.old} went away in 1.{item.gone}")
        for change in item.changes:
            where = f"line {change.line}: " if change.line else ""
            print(f"    {SIGN[change.action]:<10} {where}{change.path} {change.text}".rstrip())
        for problem in item.leftover:
            print(f"    YOU DECIDE {problem.path} {problem.text}")
        for problem in item.already:
            print(f"    also wrong {problem.path} {problem.text}")
        if item.link and item.state != "later":
            print(f"    {item.link}")


def run(args):
    api, results, bad = load(), [], 0
    for path in find(args.paths):
        try:
            text = path.read_bytes().decode()
        except (OSError, UnicodeDecodeError) as error:
            print(f"kubemove: cannot read {path}: {error}", file=sys.stderr)
            bad += 1
            continue
        items, fixed = read(api, text, args.to)
        results.append((path, text, items, fixed))
    everyone = [item for _, _, items, _ in results for item in items]
    if args.command == "fix":
        for path, text, items, fixed in results:
            if fixed == text:
                continue
            if args.write:
                path.write_bytes(fixed.encode())
                print(f"wrote {path}")
            else:
                sys.stdout.writelines(difflib.unified_diff(text.splitlines(True), fixed.splitlines(True), str(path), f"{path} for 1.{args.to}"))
        for path, _, items, _ in results:
            for item in items:
                asks = [f"{c.path} {c.text}" for c in item.changes if not c.sure] + [f"{p.path} {p.text}" for p in item.leftover]
                for ask in asks:
                    print(f"YOU DECIDE {path}:{item.line} {item.kind} {item.name}: {ask}", file=sys.stderr)
                if item.state == "unreadable":
                    print(f"CANNOT READ {path}:{item.line}: {item.text}", file=sys.stderr)
    elif args.json:
        print(json.dumps([{"file": str(path), "objects": [asdict(i) | {"refused": i.refused} for i in items]} for path, _, items, _ in results], indent=1, default=str))
    else:
        for path, _, items, _ in results:
            show(path, items, args.to, args.all)
        refused = [i for i in everyone if i.refused]
        ready = sum(i.state == "fixed" for i in refused)
        hidden = sum(i.state == "unreadable" for i in everyone)
        custom = sum(i.state == "custom" for i in everyone)
        print(f"{len(everyone)} objects. 1.{args.to} refuses {len(refused)}: {ready} can be rewritten, {len(refused) - ready} need a decision."
              + (f" {hidden} could not be read." if hidden else "") + (f" {custom} are custom kinds and were not checked." if custom else ""))
    if bad:
        return 2
    return int(any(i.refused or i.state == "unreadable" for i in everyone))


def main(argv=None):
    top = argparse.ArgumentParser(prog="kubemove", description="Find the Kubernetes settings a newer version will refuse, and what to change.")
    commands = top.add_subparsers(dest="command", required=True)
    for name, about in (("check", "list what will be refused and why"), ("fix", "show the rewritten files, or write them")):
        one = commands.add_parser(name, help=about)
        one.add_argument("paths", nargs="+", help="files or folders")
        one.add_argument("--to", type=release, required=True, metavar="1.32", help="the version you are moving to")
        if name == "fix":
            one.add_argument("--write", action="store_true", help="change the files in place")
        else:
            one.add_argument("--json", action="store_true")
            one.add_argument("--all", action="store_true", help="also list objects that are fine")
    demo = commands.add_parser("demo", help="run on the example files and write demo/index.html")
    demo.add_argument("--out", default="demo/index.html")
    args = top.parse_args(argv)
    if args.command == "demo":
        from .page import demo as build
        return build(Path(args.out))
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
