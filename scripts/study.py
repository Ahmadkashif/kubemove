"""Score kubemove on real settings files.

    uv run python scripts/study.py design      # the projects used while building
    uv run python scripts/study.py held_out    # the projects set aside, scored once

Two questions, each answered by something other than kubemove:
1. Would the target release accept the result? Checked with the jsonschema library
   against Kubernetes' own file, made strict about unknown fields.
2. Does the result match what the project's own people wrote later, at the fields
   that had to change?
"""
import copy
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from jsonschema import Draft4Validator, RefResolver

from kubemove.api import load, replacement
from kubemove.plan import is_object, judge, objects, parser, pieces, templated

ROOT = Path(__file__).resolve().parent.parent
TARGET = 32


def strict_spec(minor):
    spec = json.loads((ROOT / f"data/api/1.{minor}.json").read_text())
    kinds = {}
    for name, node in spec["definitions"].items():
        if "properties" in node:
            node.setdefault("additionalProperties", False)
        if node.get("format") == "int-or-string" or name.endswith("resource.Quantity"):
            node["type"] = ["string", "number"]
        for g in node.get("x-kubernetes-group-version-kind", []):
            kinds["/".join(filter(None, (g["group"], g["version"]))), g["kind"]] = name
    return spec, kinds


def plain(node):
    """Drop empty values, as the server does, and turn YAML types into plain ones."""
    if isinstance(node, dict):
        return {str(k): plain(v) for k, v in node.items() if v is not None}
    if isinstance(node, list):
        return [plain(v) for v in node]
    if isinstance(node, bool) or node is None:
        return node
    if isinstance(node, int):
        return int(node)
    if isinstance(node, float):
        return float(node)
    return str(node)


class Judge:
    def __init__(self, minor):
        self.spec, self.kinds = strict_spec(minor)
        self.resolver = RefResolver("", self.spec)

    def errors(self, obj):
        name = self.kinds.get((str(obj["apiVersion"]), obj["kind"]))
        if not name:
            return ["no such kind"]
        rule = {"$ref": f"#/definitions/{name}"}
        return [e.message[:150] for e in Draft4Validator(rule, resolver=self.resolver).iter_errors(plain(obj))]


def drop_unknown(api, obj, minor):
    """Stronger simple fix: new version line, then delete whatever is refused. Returns how many settings went."""
    from kubemove.check import check
    lost = 0
    for problem in sorted(check(api, obj, minor), key=lambda p: p.path, reverse=True):
        if problem.what == "unknown":
            node, steps = obj, re.findall(r"[^.\[\]]+|\[\d+\]", problem.path)
            for step in steps[:-1]:
                node = node[int(step[1:-1])] if step.startswith("[") else node[step]
            lost += leaves(node.pop(steps[-1]))
    return lost


def leaves(node):
    if isinstance(node, dict):
        return sum(map(leaves, node.values()))
    if isinstance(node, list):
        return sum(map(leaves, node))
    return 1


def load_all(folder):
    for path in sorted(folder.rglob("*.y*ml")):
        try:
            text = path.read_text()
        except UnicodeDecodeError:
            continue
        for start, end, offset in pieces(text):
            try:
                root = parser().load(text[start:end])
                if "{{" in text[start:end] and templated(root):
                    continue
            except Exception:
                continue
            for obj in objects(root):
                yield str(path.relative_to(folder)), offset, obj


def name_of(obj):
    return str((obj.get("metadata") or {}).get("name"))


def flat(node, path=""):
    if isinstance(node, dict) and node:
        for key, value in node.items():
            yield from flat(value, f"{path}.{key}")
    elif isinstance(node, list) and node:
        for number, value in enumerate(node):
            yield from flat(value, f"{path}[{number}]")
    else:
        yield path, node


def by_name(obj):
    """Give list entries their own name or path, so that reordering does not matter."""
    if isinstance(obj, dict):
        return {k: by_name(v) for k, v in obj.items()}
    if isinstance(obj, list):
        out = {}
        for number, item in enumerate(obj):
            label = item.get("name") or item.get("host") or item.get("path") if isinstance(item, dict) else None
            label = f"<{label}>" if isinstance(label, str) else f"<{number}>"
            out[label if label not in out else f"<{number}>"] = by_name(item)
        return out
    return obj


def part_of(key):
    """The list entry a field sits in, such as `.spec.rules.<host>.http.paths.</tea>`."""
    end = key.rfind(">.")
    return key[:end + 1] if end > 0 else None


def main(half):
    api, referee = load(), Judge(TARGET)
    count, kinds, agree, unlike, absent = Counter(), defaultdict(Counter), Counter(), [], []
    projects = json.loads((ROOT / "scripts/split.json").read_text())[half]
    used, misses, seen, groups = Counter(), [], set(), defaultdict(Counter)
    for project in projects:
        folder = ROOT / "data/projects" / project.replace("/", "__")
        later = defaultdict(list)
        for path, _, obj in load_all(folder / "new"):
            later[obj["kind"], name_of(obj)].append((path, obj))
        for path, _, obj in load_all(folder / "old"):
            version, kind = str(obj["apiVersion"]), obj["kind"]
            if not api.known(version, kind) or api.served(version, kind, TARGET):
                continue
            body = json.dumps(plain(obj), sort_keys=True)
            if body in seen:  # projects ship the same object in several bundles
                count["repeats left out"] += 1
                continue
            seen.add(body)
            new = replacement(api, version, kind, TARGET)
            if not new:
                count["kinds with no successor"] += 1
                continue
            used[project] += 1
            count["objects"] += 1
            whole = not referee_old(version, kind, obj, api)
            # Kubernetes' own repo holds one machine-made object per kind with every field filled in.
            group = "machine-made" if "/api/testdata/" in path else "written by people"
            count["whole before the move"] += whole
            line = copy.deepcopy(obj)
            line["apiVersion"] = new
            dropped = copy.deepcopy(line)
            lost = drop_unknown(api, dropped, TARGET)
            moved = copy.deepcopy(obj)
            item = judge(api, moved, TARGET)
            scores = {"version line": not referee.errors(line), "version line, refused fields deleted": not referee.errors(dropped),
                      "kubemove": not referee.errors(moved)}
            count["settings deleted by the second fix"] += lost
            kinds[kind]["objects"] += 1
            for name, good in scores.items():
                if whole:
                    count[f"accepted: {name}"] += good
                    groups[group][f"accepted: {name}"] += good
                    kinds[kind][name] += good
            if whole:
                kinds[kind]["whole"] += 1
                groups[group]["whole before the move"] += 1
                groups[group]["asked a person"] += item.state == "ask"
                groups[group]["accepted without asking"] += scores["kubemove"] and item.state == "fixed"
                count["asked a person"] += item.state == "ask"
                count["accepted without asking"] += scores["kubemove"] and item.state == "fixed"
                count["said fixed but refused"] += item.state == "fixed" and not scores["kubemove"]
                if not scores["kubemove"]:
                    misses.append([project, path, kind, name_of(obj), referee.errors(moved)[:2]])
            match = [o for p, o in later[kind, name_of(obj)] if o["apiVersion"] == new]
            same_path = [o for p, o in later[kind, name_of(obj)] if o["apiVersion"] == new and p == path]
            match = same_path or match
            if not match:
                continue
            count["also in the newer release"] += 1
            was, now = dict(flat(by_name(line))), dict(flat(by_name(moved)))
            theirs = [dict(flat(by_name(o))) for o in match]
            # What is inside a custom kind's schema is only carried along, so it is left out.
            touched = [k for k in now if k not in was and "openAPIV3Schema." not in k]
            for key in touched:
                if any(plain(t.get(key)) == plain(now[key]) for t in theirs if key in t):
                    agree["same"] += 1
                elif any(key in t for t in theirs):
                    agree["different value"] += 1
                    unlike.append([project, kind, name_of(obj), key, str(now[key])[:60], str([t[key] for t in theirs if key in t][0])[:60]])
                elif any(part_of(key) is None or any(k.startswith(part_of(key)) for k in t) for t in theirs):
                    agree["field gone, though its part of the file is still there"] += 1
                    absent.append([project, kind, name_of(obj), key])
                else:
                    agree["whole part gone"] += 1
    print(json.dumps({"projects": used, "counts": count, "kinds": kinds}, indent=1))
    print("against the project's own later edit:")
    for key, value in agree.most_common(25):
        print(value, key)
    for row in misses[:25] + unlike[:12] + absent[:12]:
        print(row)
    (ROOT / "study").mkdir(exist_ok=True)
    (ROOT / f"study/{half}.json").write_text(json.dumps({
        "target": f"1.{TARGET}", "projects": used, "counts": count, "groups": groups, "kinds": kinds,
        "against later edits": {k: v for k, v in agree.items() if not k.startswith(" ")}, "refused": misses,
        "different values": unlike, "fields gone": absent}, indent=1) + "\n")


OLD = {}


def referee_old(version, kind, obj, api):
    """Problems the object already had in the last release that served its version."""
    minor = api.removed(version, kind) - 1
    if minor not in OLD:
        OLD[minor] = Judge(minor)
    return OLD[minor].errors(obj)


if __name__ == "__main__":
    main(sys.argv[1])
