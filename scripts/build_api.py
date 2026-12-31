"""Shrink the downloaded API descriptions into src/kubemove/api.json.gz.

Keeps, for each release, which kinds are served and which fields they have.
Drops all descriptions. The deprecation guide decides the release a kind goes
away in, because the 1.16 to 1.21 files still list kinds that were switched off.
"""
import gzip
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEAF = {"string": "s", "integer": "i", "number": "n", "boolean": "b"}
SKIP = ("List", "Options")


def shape(node):
    if "$ref" in node:
        return "@" + node["$ref"].split("/")[-1]
    kind = node.get("type")
    if node.get("format") == "int-or-string":
        return "is"
    if kind == "array":
        return ["a", shape(node["items"])]
    if kind == "object" and isinstance(node.get("additionalProperties"), dict):
        return ["m", shape(node["additionalProperties"])]
    return LEAF.get(kind, "x")


def definition(name, node):
    if name.endswith("api.resource.Quantity"):
        return "q"
    if "properties" in node:
        fields = {key: shape(value) for key, value in sorted(node["properties"].items())}
        return [fields, sorted(node.get("required", []))]
    return shape(node)


def guide_removals(text):
    """{(group/version, kind): minor} from the headings and bold versions of the guide."""
    gone, minor, title = {}, None, None
    for block in re.split(r"\n(?=#{3,4} )", text):
        head = re.match(r"### v1\.(\d+)", block)
        if head:
            minor = int(head[1])
        if not block.startswith("#### ") or minor is None:
            continue
        flat = " ".join(block.split())
        sentence = re.match(r"#### .*?\{#(\S+)\} (.*?no longer served as of v1\.\d+)", flat)
        anchor, body = sentence[1], sentence[2]
        versions = [v for v in re.findall(r"\*\*([\w./-]+)\*\*", body) if "/" in v]
        kinds = re.findall(r"\b(?:[A-Z][a-z]+){1,}[A-Za-z]*\b", body.replace("API", " ").replace("The ", " "))
        kinds = [k for k in kinds + re.findall(r"\bCSI\w+|\bAPIService\b", body)]
        for version in versions:
            for kind in kinds:
                gone[version, kind] = (minor, anchor)
    return gone


def main():
    guide = guide_removals((ROOT / "data/guide.md").read_text())
    shapes, index, releases, serves = [], {}, {}, {}
    for path in sorted((ROOT / "data/api").glob("1.*.json"), key=lambda p: int(p.stem[2:])):
        minor, spec = int(path.stem[2:]), json.loads(path.read_text())
        served = set()
        for operations in spec["paths"].values():
            for operation in operations.values():
                if isinstance(operation, dict) and "x-kubernetes-group-version-kind" in operation:
                    g = operation["x-kubernetes-group-version-kind"]
                    served.add((g["group"], g["version"], g["kind"]))
        types = {}
        for name, node in spec["definitions"].items():
            packed = json.dumps(definition(name, node), sort_keys=True)
            types[name] = index.setdefault(packed, len(shapes))
            if types[name] == len(shapes):
                shapes.append(json.loads(packed))
            for g in node.get("x-kubernetes-group-version-kind", []):
                key = (g["group"], g["version"], g["kind"])
                if key in served and not g["kind"].endswith(SKIP) and len(node["x-kubernetes-group-version-kind"]) == 1:
                    label = "/".join(filter(None, key[:2])) + " " + key[2]
                    serves.setdefault(label, {})[minor] = name
        releases[minor] = types
    kinds, last = {}, max(releases)
    for label, by_minor in sorted(serves.items()):
        version, kind = label.split(" ")
        first, after = min(by_minor), max(by_minor) + 1
        stated = guide.get((version, kind))
        if after > last and not stated:
            after = None
        if stated and after != stated[0]:
            print("guide says", stated[0], "files say", after, label)
        kinds[label] = [first, stated[0] if stated else after, stated[1] if stated else None, by_minor[max(by_minor)]]
    for (version, kind), stated in sorted(guide.items()):
        if f"{version} {kind}" not in kinds:
            print("in the guide only:", version, kind, stated)
    # Store each release as the difference from the one before it.
    steps, before = {}, {}
    for minor in sorted(releases):
        now = releases[minor]
        steps[minor] = [{k: v for k, v in now.items() if before.get(k) != v}, sorted(set(before) - set(now))]
        before = now
    body = json.dumps({"shapes": shapes, "steps": steps, "kinds": kinds}, separators=(",", ":"), sort_keys=True)
    out = ROOT / "src/kubemove/api.json.gz"
    out.write_bytes(gzip.compress(body.encode(), 9, mtime=0))
    print(len(kinds), "kinds,", len(shapes), "shapes,", out.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
