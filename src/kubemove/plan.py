"""Read settings files, decide what a release would refuse, and work out the fix."""
import io
import re
from collections import Counter
from dataclasses import dataclass, field

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from .api import replacement
from .check import check
from .merge import merge
from .moves import Change, apply, line_of


@dataclass
class Item:
    """One object in a file, and the verdict on it."""
    state: str  # "fine", "fixed", "ask", "stuck", "later", "custom" or "unreadable"
    line: int
    kind: str = ""
    name: str = ""
    old: str = ""
    new: str | None = None
    gone: int | None = None
    link: str | None = None
    changes: list = field(default_factory=list)
    leftover: list = field(default_factory=list)
    already: list = field(default_factory=list)
    text: str = ""

    @property
    def refused(self):
        return self.state in ("fixed", "ask", "stuck")


def parser(inset=False):
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.width = 1_000_000
    if inset:  # lists written two spaces in from their key
        yaml.indent(mapping=2, sequence=4, offset=2)
    return yaml


def pieces(text):
    """The documents of a file as (start, end, first line number)."""
    marks = [0] + [m.end() for m in re.finditer(r"^---(?:[ \t][^\n]*)?(?:\r?\n|\Z)", text, re.M)]
    ends = [m.start() for m in re.finditer(r"^---(?:[ \t][^\n]*)?(?:\r?\n|\Z)", text, re.M)] + [len(text)]
    return [(a, b, text.count("\n", 0, a)) for a, b in zip(marks, ends)]


def shift(changes, by):
    for change in changes:
        if change.line is not None:
            change.line += by


def judge(api, obj, minor):
    """Judge one object. Edits it in place when it needs to move."""
    version, kind = str(obj["apiVersion"]), str(obj["kind"])
    meta = obj.get("metadata")
    name = str((meta.get("name") or meta.get("generateName") or "") if isinstance(meta, dict) else "")
    item = Item("fine", line_of(obj) or 1, kind, name, version)
    if not api.known(version, kind):
        item.state = "custom"
        return item
    item.gone, item.link = api.removed(version, kind), api.link(version, kind)
    if api.served(version, kind, minor):
        item.already = check(api, obj, minor)
        if item.gone:
            item.state = "later"
        return item
    if item.gone is None or minor < item.gone:
        item.state, item.gone = "stuck", None
        item.changes = [Change("ask", "apiVersion", f"{version} does not exist yet in 1.{minor}", False, line_of(obj, "apiVersion"))]
        return item
    item.new = replacement(api, version, kind, minor)
    if item.new is None:
        item.state = "stuck"
        item.changes = [Change("ask", "kind", f"{kind} was removed and has no replacement kind", False, line_of(obj, "kind"))]
        return item
    before = {(p.what, p.path) for p in check(api, obj, item.gone - 1)}
    place = line_of(obj, "apiVersion")
    try:
        item.changes = apply(obj, item.new)
    except (KeyError, TypeError, ValueError, AttributeError):
        # YAML merge keys (<<) and very odd shapes cannot be edited in place.
        item.state, item.new = "stuck", None
        item.changes = [Change("ask", "", f"{version} must become another version, but this object is written in a way kubemove cannot edit", False, item.line)]
        return item
    item.changes.insert(0, Change("set", "apiVersion", f"{version} becomes {item.new}", True, place))
    obj["apiVersion"] = item.new
    for problem in check(api, obj, minor):
        (item.already if (problem.what, problem.path) in before else item.leftover).append(problem)
    item.state = "ask" if item.leftover or item.already or any(not c.sure for c in item.changes) else "fixed"
    return item


def objects(root):
    """The object itself, or the objects inside a List."""
    if isinstance(root, dict) and root.get("kind") == "List" and isinstance(root.get("items"), list):
        return [o for o in root["items"] if is_object(o)]
    return [root] if is_object(root) else []


def templated(node):
    """An unquoted {{ value }} is read by YAML as a map used as a key."""
    if isinstance(node, dict):
        return any(not isinstance(k, (str, int, float)) and k is not None or templated(v) for k, v in node.items())
    return isinstance(node, list) and any(templated(v) for v in node)


def is_object(node):
    return isinstance(node, dict) and all(isinstance(node.get(k), str) for k in ("apiVersion", "kind"))


def written(yaml, root):
    stream = io.StringIO()
    yaml.dump(root, stream)
    return stream.getvalue()


def rewrite(part, root):
    """The fixed text of one document, with every untouched line as it was."""
    ending = "\r\n" if "\r\n" in part else "\n"
    close = part.replace("\r\n", "\n")
    close = close if close.endswith("\n") else close + "\n"
    # Write it in the list style that is closest to the file's own.
    original, styles = parser().load(close), []
    for inset in (False, True):
        untouched = written(parser(inset), original)
        shared = Counter(close.splitlines()) & Counter(untouched.splitlines())
        styles.append((-shared.total(), inset, untouched))
    _, inset, untouched = min(styles)
    fixed = written(parser(inset), root)
    merged = merge(close, untouched, fixed)
    try:
        same = parser().load(merged) == parser().load(fixed)
    except YAMLError:
        same = False
    text = merged if same else fixed
    text = text if part.endswith("\n") else text.rstrip("\n")
    return text.replace("\n", ending)


def read(api, text, minor):
    """Judge every object in a file. Returns the items and the fixed text."""
    items, out, last = [], [], 0
    for start, end, offset in pieces(text):
        part = text[start:end]
        out.append(text[last:start])
        last = end
        fixed = part
        try:
            root = parser().load(part)
            if "{{" in part and templated(root):
                raise ValueError("template code")
        except (YAMLError, ValueError, TypeError) as error:
            if re.search(r"^\s*(apiVersion|kind):", part, re.M):
                why = "holds template code such as {{ }}. Render it first, for example with `helm template`" if "{{" in part else "is not valid YAML: " + str(error).split("\n")[0]
                items.append(Item("unreadable", offset + 1, text=why))
            out.append(part)
            continue
        found = [judge(api, obj, minor) for obj in objects(root)]
        if any(item.new for item in found):
            fixed = rewrite(part, root)
        for item in found:
            shift(item.changes, offset)
            item.line += offset
        items += found
        out.append(fixed)
    return items, "".join(out)
