# How everything was measured

Hardware, llama.cpp builds, models and the arm names used in `results/`. Every value comes from a lab record (a
declaration, a run's config file or the llama.cpp router's own notes). "Not recorded" means no file says it.

## Hardware

One desktop machine:

- GPU0: NVIDIA GeForce RTX 5070 Ti, 16,303 MiB.
- GPU1: NVIDIA GeForce RTX 3060, 12,288 MiB.
- RAM: 30 GB. CPU model: not recorded.

## llama.cpp builds

| Experiment | Build written in its declaration | Other record |
|---|---|---|
| LongMemEval exam, 2026-10-05 | not recorded | b10683 (commit c4ca92e) in an earlier LongMemEval report of the same machine |
| Long session, neutral gear (Phase 2), 2026-10-07 | b10683 | – |
| Role gear, 2026-10-08 | not recorded | b10683 in the comments of the run's config files |
| BM25 and real-game runs, 2026-10-10 to 2026-10-19 | not recorded | b10683 in the comments of the runs' config files and in the router calibration of 2026-10-18 |
| Cloud readers, 2026-10-23 | not applicable (cloud models only) | – |
| Agent gear, 2026-11-03 and 2026-11-04 | not recorded | planner on b10683; the Coder executor on a separate test build (llama.cpp commit fb59972, 2026-10-30) |

## Local models

The alias is the name the llama.cpp router (or the experiment's own server) gave the model; the reports use it.

| Alias | Model | Quantization | Window | Where |
|---|---|---|---|---|
| `rapido` | Qwen3.6-35B-A3B (MoE, "Uncensored" fine-tune) | IQ4_XS | 65,536 | 2026-10-07: GPU0 with the experts of 14 MoE layers in RAM. From 2026-10-18: split 71/29 between the two GPUs, all in VRAM. Other dates: not recorded. |
| `rapido-128k` | same file as `rapido` | IQ4_XS | 131,072 | before 2026-10-18 the router notes say "fit auto, no experts in RAM"; from 2026-10-18 split 66/34. Not written in the LongMemEval declaration. |
| `denso-38` | Qwen3.8-27B (dense) | UD-Q5_K_XL | 65,536 | split 68/32; MTP drafting (3 tokens); KV cache q4_0; reasoning effort "medium" |
| `atomic` | Qwen3.8-27B-AD (third-party quantization) | IQ3_S | 65,536 | split 88/12; MTP drafting; reasoning effort "medium" |
| Coder | Qwen3.8-Flash-Next-GSQ-RCO-Coder (ISTA-DASLab) | IQ1_M | 40,960 | split 66/34 with the experts of the first 10 layers in RAM; KV q4_0; no MTP; test build of llama.cpp |
| `27b-wally` | Qwen3.8-27B NVFP4 + MTP ("VERY-LOW" variant) | NVFP4 | 40,960 | split 63/2 (2 of 65 layers on GPU1); MTP; KV q4_0 |
| `qwen9b` (the 9B) | Qwen3.5-9B, third-party fine-tune ("Claude-4.6-Opus-Reasoning-Distilled-v2", Jackrong) | Q8_0 | 65,536 in the agent benches | whole on GPU0 |
| embeddings | Qwen3-Embedding-0.6B | Q8_0 | 4,096 | own process; GPU not consistently recorded (GPU1 in the 2026-10-07 declaration, CUDA0 in a later command line) |
| reranker | Qwen3-Reranker-0.6B | Q8_0 | 4,096 | GPU1, batch and ubatch 2,048, started on demand by the proxy and stopped after 120 s idle |

In the agent-gear runs the planner "27" is `denso-38` (reasoning effort "medium") and the executor is the Coder or, in
the early benches, `qwen9b`. The Coder's IQ1_M is nominally 1.75 bits per weight (llama.cpp's quantize list).

## Cloud models

| Name in the reports | Model id | Route | Used as |
|---|---|---|---|
| DeepSeek V4.1 Flash | `deepseek/deepseek-v4.1-flash` | OpenRouter, provider pinned to DeepInfra, no fallback | LongMemEval judge; LongMemEval reader (40 questions) |
| DeepSeek V4.1 Flash | `deepseek/deepseek-v4.1-flash` | OpenRouter, provider chosen by OpenRouter (Venice 9 calls, BaseTen 9) | role-play reader |
| Qwen3.8 Flash | `qwen/qwen3.8-flash` | OpenRouter, Alibaba | LongMemEval second judge; role-play reader |
| Claude Sonnet 5.5 (blind) | `claude-sonnet-5-5` | `claude -p` (Claude Code 2.1.309), no tools, empty folder | role-play reader |
| DeepSeek V4.1 Flash | `deepseek/deepseek-v4.1-flash` | OpenRouter, provider pinned to `wafer/us`, no fallback | agent benches v0.9, v1.0, Smash Pixel and SMASH-PRO: planner, director and executor |
| Grok 4.7 | `x-ai/grok-4.7` | OpenRouter, provider chosen by OpenRouter | Smash Pixel and SMASH-PRO games; one of them re-scored in agent-gear.md |

For LongMemEval, DeepSeek was reached through OpenRouter and served by DeepInfra, not through the DeepSeek API: DeepSeek's own provider
was blocked by the account's guardrails. A third-party provider's serving setup can differ from the official API's.

## Judges and checkers

- LongMemEval: the official judge prompt of the benchmark (`get_anscheck_prompt`, copied unchanged), temperature 0,
  10 output tokens, reasoning off. First judge DeepSeek V4.1 Flash, second judge Qwen3.8 Flash, both through
  OpenRouter.
- Long sessions and role-play: no model judges anything. An answer is correct when it contains the pre-written key
  strings (accents and punctuation ignored).
- Agent gear: an automatic checker of 65 criteria run on the generated game, with simulated keyboard input and
  CPU-versus-CPU matches. The checker and its reference game were written by the AI assistant before the runs.

## Arms

The reports use the plain name; the alias appears once, in brackets.

| Alias | Plain name | What it is |
|---|---|---|
| full | full history | LongMemEval: the reader gets the whole history (about 116k tokens) |
| oracle | oracle | LongMemEval: only the sessions that hold the evidence (an upper bound) |
| N5 | top-5 sessions | LongMemEval: embeddings top 50 → reranker → the 5 best whole sessions, in date order |
| BLOQ | top-5 sessions in two blocks | N5's sessions split by reranker score (≥ 0.5 / below) and labelled as such |
| R16 | last 16k tokens | the most recent whole sessions up to 16,000 tokens, no search |
| A | plain truncation | the newest messages that fit in 29,000 tokens, sent straight to the model |
| B1 | memory before recent turns | Potator: system + memory + recent turns + last message (primary arm) |
| B2 | memory before the last message | Potator: system + recent turns + memory + last message |
| C | 128k window | the whole session in `rapido-128k`, measured on 2026-09-27 |
| R0 / R1 / R2 | `rapido` / `rapido`, reasoning off / `denso-38` | the reader of the role-gear run, with embeddings and no reranker |
| embeddings / bm25 | search by meaning / by exact words | the proxy's `search.method` |
| V0 / V2 | BM25 over words / over character trigrams | `bm25` / `bm25_trigrams` |
| C5 / C10 | BM25, 5 blocks / 10 blocks | `n_blocks` 5 or 10 with BM25 |
| old / new code | plain headers / story headers | the memory headers before and after lab commit 3fcc69a |
| 27Cp | structure + pruning | the agent gear as measured: plan, checklist, director, step reports replacing finished steps |
| 27Cs | structure, no pruning | 27Cp with the history never replaced by a report, up to the 40,960-token context |
| 27Cb | no Potator | the plan in the first message and the whole history, nothing else |
| C-pulido | polish run | 27Cp correcting an earlier 27Cp game with the new checker's failures |
| ADS / AM3 | cloud, DeepSeek / cloud, Grok 4.7 | earlier games re-scored: full history up to 52,429 tokens, then the agent gear |
| B9 / P9 | 9B, full history / 27B + 9B, full history | early benches: `qwen9b` alone, or after `denso-38`'s plan, with the whole history up to 65,536 tokens |
| 27→9 / G / G+ / G0 | 27B + 9B, pruning / structure / structure + pinned warnings / no checklist, guard or director | early benches: `denso-38` plans, `qwen9b` executes in a 32,000-token window |
| A | 27B + 9B, adaptive | early benches: full history until 52,429 tokens, then G+ |
| 27→C / 27→C+ | 27B + Coder / with pinned warnings | early benches: the Coder executes with G / G+ |
| DSB / DSP / DSA | DeepSeek, full history / with Potator 32k / adaptive | early benches: DeepSeek V4.1 Flash as executor (and planner and director in DSP and DSA) |
| A / B (game benches) | plan and adaptive / full history | Smash Pixel and SMASH-PRO cloud arms |
| R3-map / R3-query / R3-none (round 3, 2026-11-03) | new harness + code map / + code query / without analyzer | a rewritten harness with a code analyzer |
| R3b-planner / R3b-query / R3b-none (repetition, 2026-11-04) | structure + pruning + planner-picked code / + query-picked code / no analyzer | 27Cp with or without code from the analyzer; R3b-none is a replica of 27Cp |
