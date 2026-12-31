# kubemove

When a company upgrades Kubernetes, the system that runs its servers, some old settings files are refused. Tools that find those files exist; kubemove also works out which fields to rename, move, add or remove, and rewrites the file without touching the other lines.

It uses fixed rules. No model is used, and it never contacts a cluster.

![The demo page: a slider for the upgrade, and the exact changes for one file](demo/screenshot.png)

## Quick start

```sh
uv run kubemove demo                              # offline, writes demo/index.html
uv run kubemove check my-settings/ --to 1.32      # what will be refused, and why
uv run kubemove fix my-settings/ --to 1.32        # show the rewrite
uv run kubemove fix my-settings/ --to 1.32 --write
```

```
REFUSED      ingress.yaml:1  Ingress example-ingress
    extensions/v1beta1 went away in 1.22
    set        line 1: apiVersion extensions/v1beta1 becomes networking.k8s.io/v1
    rename     line 13: spec.rules[0].http.paths[0].backend.serviceName becomes service.name
    rename     line 14: spec.rules[0].http.paths[0].backend.servicePort becomes service.port.number
    add        line 11: spec.rules[0].http.paths[0].pathType is now required. ImplementationSpecific keeps the old behaviour
```

The exit code is 1 when something is refused or cannot be read, 0 when nothing is, and 2 on an error. `--json` prints everything.

## How it works

1. **Look up.** Kubernetes publishes a full description of every release. Those for 1.15 to 1.36 are packed into 43 KB inside the tool: which kinds exist, their fields, and which are required.
2. **Move.** The field moves follow the [official deprecation guide](https://kubernetes.io/docs/reference/using-api/deprecation-guide/), read on 2026-12-31.
3. **Check again.** The result is compared with the newer release, field by field. Anything left over is marked **YOU DECIDE** and is never called fixed.
4. **Warn about quiet changes.** Some files are accepted but then act differently, because a default changed. Those are listed too.
5. **Put it back.** Only the changed lines go into your file. Comments and odd spacing stay in place in most files.

## Measured results

The test files are real ones from 19 open projects, taken as they were around 2020 and moved to 1.32. Nine projects were used while building. Ten were set aside by a hash of their names and scored after the rules were frozen (`study/rules.sha256`). The referee is a separate library, jsonschema, reading Kubernetes' own file for 1.32.

Files people wrote, from the ten set-aside projects. 229 objects were refused by 1.32 and valid before:

| | Accepted by 1.32 |
|---|---|
| **kubemove** | **228** |
| Change the version line, then delete every refused field | 141 |
| Change only the version line | 38 |

- kubemove rewrote 218 on its own and asked a person about 11. It never called an object fixed that the referee then refused.
- The one it could not finish needs a `signerName`, which only its owner knows.
- Deleting refused fields gets files accepted by throwing settings away.

**A second set went badly, on paper.** Kubernetes' own repo also holds 113 machine-made objects with every possible field filled in. kubemove got 0 of them accepted and asked about all 113, because they fill in fields such as `clusterName` that no longer exist anywhere. Deleting the refused fields gets 103 accepted. kubemove does not delete a setting that it has no rule for. With both sets together the score is 228 of 342, against 244 for deleting. I split the two sets after seeing this result.

**Did the projects do the same?** 167 objects were still there in a later release of the same project, with the version that kubemove chose. Of the fields that kubemove had moved or added:

| | Fields |
|---|---|
| Same value in the project's own later file | 449 |
| Different value | 14 |
| Field missing, though its part of the file is still there | 35 |
| That whole part of the file is gone | 89 |

Many of the missing and different ones are `pathType`. kubemove writes `ImplementationSpecific`, which the guide says matches the old behaviour. Most projects used while building had picked `Prefix` instead.

## Limits

- "Accepted" means that the fields fit the published description. Kubernetes applies more rules than that description holds, so try the result on a test cluster with `kubectl apply --dry-run=server`.
- Kubernetes has its own `kubectl convert` plugin. I did not run it, so I can't say which of the two is better.
- Helm templates (`{{ }}`) can't be read. Render them first. The tool says so for each one.
- `sideEffects: None` on webhooks is a guess and is always marked for you to check.
- In about one in seven rewritten objects from the set-aside projects (82 of 537, repeats included) the spacing was too mixed to keep, and the whole object is written in a standard layout. The content is the same.
- It does not look at permissions. A role that names the old group `extensions` may need `networking.k8s.io` too.
- Early versions (alpha and beta) can be switched off in a cluster even when a release has them.
- A file of 370 KB takes about ten seconds.

## Reproduce

```sh
python scripts/fetch.py                      # about 15 minutes, one file at a time
uv run python scripts/build_api.py           # packs the API descriptions
uv run python scripts/study.py held_out      # about two minutes
uv run pytest
```

Sources and licences: [DATA_LICENSES.md](DATA_LICENSES.md). The code is MIT.
