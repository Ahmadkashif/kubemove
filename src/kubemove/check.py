"""Compare one object with what a release accepts, field by field."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Problem:
    what: str  # "unknown", "missing" or "type"
    path: str
    text: str


NAMES = {"s": "text", "i": "a whole number", "n": "a number", "b": "true or false",
         "is": "a number or text", "q": "a quantity such as 500m"}


def fits(value, leaf):
    flag, number = isinstance(value, bool), isinstance(value, (int, float))
    if leaf == "s":
        return not flag and not number and not isinstance(value, (dict, list))
    if leaf == "b":
        return flag
    if leaf == "i":
        return not flag and number and float(value).is_integer()
    if leaf == "n":
        return not flag and number
    if leaf in ("is", "q"):
        return not flag and (number or isinstance(value, str))
    return True


def walk(api, minor, shape, value, path, out):
    if value is None:
        return
    if isinstance(shape, str) and shape.startswith("@"):
        shape = api.shape(shape[1:], minor)
    if isinstance(shape, str):
        if not fits(value, shape):
            out.append(Problem("type", path, f"must be {NAMES[shape]}"))
        return
    if shape[0] == "a":
        if not isinstance(value, list):
            out.append(Problem("type", path, "must be a list"))
            return
        for number, item in enumerate(value):
            walk(api, minor, shape[1], item, f"{path}[{number}]", out)
        return
    if not isinstance(value, dict):
        out.append(Problem("type", path, "must hold named fields"))
        return
    if shape[0] == "m":
        for key, item in value.items():
            walk(api, minor, shape[1], item, f"{path}.{key}", out)
        return
    fields, required = shape
    for key, item in value.items():
        if key in fields:
            walk(api, minor, fields[key], item, f"{path}.{key}".lstrip("."), out)
        else:
            out.append(Problem("unknown", f"{path}.{key}".lstrip("."), "is not a field here"))
    for key in required:
        if value.get(key) is None:
            out.append(Problem("missing", f"{path}.{key}".lstrip("."), "is required"))


def check(api, obj, minor):
    """Every field that release `minor` would refuse in this object."""
    out = []
    name, minor = api.root(obj["apiVersion"], obj["kind"], minor)
    walk(api, minor, "@" + name, obj, "", out)
    return out
