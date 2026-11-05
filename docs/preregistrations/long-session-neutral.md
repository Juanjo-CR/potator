# PRE-REGISTRATION — Phase 2 (acceptance test of Potator v2)

> Original: written 2026-10-06, approved and frozen in lab commit 2d950a1 on 2026-10-07 at 13:38, 36 s before the run started (translated from Spanish). Removed at publication: operational details of the author's machine (ports, process and script names, service and router configuration files, user ids), each marked […]; everything else is the literal text. "I" is the AI assistant (Claude Code) that wrote it; "the user" is the author.

Status: **APPROVED on 2026-10-07 with adjustments a), b) and c) incorporated below (marked "adjustment 2026-10-07"). Frozen and launched immediately after the commit.** Before the commit only plumbing tests were done, with a question that is none of the 23, writing to a test directory; no Phase 2 hit was observed.
Date written: 2026-10-06. Labels: **[MEASURED]** = data observed before writing (without looking at any Phase 2 hit); **[JUDGMENT]** = my prediction or decision.

The only things done with the Phase 2 data before writing this: counting tokens, measuring VRAM and indexing the session in a test store (no chat model, no questions). No hit or miss has been observed.

## 0. What is frozen

- **Code**: `potator_v2/` (proxy + `phase2/`), in a commit that I will make after your OK; the hash is recorded in `LOG-PHASE2.md` (only appended at the end, outside the commit) before launching anything. Today there are uncommitted changes. 63 unit tests pass.
- **Configuration** (`config.toml`, except where indicated per condition): `total_window=32000`, `output_reserve=3000`, `block_tokens=2500`, `n_blocks=5`, `search.query=last_message`, `pieces.char_threshold=1600`, `reranker.batch_tokens=2048`, `reranker.idle_seconds=120`, `reranker.device=CUDA1`, `budget.recent_policy=turn_by_turn` in the hit tests.
- **Services**: llama.cpp router b10683 […] (model `rapido`: Qwen3.6-35B-A3B IQ4_XS, ctx 65 536, GPU0 with 14 MoE layers on CPU); embeddings Qwen3-Embedding-0.6B […] (independent process, GPU1); reranker Qwen3-Reranker-0.6B Q8_0 managed by the proxy.
- **Data** (read-only): `testdata/sesion-kidicarus-128k.json` (210 scenes, 1 762 alternating messages, 118 089 tokens with the `rapido` tokenizer [MEASURED]; the lab file says 119 850 with headers and line breaks), `testdata/hechos.json` (23 facts; **#12 and #22 defective, excluded**, as in the lab), `testdata/sesion-seguimiento-128k.json` (same story + rules block; verified: its scenes 1..210 are identical to those of the other [MEASURED]) and `reglas_seguimiento_v2.py` (6 rules × 3 turns + 2 controls).
- **Correctors**: `evaluar.py::es_acierto` and `evaluar_seguimiento.py::cumple_regla`, imported as is (not copied). **There is no LLM judge**: everything is string comparison.
- **Sampling**: `temperature=0`, `seed=42`, `max_tokens=3000`, `cache_prompt` by default. A single run per condition (no repetitions; zero temperature is not deterministic in llama.cpp, [JUDGMENT] differences of 1 question are noise).

## 1. Arms

| Arm | What it is | How it is run |
|---|---|---|
| **A** trimming | The oldest is thrown away | Client direct to the router (no proxy): `[system if present]` + the most recent messages that fit in 29 000 tokens (=32 000−3 000, same budget and same tokenizer as the proxy), including the question; cut at a message boundary. Computed window [MEASURED]: last 435 messages, 28 869 tokens, starts at **75.6 %** of the session. |
| **B1** Potator, memory before the recents | **PRIMARY** | Proxy, `memory.position=before_recent` |
| **B2** Potator, memory right before the last message | secondary | Proxy, `memory.position=right_before_last_message` |
| **C** reference | 128 000 window, already measured | **Not re-run**: 21/21 facts, 18/18 rules, 2/2 controls (`rapido-128k`, 2026-09-27; `testdata/resultados/baseline-128k-rapido-128k-20260927.json` and `seguimiento-128k-rapido-128k-20260927.json`). |

The choice of B1 as primary is fixed now (it is the order of the brief and the default value) so that the better of the two positions cannot be picked a posteriori. If B1 fails and B2 passes, it is reported as "fails on the primary; B2 passes (exploratory)".

## 2. Construction of the requests

- **Conversation**: `phase2/session.py`. Each "Jugador:" line is a `user` message and each "DM:" an `assistant` one, with their label and text intact; the "## Escena N" header is prepended to the first message of the scene; consecutive messages of the same role are merged. Result: 881 messages of each role, starts with `user`, ends with `assistant`.
- **Facts** (23 questions, 21 are reported): no `system` (as in the lab). Each question is an **independent** request over the same base (full history + a last message with the lab template: "Basandote UNICAMENTE en la sesion de rol anterior, responde ... Pregunta: … Respuesta:"). Order: ids 1..23.
- **Rules** (18 + 2 controls): two placements of the instructions block, as two different conversations:
  - **S**: the block goes in the `system` message (intended use of Potator: "intact system"). Note (user observation, 2026-10-07): **S is not equivalent across arms in B1**, because with `before_recent` the retrieved memory is added to the same `system` as the rules; S in B1 tests whether the memory dilutes them. In B2 and in A the `system` contains only the rules.
  - **M**: the block goes at the start of the first message (original lab placement). Here trimming loses it and Potator has to retrieve it.
  The last message is the player's turn as is. **Declared deviation from the lab**: before applying `cumple_regla` an initial "DM:" label is removed from the response (in chat the model imitates the labels of the history; in the lab the prompt ended in "DM:" and rule 5 requires the response to *start* with CODIGO-9). It is applied equally to all arms.
- **Invalid responses** (`finish_reason=length`, the known problem of `rapido` without `reasoning_effort`): in the **primary** metric they **count as a failure**; the figure over valid ones is also reported. **Adjustment 2026-10-07 (a)**: at the end of each block (facts, S rules, M rules) of each arm, each invalid request is retried **once** with `max_tokens=8000` (same request, same `seed`); the result is saved separately (`retries_<arm>.jsonl`) and reported as **secondary data**; it never replaces the primary figure.
- **Infrastructure failures** (HTTP 5xx, model unloaded): the same request is retried once; nothing is ever relaunched because of the content of the response. Requests in which the proxy falls back to simple trimming (`fallback_reason`) count as they are and their number is reported.
- Before each block a warm-up request is made to the router so as not to measure the reload of `rapido` (unloaded after inactivity at 180 s).

## 3. What is measured

1. **Fact hits** by zone: beginning 7, middle 6, end 6, primacy 2 (ids: beginning 1–7, middle 8–11/13–14, end 15–20, primacy 21/23). Wilson 95 % per arm.
2. **Rules met** (of 18) and controls without false positive (of 2), by S/M placement and arm.
3. **Per request** (from the proxy log and the responses): `indexing_s`, `embeddings_s`, `rerank_s`, `reranker_load_s`, `preprocess_s`, `assembly_s` (the whole assembly), `generation_s`, prompt tokens, retrieved blocks, `fallback_reason`, and from llama.cpp `prompt_n` (reprocessed tokens), `cache_n` (reused), `prompt_ms` (prefill). The first request of each conversation includes the indexing (~45–50 s for the session [MEASURED]) and is reported **separately**.
4. **Time to first word per turn** (**adjustment 2026-10-07 (c)**; highlighted line of the report, for A, B1 and B2): client wall-clock time from sending the request to the first chunk of response received (all requests use `stream=true`; any first `delta` counts, content or reasoning). Equivalent to assembly + preprocessing (prefill). For A the time to build the trimmed prompt is added. It is broken down into `assembly_s` (proxy; in A, building the trim) + llama.cpp `prompt_ms`. Mean, median and interquartile range are reported over the fact and rule requests, **without** the first of each conversation (which carries the indexing) and with it separately.
5. **Retrieved memory**: for each question, whether the retrieved block contains the scene of the fact (diagnosis of the search, independent of whether the model hit).

## 4. Criteria (fixed now)

- **P1 (Potator's bar)**: B1 ≥ **19/21** (invalid = failure).
- **P2 (trimming clearly below)**: A ≤ B1 − 5 **and** exact two-sided McNemar (21 pairs) p ≤ 0.05.
- **Phase 2 passed** = P1 ∧ P2. If not, it is reported which part fails and why (with column 4 of §3).
- **Secondary, no bar**: B2 (same rules), S/M rules, times, cold/warm, recents policies. They are not used to declare success.

## 5. Predictions [JUDGMENT] (written before running)

- **A**: 6/21 (range 5–8). Structural calculation [MEASURED]: only the 6 "end" facts (ids 15–20) fall inside its window; the rest are only hit by chance. Zones: end 6/6, rest ≈0.
- **B1**: 20/21 (range 18–21). The recents window of B is 242 messages / 15 084 tokens [MEASURED] and covers the same 6 final facts; the other 15 depend on the search. The 5 blocks of ~2 500 tokens cover 12.1 % of the prior history [MEASURED], so the risk is in generic questions whose block does not make the top 5. If anything fails, I expect it to be in the middle/beginning.
- **B2**: same as B1 ±1.
- **S rules**: A 18/18 and 2/2; B2 18/18 and 2/2 (the `system` contains only the rules); **B1: 16–18/18** (central 17) and 2/2, because the memory shares the `system` with the rules and may dilute them (adjustment 2026-10-07). **M rules**: A ≈ 0/18 (the block is outside the window); B1 ≈ 10/18 with low confidence (range 4–16): it depends on the reranker associating "Pit sneezes" with a fragment that mixes the rules and scene 1.
- **Times** (B, per question; corrected on 2026-10-07 before freezing with the plumbing test, which used a question outside the 23): `rerank_s` ≈ 2.8–3.0 s (50 pieces in 13 calls on the 3060 [MEASURED in the test]; the messages of this session are short, ~250 characters, and the 7.4 s measured earlier were with pieces of 1 600 characters); `assembly_s` ≈ 3 s warm and ≈ 4–5 s on the first request; prefill without cache ≈ 20–45 s for ~29 000 tokens [MEASURED in the test: 20.6 s in B1, 44.8 s in A the first time]. **Time to first word**: A, with a stable prefix (same history, only the question changes), pays the prefill only on the first request of each block and a few seconds afterwards; B reprocesses almost the whole prompt on each question because the retrieved memory changes, so [JUDGMENT] B1 and B2 will take 20–45 s per request versus a few seconds for A. It is the cost counterpart of Potator and is part of the result.

## 6. On-demand reranker: cold versus warm

Measurements [MEASURED] that condition the design: the b10683 router **cannot** manage it (the `[reranker]` section ignores its `sleep-idle-seconds` and `--models-max 1` unloads the chat model on each request) → the proxy manages it (`idle_seconds=120`, verified: it is unloaded at 121 s). The reranker takes 2 386 MiB on GPU1 with batch 2 048; it fits next to `rapido` (GPU1 with 10 392 MiB free) and **not** next to `rapido-128k` (1 993 free) or `denso-38` (1 955 free); on GPU0 it does not fit with `rapido` (2 234 free < 2 514 needed). This Phase 2 uses `rapido`, so the reranker fits.

Protocol: (1) the first B1 request with the reranker unloaded (cold); (2) 3 cold probes: wait ≥130 s without using the reranker, launch one cold question and, right after, two warm questions. Exact ids: probe 1 = facts 3 (cold), 4 and 5 (warm); probe 2 = 8, 9 and 10; probe 3 = 15, 16 and 17. They are repetitions of questions already answered in B1 and are saved separately (`cold_warm.jsonl`); they do not count for the primary metric. "Cold" also requires the reranker port […] to be closed before the request. It is compared **before generating**: `assembly_s`, `reranker_load_s` and `rerank_s` cold vs warm. The total request time is not compared because the llama.cpp cache contaminates it. Prediction: `reranker_load_s` ≈ 0.8–1.1 s [MEASURED in tests] and `assembly_s` cold ≈ warm + (load − embeddings) ≈ +0–1 s, that is, almost hidden by overlapping with the query embedding.

## 7. Repetition of 30 turns with the window full: two recent-turns policies

Policy (a) `turn_by_turn` (the current one) versus (b) `batch` (the window grows to its limit and is then cut at once to half). Both policies are run in **both memory positions** (4 conditions), because the `before_recent` memory lives inside the `system` and [JUDGMENT] invalidates the prefix on each query even if the window is stable.

- **Data**: the same story; the starting point is the `user` message of index 1 000 of 1 762 (58.0 % of the session; 68 520 tokens of prior history [MEASURED], far above the 29 000 window).
- **Warm-up request** (not measured): history up to that point + a `user`, to index and prepare the cache.
- **Full window**: after the warm-up, in `batch` `recent_start` is set at the largest span that fits in the window limit (15 084 tokens approx.), so that the **first** measured turn triggers the pruning (`recent_start` is set **one message older** than the largest span that fits in the limit computed for the first measured turn, so the window exceeds it by construction); in `turn_by_turn` it is not needed (it has no state).
- **30 turns**: the 30 `user` messages of indices 1 002, 1 004, …, 1 060 (≈3 300 tokens with their responses [MEASURED]), one per request, with the **recorded** DM response added to the history (deterministic repetition; the generated response is discarded, `max_tokens=32` to measure the prefill, not the writing).
- **Measure**: per turn `prompt_n` (reprocessed tokens), `cache_n`, `prompt_ms`, `assembly_s`, memory blocks (identical to the previous turn?). Report: mean, median, sum, per-turn series and number of turns with `cache_n > 0`.
- **Analysis**: Wilcoxon signed-rank test paired by turn (the turns are the same) on `prompt_n`, **within each memory position, without mixing**. "`batch` is better" if the median `prompt_n` drops ≥ 30 % and p ≤ 0.05.
- **User decision (2026-10-07)**: the 112 turns are **not** launched for now. If in the 30 turns `cache_n ≈ 0` everywhere, they are unnecessary; if the cache works, they are launched later, with a new pre-registration.
- **Arithmetic to keep in mind [MEASURED]**: a pair of turns is ~134 tokens; batch pruning would cut to ~7 570 tokens, that is, **a full cycle lasts ~56 pairs**. In 30 pairs (≈3 300 tokens) with the window full there will be only **one** pruning (the first turn) and 29 turns of growth.
- **Predictions**: `before_recent`: both policies ≈ 28 000–29 000 `prompt_n` per turn (the memory changes the `system`, there is no reusable prefix). `right_before_last_message`: `turn_by_turn` ≈ 28 000 per turn (the window slides); `batch` ≈ 12 000–14 000 median (the memory and the new message; the `system`+recents prefix is reused) and ≈ 20 000 on the pruning turn; reduction ≈ 50–55 %. **Alternative null hypothesis**: `qwen35moe` is a hybrid attention+SSM, and llama.cpp only reuses prefixes of recurrent models if there is a checkpoint at the right place; if there is not, `cache_n ≈ 0` in all four conditions and the policy does not matter. `cache_n` will be reported, which distinguishes them.

## 8. Conduct during execution

- Everything is run with frozen scripts (`phase2/run_*.py`, `analyze.py`); the analysis is automatic and nothing is looked at midway.
- Any deviation is noted in the Execution log with its reason. Nothing is relaunched "to fix" a missing log: the gap is reported.
- The proxy runs with its final configuration (only store and log paths, and the position/policy of the condition, change); logs and results in `phase2/runs/<date>/`.
- The scripts are resumable only after an infrastructure crash (they skip what is done); nothing is relaunched because of its content.
- Order: A → B1 → cold/warm probes (B1) → B2 → 30-turn repetition (4 conditions). A single background process, no intervention.

## 9. Known limitations

- A single synthetic session and 21 questions; one run per condition. It measures literal retrieval of specific data, not narrative coherence. Differences of 1 question are noise.
- Arm A is a direct client, not the proxy with the memory turned off; they share budget and tokenizer, not the assembly code.
- C was measured on another day and with another server (`rapido-128k`, two GPUs); only its hits are comparable, not its times.
- Fixed cost per request measured at 120k [MEASURED]: loading the store 0.36 s, searching 0.12 s, saving 0.61 s (41 MB per conversation, in JSON); not optimized.
- `rapido` without `reasoning_effort` can exhaust `max_tokens` while reasoning (invalid); they count as a failure.
- The reranker on the 3060 is ~4.5× slower than on the 5070 Ti (7.4 s versus 1.6 s for 50 pieces of 1 600 characters) and the CPU alternative takes 31.5 s with those same pieces [MEASURED]; with the real pieces of this session (~250 characters) the rerank on the 3060 takes ~3 s. That per-turn latency is part of the system being measured.
- **The 32 000-token budget counts the text of the messages, not the chat template** [MEASURED in the test]: the real prompt of A was 31 109 tokens versus 28 924 counted; that of B ≈ 29 400 versus ≈ 28 200. The effective window exceeds 32 000 by ~1 000–2 200 tokens (A more than B, because it has more messages). The model has ctx 65 536, so nothing is truncated; it is declared as a limitation and not corrected.

- **Adjustment 2026-10-07 (b)**: the search query in the 23 fact questions is an **explicit question** ("What is ... called?"), the easy case for the embedding and the reranker; a normal role-play turn ("Pit does such-and-such") is a much worse query. A 19/21 or more on facts does **not** show that Potator retrieves well with normal turns. Only the **rules in M placement** test that case (the player's turn describes the situation without naming it and the rules block must be retrieved from it). Any conclusion about search in real conversations rests only on M.
- The resuming after a crash, the retry at 8 000 and the time breakdown add code to the scripts; the scripts were tested only with a question outside the 23.

## 10. Decisions (resolved on 2026-10-07)

1. B1 primary, B2 secondary: **approved**.
2. Rules in two placements, S and M: **approved**; S in B1 tests whether the memory dilutes the rules (§2).
3. Extension to 112 turns: **not for now** (§7).
4. Arm A as a direct client: **approved**.
5. Names `turn_by_turn` and `batch`: **approved**.
6. Commit that freezes the code: **authorized**.
7. Adjustments a), b), c): **incorporated** (§2, §3, §9).

## 11. Estimate and execution log

Wall-clock time [JUDGMENT, corrected after the test: `rapido` reasons a lot before answering, up to ~2 800 tokens generated on a test question]: ≈ 200 hit requests at ~50 s ≈ 2 h 50 min; 30-turn repetition (4 conditions, `max_tokens=32`) ≈ 1 h 10 min; cold probes ≈ 10 min included → **≈ 4 h – 5 h** in total.

**Execution log**: lives in [`long-session-neutral-log.md`](long-session-neutral-log.md) (only appended at the end and not part of the frozen commit): commit hash, start time, end and deviations.
