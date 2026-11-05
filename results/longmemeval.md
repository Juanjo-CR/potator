# Do the 5 most relevant whole sessions answer LongMemEval as well as the full history?

2026-10-05 · Pre-registration: [longmemeval-exam-200.md](../docs/preregistrations/longmemeval-exam-200.md) · Setup:
[setup.md](../docs/setup.md)

## Result

The author's target (top-5 sessions ≥ 88 %, first judge, truncated answer = failure) was not met: 167/200 = 83.5 %. The
full history scored 155/200 (77.5 %), and the difference is not significant (McNemar p = 0.23). What holds is the same
accuracy with about 13 % of the tokens (15,078 against 116,081 per question). The prediction written before the run by
the AI assistant (80-83 %, above the full history, far above the last 16k tokens, below the oracle, the two-block
variant within 3 points) was met almost exactly.

## Setup

- 200 sealed questions of LongMemEval (S file): the 240 of an earlier study minus the 40 of the pilot.
  Never used before this run.
- Reader `rapido-128k`, temperature 0, seed 42, 3,000 output tokens; a truncated answer was asked again once with
  8,000, kept separately. Hence two scoring rules: "truncated = failure" and "after retry".
- Retrieval: every turn split into pieces (paragraphs above ~400 tokens, with date and speaker) → embeddings, top 50
  → Qwen3-Reranker-0.6B → sessions ranked by their best piece → the best 5, whole.
- Judges: DeepSeek V4.1 Flash (first) and Qwen3.8 Flash, official LongMemEval judge prompt. Judge cost of the three new
  arms: $0.0381.
- These numbers come from the lab's LongMemEval scripts (whole-session retrieval over a finished history). The proxy in
  this repository applies the idea to live conversations; its own results are in
  [long-session-neutral.md](long-session-neutral.md).

## Arms

| Plain name | What it is |
|---|---|
| full history | the whole history, about 116k tokens |
| oracle | only the sessions that hold the evidence (an upper bound) |
| top-5 sessions (N5) | the 5 best sessions, whole, in date order (primary arm) |
| top-5 in two blocks (BLOQ) | the same 5 sessions split by reranker score (≥ 0.5 or below) and labelled |
| last 16k tokens (R16) | the most recent sessions up to 16,000 tokens, no search |

## Numbers

| Arm | Rule | First judge (95 % Wilson CI) | Second judge | Both agree |
|---|---|---|---|---|
| full history | truncated = failure | 155/200 (77.5 %, 71.2-82.7) | 151/200 (75.5 %) | 149/200 |
| full history | after retry | 160/200 (80.0 %, 73.9-85.0) | 159/200 (79.5 %) | 157/200 |
| oracle | truncated = failure | 185/200 (92.5 %, 88.0-95.4) | 185/200 (92.5 %) | 183/200 |
| oracle | after retry | 186/200 (93.0 %, 88.6-95.8) | 186/200 (93.0 %) | 184/200 |
| top-5 sessions | truncated = failure | 167/200 (83.5 %, 77.7-88.0) | 165/200 (82.5 %) | 165/200 |
| top-5 sessions | after retry | 168/200 (84.0 %, 78.3-88.4) | 165/200 (82.5 %) | 165/200 |
| top-5 in two blocks | truncated = failure | 164/200 (82.0 %, 76.1-86.7) | 164/200 (82.0 %) | 163/200 |
| top-5 in two blocks | after retry | 165/200 (82.5 %, 76.6-87.1) | 165/200 (82.5 %) | 164/200 |
| last 16k tokens | both rules | 45/200 (22.5 %, 17.3-28.8) | 45/200 (22.5 %) | 44/200 |

Paired comparisons (McNemar, first judge, after retry):

| Pair | Only the first right | Only the second right | p |
|---|---|---|---|
| top-5 sessions vs full history | 21 | 13 | 0.2299 |
| top-5 sessions vs last 16k tokens | 127 | 4 | < 0.0001 |
| top-5 sessions vs oracle | 7 | 25 | 0.0027 |
| top-5 sessions vs two blocks | 7 | 4 | 0.5465 |

By question group (first judge, after retry; the groups overlap):

| Group (n) | Full | Oracle | Top-5 | Two blocks | Last 16k |
|---|---|---|---|---|---|
| knowledge update (63) | 55 | 62 | 61 | 60 | 24 |
| multi-session (108) | 81 | 96 | 82 | 80 | 14 |
| abstention (15) | 10 | 12 | 12 | 12 | 15 |
| count or sum (59) | 42 | 53 | 39 | 40 | 1 |
| most recent value (57) | 50 | 56 | 55 | 54 | 19 |
| temporal (15) | 12 | 14 | 14 | 13 | 3 |
| other (54) | 46 | 51 | 48 | 46 | 7 |

| Arm | Mean context tokens | Mean time | Truncated (first try / after retry) |
|---|---|---|---|
| full history | 116,081 | 72.3 s | 17 / 5 |
| oracle | – | – | 2 / 0 |
| top-5 sessions | 15,078 | 15.7 s | 4 / 1 |
| top-5 in two blocks | 15,084 | 15.7 s | 4 / 0 |
| last 16k tokens | 14,495 | 14.3 s | 6 / 2 |

The 5 retrieved sessions held all the evidence sessions in 182 of 200 questions; 425 of the 448 evidence sessions were
retrieved (94.9 %).

## What this shows (interpretation)

- Retrieval of whole sessions keeps the full history's accuracy with about 13 % of its tokens and a fifth of its time.
- The gap to the oracle sits in counting and summing questions, the only group where the top 5 scored below the full
  history (39 against 42 of 59).
- The last 16k tokens "win" every abstention (15 of 15) because with little evidence the reader declines to answer,
  and collapse everywhere else.

## What it does not show

- That retrieval beats the full history: p = 0.23.
- Anything about the live proxy, which retrieves blocks of turns, not dated sessions.
- Anything about other readers: one local model, one run.

## Limits

- The pre-registration was committed to the lab repository together with the results; only the file's timestamp
  (13:11, before the generation) shows the freeze time.
- The reader's GPU placement on that day is not recorded.
- The full-history and oracle answers came from an earlier batch; only their 19 truncated answers were retried for
  this run.
