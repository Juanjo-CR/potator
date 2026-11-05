# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/); versions follow [SemVer](https://semver.org/).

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
