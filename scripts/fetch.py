"""Download the public files kubemove is built and measured on, one at a time.

Kubernetes' own API description for each release, its deprecation guide, and the
settings files of open projects at an old and a newer release. Only .yaml, .yml
and licence files are kept from each project.
"""
import json
import sys
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
RAW = "https://raw.githubusercontent.com"
RELEASES = range(15, 37)
PROJECTS = json.loads((Path(__file__).parent / "projects.json").read_text())


def get(url):
    request = urllib.request.Request(url, headers={"User-Agent": "research-client/1.0"})
    return urllib.request.urlopen(request, timeout=120)


def save(url, target):
    if target.exists():
        return True
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with get(url) as reply:
            body = reply.read()
    except urllib.error.HTTPError as error:
        print(error.code, url, flush=True)
        if error.code in (403, 429):
            sys.exit("refused, stopping")
        return False
    target.write_bytes(body)
    print("ok", len(body), url, flush=True)
    time.sleep(1)
    return True


def project(name, tag, target):
    if (target / ".done").exists():
        return
    url = f"https://codeload.github.com/{name}/tar.gz/refs/tags/{tag}"
    kept = 0
    try:
        with get(url) as reply, tarfile.open(fileobj=reply, mode="r|gz") as tar:
            for member in tar:
                path = Path(*Path(member.name).parts[1:])
                wanted = path.suffix in (".yaml", ".yml") or str(path).upper().startswith("LICENSE")
                if not member.isfile() or not wanted or member.size > 3_000_000 or ".." in path.parts:
                    continue
                out = target / path
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(tar.extractfile(member).read())
                kept += 1
    except urllib.error.HTTPError as error:
        print(error.code, url, flush=True)
        if error.code in (403, 429):
            sys.exit("refused, stopping")
        return
    (target / ".done").write_text(url)
    print("ok", kept, "files", url, flush=True)
    time.sleep(1)


if __name__ == "__main__":
    save(f"{RAW}/kubernetes/website/main/content/en/docs/reference/using-api/deprecation-guide.md", DATA / "guide.md")
    for minor in RELEASES:
        save(f"{RAW}/kubernetes/kubernetes/release-1.{minor}/api/openapi-spec/swagger.json", DATA / "api" / f"1.{minor}.json")
    for name, (old, new) in PROJECTS.items():
        for side, tag in (("old", old), ("new", new)):
            project(name, tag, DATA / "projects" / name.replace("/", "__") / side)
