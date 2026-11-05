- 2026-10-07T13:39:18  START commit=2d950a1bb580e01805654a180cc060607acfcfbd run_dir=<lab-repo>/phase2/runs/2026-10-07

> The execution log of the run above, appended after it (translated from Spanish). Removed at publication: operational details of the author's machine (ports, process and script names, service and router configuration files, user ids), each marked […]; everything else is the literal text. "I" is the AI assistant (Claude Code) that wrote it; "the user" is the author.
- 2026-10-07T14:02:25  step A done in 1387s
- 2026-10-07T15:01:40  step B1 done in 3555s
- 2026-10-07T15:38:38  step B2 done in 2218s
- 2026-10-07T16:35:15  step replay done in 3398s
- 2026-10-07T16:35:15  END
- 2026-10-07 (after the END)  REPORT generated with `phase2/analyze.py` (frozen) → `phase2/runs/2026-10-07/INFORME-FASE2.md`.
- DEVIATION 1: `replay_before_recent__batch`, turn 22: the response arrived without `timings` or `finish_reason` (no HTTP error, 81 s total). Cause unknown; it was not relaunched. That condition has 29 measured turns instead of 30; `analyze.py` requires equal length for the Wilcoxon test, so it did not compute the comparison on `before_recent` (computed in the supplement over the 29 common turns).
- POST HOC: `phase2/supplement.py` was written AFTER seeing the results (failure decomposition, diagnosis of M rules, predictions versus results). Exploratory; it does not change any verdict.
- No other deviations: 0 HTTP errors, 0 infrastructure retries, 0 requests with `fallback_reason`, 0 missing proxy logs in A/B1/B2.
- 2026-10-07 (after the report)  At the user's request, `config.toml` now defaults to `memory.position = right_before_last_message` and `budget.recent_policy = batch`. Change made after the experiment: the frozen commit `2d950a1` keeps the values used in Phase 2 (`before_recent`, `turn_by_turn`). Phase 2 was NOT passed (P1: B1 15/21 < 19).
