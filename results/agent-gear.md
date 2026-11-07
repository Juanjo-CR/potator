# Does the agent gear's structure, its pruning or a code analyzer help a local model build a working game?

2026-11-03 to 2026-11-05 · Pre-registration: [agent-gear.md](../docs/preregistrations/agent-gear.md) (the 2026-11-04
repetition was declared in a lab file that is not published) · Setup: [setup.md](../docs/setup.md)

These results come from the lab's own harness, which is not in this repository. `potator/agent/` re-implements the
same design generically and has not been evaluated on any benchmark.

## Result

The pruning was not seen to help. Structure without pruning (27Cs) ended with a mean of 61.5/65 and structure with
pruning (27Cp) with 58.0/65, two seeds each. The pre-registered hypothesis H2 ("27Cs ≈ 27Cp, both above 27Cb") is
therefore not met as written: the declared rule turns a 3.5-point gap into "27Cs > 27Cp", which two seeds cannot support.
Without Potator (27Cb) the same models scored 2/65 in every attempt. The questions about the code analyzer (H3, H4)
were not measured: the first round was blocked by its harness, and in the repetition the same configuration, run in
two different batches, ended at 37 (R3b-none, seed 2) and at 61 (27Cp, seed 2, round 2), a gap larger than any effect
sought.

## Later finding (2026-11-06)

An autopsy of the logs found a fault in the lab's harness. When a tool call of the executor was cut at the 16,000-token
length limit, the harness kept the call, with its broken JSON arguments, in the history; from then on every request
failed at once with HTTP 500 ("Failed to parse tool call arguments as JSON"), which ends a run as given up. In the
repetition above (2026-11-04) it ended both correction passes of R3b-planner-s3, whose delivery had already collapsed
from real rumination. In a later run of the same analyzer comparison (2026-11-05 to 2026-11-06, not reported here) it
caused the early collapse of 5 of its 8 deliveries, which were all of its early collapses. Across both batches, 5 of the
6 early delivery collapses and 16 of the 18 given-up runs came from this fault of the lab's harness, not from the model
or the analyzer.

The 37-against-61 gap above is not touched by it: neither unit gave up, and the R3b-none-s2 logs hold no cut call. The
broader reading that noise between replicates is larger than the effect is affected: in the later run 5 of the 8
deliveries collapsed from this fault, so part of the spread measured with this harness is the harness's own. H3 is still
not measured. `potator/agent/` drops such replies since 0.1.1 (see the README).

## Correction (2026-11-07)

A scan of every trace behind this report and [agent-gear-early.md](agent-gear-early.md) found the same fault in more
runs than the finding above lists. Its cause is also confirmed: llama-server, sent a history that holds a tool call
with broken arguments, answered HTTP 500 "Failed to parse tool call arguments as JSON" in 7 ms, before generating. No
number below was removed; the cells it touches are marked, and the CSVs flag the affected rows in a column `issue_1`.

- 27Cs-s2, correction passes 1 and 2 (60 and 62): in each pass the executor's tool call was cut where prompt plus reply
  reached the 40,960-token context (not at the 16,000-token cap); the next 8 requests failed with HTTP 500 and the pass
  ended as given up. The 4 rescues of pass 1 and 4 of the 5 of pass 2 (column `rescues` of the CSV) were retries of
  those errors, not of ruminations. The delivery (55) gave up for another reason: its last 8 replies were cut by the
  same context ceiling, with no tool call.
- R3b-planner-s3: 8 of its 15 rescues were retries of HTTP errors, all in its two correction passes.
- R3-query and R3-none (round 3): the fault ended 1 and 2 passes of the round-3 harness, where each pass is a new
  conversation. Their scores come from the block at the first step described under Numbers.
- Not affected: 27Cb has no cut tool call and no HTTP 500 in its 6 attempts. Each attempt ran 0 to 2 short shell
  commands and then one 16,000-token reply with no tool call, which ended it; the harness gave the rumination rescue
  only to the structured arms, so that first cut reply ended every 27Cb attempt. 27Cp, C-pulido, 27Cs-s3 and the other
  R3b units have no cut call followed by an error.

What this changes: 27Cb's 2/65 does not come from the fault, so "both above no Potator" still holds, with the caveat
that no Potator also meant no rescue. H2 stays not met. 27Cs-s2's 60 and 62 are what passes ended early by the fault
reached; whether full passes would have scored higher or lower is not known. "Every 27Cs attempt ended by giving up or
overflowing" still holds, and 2 of its 3 give-ups were the fault after a call cut at the context ceiling.

## Setup

- One task: a single-file pixel-art fighting game, written from scratch, then up to two correction passes fed with the
  checker's failures. The task text is not published.
- Checker: 65 criteria (43 + 7 + 9 + 6 new ones on jumping, falling through the ground and getting stuck), written by
  the AI assistant and frozen before the runs. "Playable" = the 6 new criteria pass and at least 6 of the 7
  playability criteria.
- Planner `denso-38` (round 3: `27b-wally`), executor the Coder (40,960-token context). Structure + pruning works in a
  32,000-token window.
- Sampling: seed 2 = temperature 0.6, seed 7; seed 3 = temperature 0.6, seed 13. Two seeds per arm in round 2, one in
  rounds 1 and 3. Caps: round 1, 120 min of agent time; rounds 2 and 3, 3 h per unit and 150 min per attempt.
- Sandbox: rootless Podman without network.

## Arms

| Plain name | What it is |
|---|---|
| structure + pruning (27Cp) | plan, checklist (done and pending rows, failed commands not to repeat, pinned warnings), end guard, director checkpoints, rumination rescue; a finished, fat or looping step is replaced by its script-built report |
| structure, no pruning (27Cs) | the same, but the history is never replaced; above 40,960 tokens the request fails |
| no Potator (27Cb) | the plan in the first message and the whole history |
| polish run (C-pulido) | structure + pruning correcting an earlier 27Cp game with the new checker's failures and one note from the author |
| code analyzer, round 3 (R3-map / R3-query / R3-none) | 2026-11-03: a new harness with an analyzer that gives the executor code from a map / from a query / no analyzer |
| code analyzer, repetition (R3b-planner / R3b-query / R3b-none) | 2026-11-04: 27Cp plus code picked by the planner / by a query / no analyzer; R3b-none is 27Cp itself |

## Numbers

Checker calibration, before the runs:

| File | Score /65 | Playable | New criterion it fails |
|---|---|---|---|
| reference game | 65 | yes | – |
| heavy character jumps 2.4 instead of 4.4 | 61 | no | jump reaches the platforms |
| ground does not hold at fall speed ≥ 4.5 | 61 | no | does not fall through the ground |
| CPU players stop after tick 900 | 60 | no | does not get stuck |

The three broken copies also fail three or four balance criteria. Four games of the previous run (SMASH-PRO, in
[agent-gear-early.md](agent-gear-early.md)), re-scored with the new checker: cloud DeepSeek (ADS) 64/65, not playable
(falls through the ground); cloud Grok 4.7 (AM3) 64/65, playable; the earlier 27Cp game 59/65, not playable (three
characters cannot reach the platforms); 27Cb 2/65.

One row per unit: round 1 (polish run), round 2 (seeds 2 and 3) and the only scored unit of round 3. Every attempt,
with all 22 columns, is in [data/agent-gear-curve.csv](data/agent-gear-curve.csv).

| Unit | Score /65, delivery → final | Playable at the end | Context peak (highest attempt) | Prunings per attempt |
|---|---|---|---|---|
| C-pulido | 59 (start) → 63 → 61 | yes | 27582 | 10 / 10 |
| 27Cp-s2 | 36 → 61 | yes | 27752 | 9 / 9 |
| 27Cs-s2[^fault] | 55 → 60 → 62 | yes | 40020 | 0 / 0 / 0 |
| 27Cb-s2 | 2 → 2 → 2 | no | 6674 | 0 / 0 / 0 |
| 27Cp-s3 | 52 → 55 | yes | 27700 | 18 / 4 |
| 27Cs-s3 | 46 → 56 → 61 | yes | 40631 | 0 / 0 / 0 |
| 27Cb-s3 | 2 → 2 → 2 | no | 7039 | 0 / 0 / 0 |
| R3-query (round 3)[^fault] | 8 → 9 | no | 27289 | 1 / 0 |

In round 3 the three variants stayed at their first step because of a fault in the harness. With the checker fixed
they score R3-map 7, R3-query 9 and R3-none 2 of 65.

Every 27Cb attempt is one reply of 16,000 tokens cut at the length limit[^cb]. Still failing at the end: three or four
balance criteria in every playable unit; also "heavy knockback" (polish run, 27Cp seed 3), "zoner range" (27Cp seed 2),
and knockback scaling for all four characters plus one combo (27Cp seed 3). 27Cb fails all but 2.

Analyzer repetition (2026-11-04, six units; all columns in [data/agent-gear-analyzer.csv](data/agent-gear-analyzer.csv),
tokens in [data/agent-gear-analyzer-tokens.csv](data/agent-gear-analyzer-tokens.csv)):

| Unit | Score /65 (delivery → final) | Playable | Delivery steps done | Valid unit (≥ 80 %) | Prunings | Analyzer calls / tokens |
|---|---|---|---|---|---|---|
| R3b-planner-s2 | 24 → 24 | no | 9/10 | yes | 20 | 33 / 50049 |
| R3b-query-s2 | 34 → 34 | no | 9/11 | yes | 18 | 20 / 40212 |
| R3b-none-s2 | 37 → 37 | no | 12/13 | yes | 27 | 0 / 0 |
| R3b-planner-s3[^fault] | 2 → 2 → 2 | no | 1/8 | no | 3 | 8 / 0 |
| R3b-query-s3 | 58 → 58 | no | 6/9 | no | 18 | 20 / 69674 |
| R3b-none-s3 | 51 → 54 | no | 9/13 | no | 22 | 0 / 0 |

A unit counts only if its delivery finished at least 80 % of its plan's steps, a rule declared before the run. The
planner of R3b-planner returned a valid code selection in 15 of 16 steps (the rule would have voided the arm above 30 %
invalid). The executor got the selected code back after a pruning 29 times.

## What this shows (interpretation)

- With the plan/step structure the local pair reached a playable game in 4 of 4 units; the final scores were 61, 55,
  62 and 61. Without it, no game file was written (each attempt was one 16,000-token reply cut at
  the length limit).
- Without pruning the run works but lives at the context limit: peaks of 35,276 to 40,631 tokens of 40,960, and every
  27Cs attempt ended by giving up or overflowing. Structure + pruning peaked at 27,752.
- The polish run fixed the heavy character's jump (59 → 63, playable) and then lost 2 points to regressions (61).
- The repetition no longer blocked: deliveries finished 67 % to 92 % of their steps, except R3b-planner-s3 (1 of 8).
- R3b-none is 27Cp under another name, and its seed-2 final was 37 against 61 for 27Cp in round 2. Their deliveries
  scored alike (37 and 36); what differed was the time left for correcting. Same metric: the delivery took 152.7 agent
  minutes against 86.1, which left 24.7 minutes of correction against 91.1. Why the delivery was slower is not known.

## What it does not show

- Whether pruning helps on tasks longer than the context. This task fitted in 40,960 tokens.
- Anything about the analyzer. With n = 1 valid unit per arm the seed-2 finals (24, 34, 37) are not a verdict, and the
  80 % rule excluded all of seed 3, including R3b-query-s3 (58) and R3b-none-s3 (54), whose deliveries were cut by the
  clock.
- R3b-planner-s3 (2/65) is not an analyzer result: its delivery ruminated four replies of 16,000 tokens, needed 4
  rescues and ended after one shell call, before any file existed.

## Limits

- Two seeds at most per arm, one task, one plan per unit.
- The 3-hour cap mixes machine speed with the quality of the harness; model swaps took 28 to 167 s per attempt
  (column `model_load_s` of the CSV).
- The checker, its reference game and the thresholds of the new criteria (120 and 60 ticks, 40 px per 10 s) were chosen
  by the AI assistant and checked only against three broken copies.
- Two frame-time criteria depend on the machine's load during the run.
- The round-3 harness differed from 27Cp in several ways (planner temperature 0.2, no end guard, no director, quick
  checks between steps), so round 3 against 27Cp mixes all of them.

[^fault]: Partly ended by the harness fault; see [Correction (2026-11-07)](#correction-2026-11-07).
[^cb]: After 0 to 2 short shell commands; see [Correction (2026-11-07)](#correction-2026-11-07).
