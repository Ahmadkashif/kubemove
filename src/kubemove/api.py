"""What each Kubernetes release accepts: kinds, fields and required fields."""
import gzip
import json
from functools import lru_cache
from importlib.resources import files

GUIDE = "https://kubernetes.io/docs/reference/using-api/deprecation-guide/"


class Api:
    def __init__(self, raw):
        self.shapes, self.kinds = raw["shapes"], raw["kinds"]
        self.releases, types = {}, {}
        for minor, (changed, gone) in sorted(((int(k), v) for k, v in raw["steps"].items())):
            types = {k: v for k, v in types.items() if k not in set(gone)} | changed
            self.releases[minor] = types
        self.first, self.last = min(self.releases), max(self.releases)

    def known(self, version, kind):
        return f"{version} {kind}" in self.kinds

    def removed(self, version, kind):
        """The minor release that stopped serving this, or None."""
        return self.kinds[f"{version} {kind}"][1]

    def served(self, version, kind, minor):
        entry = self.kinds.get(f"{version} {kind}")
        return bool(entry) and entry[0] <= minor and (entry[1] is None or minor < entry[1])

    def link(self, version, kind):
        entry = self.kinds.get(f"{version} {kind}")
        return f"{GUIDE}#{entry[2]}" if entry and entry[2] else None

    def shape(self, name, minor):
        types = self.releases[minor]
        return self.shapes[types[name]] if name in types else "x"

    def root(self, version, kind, minor):
        """The type name of a kind and the nearest release that describes it."""
        first, gone, _, name = self.kinds[f"{version} {kind}"]
        last = min(minor, self.last if gone is None else gone - 1)
        return name, max(first, last)


@lru_cache(maxsize=1)
def load():
    return Api(json.loads(gzip.decompress(files("kubemove").joinpath("api.json.gz").read_bytes())))


def rank(version):
    """Sort key for the last part of an apiVersion: stable, then beta, then alpha."""
    name = version.split("/")[-1]
    stage = 0 if "alpha" in name else 1 if "beta" in name else 2
    digits = [int(d) for d in "".join(c if c.isdigit() else " " for c in name).split()]
    return stage, digits


def replacement(api, version, kind, minor):
    """The version to move to in a release, or None when the kind has no successor."""
    group = version.rpartition("/")[0]
    if group == "extensions":
        group = {"Ingress": "networking.k8s.io", "NetworkPolicy": "networking.k8s.io",
                 "PodSecurityPolicy": "policy"}.get(kind, "apps")
    major = rank(version)[1][0]
    choices = []
    for label in api.kinds:
        other, name = label.split(" ")
        if name == kind and other.rpartition("/")[0] == group and api.served(other, kind, minor):
            if rank(other)[1][0] >= major:
                choices.append(other)
    return max(choices, key=rank, default=None)
