# PRE-REGISTRATION — Final exam, 200 sealed questions

> Original: 2026-10-05, 13:11 CEST (translated from Spanish; in the lab repository the file was first committed on 2026-10-06, together with the results, so git does not prove the time). Removed at publication: operational details of the author's machine (ports, process and script names, service and router configuration files, user ids), each marked […]; everything else is the literal text. "I" is the AI assistant (Claude Code) that wrote it; "the user" is the author.

**Registration date and time**: Monday, October 5, 2026, 13:11 CEST.

This document is written **before generating anything** for the 3 new arms (N5, BLOQ, R16). Nothing below changes after this time. The 200 questions are the 240 of the September study minus the 40 in `seleccion-40-seed42.json` (`seleccion-200-seed42.json`, 200 question_id). They have not been used until today to design anything in Potator or in these tests.

## Check of the already existing full/oracle runs (no generation)

**[MEASURED]** They exist in `resultados/lme-lote200-progreso.jsonl` (400 rows = 200 full + 200 oracle) and are judged in `resultados/lme-lote200-juez-20261003.json` (400 results, `parado_por_coste: false`, all 400 judged).

- **max_tokens used**: 3000 (confirmed by the exact cap of `tokens_completion` in the truncated ones).
- **Truncated**: 19 in total — 17 in `completo`, 2 in `oráculo` (`37f165cf` and `5809eb10`; `37f165cf` is truncated in BOTH versions).
- **Retries at 8000 saved for these 19**: they do **NOT** exist. There is no retry file for the 200 batch.

**Decision** (this is not an incomplete design, it is an additional step required by today's deliverable, which asks for "truncated=failure" AND "after retry" for the 5 arms): the retries at 8000 are generated now, as part of this task, **only for those 19** full/oracle rows, with the same criterion as in all previous tasks (retry saved separately, without touching the original result at 3000). Nothing else from full/oracle is repeated.

## Frozen design (new arms)

History → pieces per turn (paragraphs if >~400 tokens, header with date + speaker) → embeddings […] → top-50 by similarity → Qwen3-Reranker-0.6B (temporary process, […] batch/ubatch 2048) → sessions ordered by their best piece → the best 5, whole. Dates and `question_date` from the **S** file (not the oracle). Template identical to the oracle. Reader `rapido-128k`, temperature 0, seed 42, `max_tokens=3000`; truncated → one retry at 8000, saved separately.

- **N5** (primary): the 5 sessions in chronological order.
- **BLOQ** (secondary): Block A (reranker score ≥0.5) / Block B (the rest), same labeling as the previous micro-test ("Fragment n · date · high/doubtful relevance"), an empty block is omitted.
- **R16** (dumb rival): the latest (most recent) sessions up to 16,000 tokens, no retrieval.

Decoupled execution […], resumable, with a log. No parameter is adjusted in view of partial results.

## Criteria and predictions (frozen, not touched after seeing results)

- **Juanjo's target**: N5 ≥ 88% (DeepSeek, truncated = failure).
- **Claude's prediction**: N5 between 80% and 83%; above full; far above R16; below the oracle; BLOQ equal to N5 ±3 percentage points.
