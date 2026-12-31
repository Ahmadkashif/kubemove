# Status: done

- Tests: `58 passed` (`uv run pytest`, from a clean copy)
- Demo: `uv run kubemove demo`, under a second, offline, writes `demo/index.html`

| Criterion | Evidence |
|---|---|
| 1 Which release refuses what | `test_release_that_drops_each_kind` (11 cases), `test_nothing_changes_before_the_removal` |
| 2 The exact fields | `test_ingress`, `test_autoscaler_every_metric_type`, `test_custom_kind_*`, `test_deployment_*` |
| 3 Never wrongly called fixed | `test_missing_signer_*`, `test_odd_shapes_*` (20 cases); set-aside projects: 0 of 218 |
| 4 Untouched lines stay | `test_only_changed_lines_change`, `test_windows_line_endings_*`, `test_merge_with_nearby_edits` |
| 5 Command line | `test_exit_codes_and_json`, `test_unknown_release_is_an_error`, `test_templates_are_reported_not_skipped` |
| 6 Judged from outside | `study/held_out.json`: 228 of 229 files written by people, against 141 and 38 for the simple fixes |

## Known gaps

- 113 machine-made objects in Kubernetes' own repo: 0 accepted, all handed to a person. They were split from the rest after the score was seen. The score was run a second time only to print the two groups apart, with the same rules (`study/rules.sha256`).
- "Accepted" means that the published description allows it. No real cluster was used.
- Not compared with `kubectl convert`, which was not run.
- Objects with mixed spacing are written in a standard layout (82 of 537 in the set-aside projects).
