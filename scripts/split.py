"""Fix the split before any project's files are read: half to design with, half to score on.

This ran once, on 20 projects. kubernetes/ingress-nginx was in the design half and
was taken out afterwards, because its old release tag could not be downloaded.
"""
import hashlib
import json
from pathlib import Path

here = Path(__file__).resolve().parent
names = sorted(json.loads((here / "projects.json").read_text()), key=lambda n: hashlib.sha256(n.encode()).hexdigest())
half = len(names) // 2
(here / "split.json").write_text(json.dumps({"design": sorted(names[:half]), "held_out": sorted(names[half:])}, indent=1) + "\n")
