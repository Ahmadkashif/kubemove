# Data and licences

All files were fetched on 2026-12-31 with `scripts/fetch.py`, one at a time, from raw.githubusercontent.com and codeload.github.com.

| Data | Source | Licence, as written there | In this repo |
|---|---|---|---|
| API descriptions, releases 1.15 to 1.36 | https://github.com/kubernetes/kubernetes, `api/openapi-spec/swagger.json` | "Apache License Version 2.0, January 2004" (`LICENSE`) | Yes, shortened: `src/kubemove/api.json.gz` holds kinds, field names, types and required fields, no descriptions |
| Deprecation guide | https://github.com/kubernetes/website, `content/en/docs/reference/using-api/deprecation-guide.md` | "Attribution 4.0 International" (`LICENSE`). By the Kubernetes Authors | No. Removal dates and section names were taken from it, and the rules are written in new words |
| 21 example files | kube-state-metrics v1.9.5, argo-workflows v2.8.0, knative/serving v0.14.0, metrics-server v0.3.6 | "Apache License Version 2.0, January 2004" (each `LICENSE`) | Yes, unchanged, in `examples/`, with the licence text |
| Settings files of 19 projects, old and new release | See `scripts/projects.json` | Apache License 2.0 for 18 of them. traefik/traefik: "The MIT License (MIT)" | No. Only counts, file names, field names and a few short values, in `study/` |

`kubernetes/ingress-nginx` was also chosen, but its old release tag returned 404, so it was left out.

The MIT licence in `LICENSE` covers the code only, not the files in `examples/` or `api.json.gz`.
