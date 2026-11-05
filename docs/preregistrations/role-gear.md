# PRE-REGISTRATION — Role gear (reader, no reranker)

> Original: 2026-10-08, frozen in lab commit 8fd0cc5 at 19:50, 6 s before the run started (translated from Spanish). Removed at publication: operational details of the author's machine (ports, process and script names, service and router configuration files, user ids), each marked […]; everything else is the literal text. "I" is the AI assistant (Claude Code) that wrote it; "the user" is the author.

Written on 2026-10-08 **before** measuring anything. Labels: **[MEASURED]** prior data; **[JUDGMENT]** my prediction. Runner: `phase2/run_reader_arms.py`; report: `phase2/analyze_reader_arms.py`. Frozen with the commit that contains this file; the hash is recorded in `registro.md` in the results directory.

## Question
Can the Phase 2 bar (**≥ 19/21 facts**) be reached by changing only the reader and removing the reranker?

## Design
- **Phase 2 proxy, 32,000 window** (`total_window=32000`, output reserve 3,000, blocks of 2,500 tokens, 5 blocks), **no reranker** (`reranker.enabled=false`, new option): the 5 blocks are chosen by the cosine similarity of their best piece to the query (all pieces prior to the recent window, not just the top 50).
- **Memory right before the last message** (current default) and `turn_by_turn` recents policy (the one used in the Phase 2 hit tests). This combination was chosen so that the recent window (15,084 tokens) is the same as in Phase 2: with `batch` it would be half that and three final facts would depend on retrieval. The comparison point is **B2 of Phase 2** (15/21), which differs only in reranker and reader.
- **Arms** (single process, same order R0 → R1 → R2):
  - **R0** `rapido` as is.
  - **R1** `rapido` with `chat_template_kwargs: {"enable_thinking": false}` in every request. Checked beforehand [MEASURED]: with a question unrelated to the experiment, without reasoning it answers in 14 tokens; with the normal configuration it exhausts 600 tokens reasoning without answering.
  - **R2** `denso-38` (Qwen3.8-27B dense; […] it carries `reasoning_effort=medium`, `preserve_thinking=false`).
- **Questions**: the same 23 fact questions (21 are reported; #12 and #22 are defective, excluded) and the **S rules** (rules block in the `system`; 18 turns + 2 controls) from Phase 2. Template, correctors and removal of the "DM:" label are the same as in Phase 2 (`phase2/common.py`).
- **Sampling**: temperature 0, seed 42, `max_tokens=3000`. No retries at 8,000 in this test.
- **Invalid** (`finish_reason=length`): count as a failure; reported as "truncated".
- Each arm uses its own store (indexed again); the first request of each conversation carries the indexing and is reported separately.

## Measures
Fact hits by zone (invalid = failure) and over valid ones; truncated; S rules (18) and controls (2); **time to first word** and **total time per turn** (client clock, `stream=true`); diagnosis of whether the scene was in memory or in the recents.

## Criterion
For each arm: **pass if it scores ≥ 19/21**. No test statistics (n = 21, a single run).

## Predictions [JUDGMENT]
- **R0: 15/21** (13–17). Removing the reranker changes retrieval little (in the ranking of the 15 facts outside the recents, embeddings alone put the correct block in the top 5 in 13/15, the same as the reranker [MEASURED]) and the reasoning still exhausts tokens.
- **R1: 18/21** (16–20). Without reasoning, the truncations caused by reasoning disappear; the remaining failures are retrieval failures.
- **R2: 17/21** (14–20), with a lot of uncertainty: different reader, with medium reasoning.
- **S rules: 18/18 and 2/2 in all three** (the `system` contains only the rules).
- **Time to first word**: R0 ≈ R1 ≈ 11–12 s (Phase 2 B2: 13.6 s, minus ~2.4 s of reranker); R2 slower (prefill of a dense model, ≈ 20–30 s). **Total per turn**: R1 ≈ 15–20 s; R0 ≈ 40–60 s; R2 ≈ 90–150 s (generation at ~22 tok/s with reasoning).

## Limitations
A single run and 21 questions; differences of 1–2 facts are noise. R1 and R0 share weights; R2 uses a different tokenizer for the proxy budget. The fact questions are explicit queries (the easy case for retrieval; see Phase 2). The R2 arm reloads the model in the router (`--models-max 1`), which is not included in the per-turn times.
