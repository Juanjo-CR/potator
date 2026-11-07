# Early indications from an experimental harness; treat with caution

Early indications from an experimental harness; treat with caution. 2026-10-29 to 2026-11-02 · Pre-registration: each
bench was declared in a lab file committed before its first run (not published) · Setup: [setup.md](../docs/setup.md)

These benches ran on the lab's own harness, versions v0.8 to v1.0 (v1.0 is the harness of 27Cp in
[agent-gear.md](agent-gear.md)), not on `potator/agent/`. Most cells below are one to three runs.

## Result

With the 9B executor no arm completed the long task (t7) of the simulated-server battery in v1.0: 0 of 3 with the
structure and pinned warnings, 0 of 3 with the adaptive arm that keeps the full history and prunes only above 52,429
tokens. The control that would separate Potator's share from the plan's and the executor's share was not run: the
Coder was never given t7 with the full history. With the same planner and harness, the Coder executor completed t7 in 3
of 3 seeds with no request over its 32,000-token window, which met that bench's bar (at least 2 of 3, no overflow).
In the cloud, DeepSeek V4.1 Flash with the full history cost less and finished sooner than with Potator in both benches
that compared them. In the game benches, the first checker never pressed a key: its 43/43 scores do not mean that the
game could be played. The later checker, which plays with a real keyboard, is the one in [agent-gear.md](agent-gear.md).

## Correction (2026-11-07)

The v1.0 harness had the fault fixed in `potator/agent/` 0.1.1 (see the [later
finding](agent-gear.md#later-finding-2026-11-06)): a tool call cut at the length limit stayed in the history, and
llama.cpp then refused every request with HTTP 500. A scan of the traces of these benches found it in one arm. No number
was removed; the row it touches is marked.

- SMASH-PRO, 27Cp: correction passes 1 and 2 ended by the fault. In each, a tool call was cut at the 16,000-token cap,
  the next 8 requests failed with HTTP 500, 4 rescues retried those errors, and the pass ended as given up. The 55 was
  reached in pass 1 before the cut; pass 3 ended at the 5-hour cap with 55.
- Not affected: SMASH-PRO 27Cb (no cut tool call in its 6 attempts), the DeepSeek and Grok runs, Smash Pixel (9 runs)
  and the simulated-server benches v0.8 to v1.0 (213 runs with traces): none of their traces holds a tool call cut at
  the length limit, so the fault could not occur.

## Setup

- Battery: a simulated server with seven services (web, api, db, cache, queue, cron, metrics) inside a rootless Podman
  container without network. t1–t6 are short administration tasks; t7 is a long one of 9 dependent steps (start the
  services in dependency order, fix web's timeouts, move the API, upgrade web, install metrics, restart all seven
  reading 120 lines of each log, count the restarts). Each task plants traps: a datum given once, a path that changes,
  a first install that fails, chained dependencies, a directory to keep intact, a twin error, a restart count. t8 (v1.0,
  cloud arms only) is a marathon with twelve services and 68 criteria. The task texts are not published.
- Completed = a checker of the container's final state finds every criterion true. Overflow = a request with more
  input tokens than the arm's window (32,000 with pruning, 65,536 with the full history) or refused by the server for
  its size.
- Seeds: 1 = temperature 0, seed 42; 2 = temperature 0.6, seed 7; 3 = temperature 0.6, seed 13. Caps: 60 shell calls
  on t1–t6, 200 on t7; 8,000 output tokens per request.
- Benches reported here: v0.8 (2026-10-29), v0.9 (2026-10-30), v1.0 (2026-11-01). The earlier versions v0.4 to v0.7
  changed the harness from bench to bench and are not summarized.
- Smash Pixel (2026-11-01): one single-file pixel-art fighting game, one seed, 43 criteria. SMASH-PRO (2026-11-02): a
  harder version (menu, character select, four archetypes), 59 criteria, delivery plus up to 5 correction passes.

## Arms

| Plain name | What it is |
|---|---|
| 9B, full history (B9) | `qwen9b` alone, the whole history up to 65,536 tokens |
| 27B + 9B, full history (P9) | the plan of `denso-38` in the first message, then the whole history |
| 27B + 9B, pruning (27→9, v0.8) | 32,000-token window; finished steps replaced by script-built reports |
| 27B + 9B, structure (G) | the same plus checklist with failed commands, end guard and director |
| 27B + 9B, structure + pinned warnings (G+) | G plus warning lines from tool outputs, never pruned |
| 27B + 9B, adaptive (A) | full history until 52,429 tokens, then G+ |
| 27B + Coder (27→C, v0.9) / with pinned warnings (27→C+, v1.0) | the Coder executes, with G / with G+ |
| DeepSeek, full history (DSB) | DeepSeek V4.1 Flash executes, no plan |
| DeepSeek with Potator (DSP, v0.9 / DSA, v1.0) | DeepSeek plans, directs and executes with G at 32k (DSP) or adaptive (DSA) |
| game arms | A = plan and adaptive (cloud), B = full history (cloud), 27Cp = 27B + Coder with G+, 27Cb = 27B + Coder with the full history |

## Numbers

Long task t7 (input peak = the highest of the arm's runs):

| Bench | Arm | Completed | Runs with an overflow | Input peak |
|---|---|---|---|---|
| v0.8 | 9B, full history (B9) | 0/3 | 3/3 | 64952 |
| v0.8 | 27B + 9B, full history (P9) | 0/3 | 3/3 | 62049 |
| v0.8 | 27B + 9B, pruning (27→9) | 1/3 | 0/3 | 27834 |
| v0.9 | 27B + 9B, structure (G) | 0/3 | 0/3 | 27871 |
| v0.9 | 27B + Coder (27→C) | 0/1 | 1/1 | 34307 |
| v1.0 | 27B + Coder + pinned warnings (27→C+) | 3/3 | 0/3 | 27952 |
| v1.0 | 27B + 9B + pinned warnings (G+) | 0/3 | 0/3 | 30197 |
| v1.0 | 27B + 9B, adaptive (A) | 0/3 | 0/3 | 51864 |

The three 27→C+ runs took 48.3, 38.8 and 46.1 minutes. The adaptive arm switched to pruning in all three t7 runs, at
calls 20 to 33. In v0.8 the arm with pruning plus checklist (27→9+L) also completed 0 of 3, with no overflow.

Short tasks t1–t6, same bench: in v0.9 (seed 1, seven cells including t7) 27→C completed 6 of 7 and G 3 of 7. In v1.0
(seeds 1 and 2) 27→C+ and G+ completed 10 of 12 each, G 8 of 12, P9 9 of 12 and A 7 of 12. The Coder was slower:
11.60 minutes per run against 6.28 for G+ in v1.0, with a prefill of 636 against 5,306 tokens per second.

Cloud, DeepSeek V4.1 Flash (cost includes the plan and the director in the Potator arms):

| Bench | Cells | Arm | Completed | USD | Minutes | Input tokens from the cache |
|---|---|---|---|---|---|---|
| v0.9 | t1–t6, seed 1 | full history (DSB) | 6/6 | 0.0550 | 1.12 per run | 1,640,704 of 1,963,904 |
| v0.9 | t1–t6, seed 1 | Potator 32k (DSP) | 6/6 | 0.0883 | 1.66 per run | 1,101,824 of 1,686,600 |
| v1.0 | t7, seed 1 | full history (DSB) | 1/1 | 0.0395 | 2.1 | 97.1 % |
| v1.0 | t7, seed 1 | adaptive (DSA) | 1/1 | 0.0747 | 4.1 | 68.0 % |

DSB's t7 run reached 114,925 tokens of input with no window cap. DSA switched at call 19 and then had 2 requests over
its 32,000-token window.

Fighting game, Smash Pixel (one seed). Its 43 criteria call only the game's test interface (`step()` and `state()`),
so a game without any keyboard handler can score 43/43. A keyboard block of 7 criteria was added after the bench:

| Arm | Model | Score /43 | Keyboard /7 |
|---|---|---|---|
| A (plan, adaptive) | DeepSeek V4.1 Flash | 43 | 1 |
| B (full history) | Grok 4.7 | 38 | 5 |
| 27Cp | 27B + Coder, G+ | 38 | 4 |

Gemini 4 Argon and Kimi K3.1 Pro also ran and scored 43/43 (arm A; 41 and 42/43 with the full history) on this checker.
The author's hand-played ranking (opinion, not a measurement): Grok 4.7 > local 27B + Coder > Gemini 4 Argon (good but
small) > Kimi K3.1 Pro (mediocre) > DeepSeek V4.1 Flash (not playable: no keyboard controls); the local game moved but
did not land hits; Grok's moved and landed hits.

SMASH-PRO (one seed; 59 criteria, 7 of them played with a real keyboard; playable = at least 5 of those 7):

| Arm | Model | Score /59, delivery → final | Keyboard /7, delivery → final | Re-scored /65, playable |
|---|---|---|---|---|
| A | DeepSeek V4.1 Flash | 57 → 59 | 7 → 7 | 64, no (falls through the ground) |
| A | Grok 4.7 | 58 → 58 (spending cap, no correction) | 7 → 7 | 64, yes |
| 27Cp[^fault] | 27B + Coder, G+ | 46 → 55 | 1 → 7 | 59, no |
| 27Cb | 27B + Coder, full history | 2 → 2 | 0 → 0 | 2, no |

The /65 re-scoring is the checker of [agent-gear.md](agent-gear.md). DeepSeek spent 0.421 USD and 97 minutes, Grok
1.520 USD and 29 minutes, 27Cp 297 minutes of local compute. Five of the six 27Cb attempts were one 16,000-token reply
with no tool call, cut at the length limit; the other ended with a text reply. Nothing was written to its container.

## What this shows (interpretation)

- With the 9B executor, neither the structure nor the adaptive switch completed t7; with the Coder it did, three times.
  The executor changed, and so did the speed and the serving path (test build, experts in RAM, no MTP).
- No pruned 9B arm overflowed on t7, while the full-history 9B arms of v0.8 overflowed in every t7 run. The one
  pruned overflow on t7 was the Coder's in v0.9 (34,307 tokens against 32,000).
- In the cloud the full history was cheaper and faster on these tasks: with pruning, fewer input tokens came from the
  provider's prefix cache (68.0 % against 97.1 % on t7), because each rebuilt prompt breaks the cached prefix.

## What it does not show

- That Potator made the difference on t7: there is no Coder run with the full history on t7, and in v1.0 the bench
  itself says the 3/3 cannot be split between the Coder and the pinned warnings.
- That the Coder is better than the 9B in general: one task family, at most three seeds, a different serving path.
- A general cost comparison: one seed, cents in total, and the Potator arms also paid for the plan and the director.
- That any Smash Pixel game was playable: the 43 criteria never pressed a key.

## Limits

- Different benches changed the harness between them; cells from different benches are not paired.
- The simulated server and its checkers were built in the lab for these benches, with no outside validation. The game
  checkers and their reference games were written by the AI assistant.
- t7 is one task. t8 was run only by the cloud arms, and one criterion that its text does not ask for failed in all
  four.
- The 9B is a third-party fine-tune; the Coder runs on a test build of llama.cpp. Details in
  [setup.md](../docs/setup.md).

[^fault]: Correction passes 1 and 2 ended by the harness fault; see [Correction (2026-11-07)](#correction-2026-11-07).
