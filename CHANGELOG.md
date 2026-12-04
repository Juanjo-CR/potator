# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/); versions follow [SemVer](https://semver.org/).

## [0.1.3] - 2026-12-04

### Fixed
- Fresh installs of 0.1.2 fail on every request: pip pulls opentelemetry-api 1.46, and with FastAPI 0.164 or 0.165 the
  proxy answers each request with `TypeError: get_logger() takes 1 positional argument`. opentelemetry-api 1.46 moved
  `opentelemetry._logs` to `opentelemetry.logs`; FastAPI's telemetry no longer recognises the default logger provider
  and calls it with the old signature. Any FastAPI app is hit, not only Potator. `pyproject.toml` now caps
  `opentelemetry-api<1.46` until FastAPI supports it.

### Added
- `docs/november-benchmarks.md` (English and Spanish): the executor's reasoning effort (low against xhigh), the long
  tasks with 6 bugs (exploratory) and the negative results (code analyzer, P2), each figure with its sample, seeds
  and p value or "no contrast"; and what these data do not show. The README has a short summary of it under "Results".
- README, "What Potator does not do": with llama-swap in front, `tokenizer = "auto"` falls back to the estimate.
- `results/data/november-effort.csv`, `november-long-tasks.csv` and `november-analyzer.csv`: one row per run (per
  task-seed pair in the effort CSV).

### Changed
- `pip install -e ".[dev]"` installs the test tools (same as `.[test]`, which stays).
- Nothing else in the code: the November runs come from the lab harness, not from `potator/agent/`.

## [0.1.2] - 2026-11-30

### Fixed
- `results/agent-gear.md`, `results/agent-gear-early.md` and the README mark the published agent runs that the 0.1.1
  fault also hit in the lab harness: two correction passes each of 27Cs-s2, R3b-planner-s3 and SMASH-PRO 27Cp, three
  passes of round 3, and the rescues that retried HTTP errors. No number was removed. 27Cb's 2.0/65 is not affected.
- The CSVs in `results/data/` have a new column `issue_1` (yes/no) that flags the rows the fault hit.
- The README no longer says that the measured agent results do not change; it says most do not and points to the
  affected runs.

## [0.1.1] - 2026-11-06

### Fixed
- The agent gear kept a tool call cut at the length limit (or with arguments that are not JSON) in the history; with
  llama.cpp every later request then failed with HTTP 500 and the run died. Such a reply is now dropped without running
  it, the executor is told its command was not run, and `run_agent` returns the count as `truncated_calls`; more than
  3 in a row end the run as "abandoned".

## [0.1.0] - first public release

### Added
- A context-pruning proxy for any OpenAI-compatible chat server: recent turns verbatim, old blocks retrieved by
  embeddings (optional reranker) or by exact words (BM25, optionally over character trigrams).
- One TOML config with a table per model role; unknown settings and keys written in the file are refused.
- `potator check [--ping]` and `potator serve`.
- `[memory] style` ("conversation", the measured default, or "story") and `[search] extra_stopwords`.
- The agent gear, `potator.agent` (experimental, unevaluated): plan, script-built step reports, fat-step pruning, loop
  handling with replanning, error folders, checklist, rumination rescue.
- Reports of the experiments in `results/`, their pre-registrations in `docs/preregistrations/`, and the setup in
  `docs/setup.md`.

### Known limits
- Most of the pre-registered bars were not met; see the results table in the README.
- The agent-gear results come from a lab harness that is not in this repository.
