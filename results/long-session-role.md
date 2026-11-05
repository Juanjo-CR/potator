# In a long role-play, which search brings an old fact back, and does the reader use it?

2026-10-08 to 2026-10-19 · Pre-registration: [role-gear.md](../docs/preregistrations/role-gear.md) for the first run;
the later runs were declared in lab files that are not published · Setup: [setup.md](../docs/setup.md)

## Result

No run with a bar passed it except one, at the minimum. The role gear with embeddings and no reranker answered 17 to 18
of 21 facts against a bar of 19. On the same synthetic session, search by exact words (BM25) put the needed scene in the
prompt far more often than embeddings (35 of 60 turns against 2 of 60), but two later levers failed their bars: ten
blocks instead of five (+3 turns with the fact, +5 required) and a sentence asking the reader to abstain. On a
hand-played role-play session (not published), headers that mark the memory as past events reached 4 of 6 correct
answers (bar 4); the check with three passes per arm gave +3 over the old headers, short of the +4 required. A second
local reader scored 13 of 18 against a bar of 16.

## Setup

- Synthetic session: the one of [long-session-neutral.md](long-session-neutral.md) (118k tokens). New questions for
  each run, about scenes never used before, asked three ways: with the exact name, half-remembered, and without any
  content word of the scene. The questions were written by the AI assistant after reading the scenes.
- Hand-played session: a hand-played role-play session (not published), served through the proxy and already pruned
  by it. The six test turns ask about messages 3 to 39 and were written by the AI assistant from the earlier chat.
- Reader `rapido` unless said otherwise. Every run: blocks of 2,500 tokens, 5 blocks (10 in one arm), query = the last
  message, no reranker.
  - Role gear (10-08): 32,000-token window with 3,000 kept for the answer, "turn by turn" policy, temperature 0, seed 42.
  - BM25 runs on the synthetic session (10-10, 10-11): 65,536-token window, 8,000 output tokens, batch policy,
    reasoning on, temperature 0, seed 42.
  - Hand-played session (10-19): 32,000-token window with 8,000 kept for the answer, batch policy, the client's sampling
    (temperature 0.95, top-p 0.95, reasoning effort medium).
- Checker: string match against pre-written keys; no model judges.
- Memory headers: every run before the story-headers arm used the `conversation` style ("[Retrieved memory]",
  "[turns a-b]"); the fix of 2026-10-19 introduced the `story` style. Every BM25 run ignored the session's speaker
  and scene labels (`[search] extra_stopwords` in [examples/role-play.toml](../examples/role-play.toml)).

## Arms

| Plain name | What it is |
|---|---|
| `rapido` / `rapido`, reasoning off / `denso-38` (R0 / R1 / R2) | the reader, with embeddings and no reranker |
| embeddings / BM25 | search by meaning or by exact words (`search.method`) |
| BM25 over words / over character trigrams (V0 / V2) | `bm25` / `bm25_trigrams` |
| BM25, 5 blocks / 10 blocks (C5 / C10) | `n_blocks` 5 or 10 |
| plain headers / story headers (old / new code) | the memory headers before and after the 2026-10-19 fix, which also drops a user line left without its reply at the end of a block |

## Numbers

Synthetic session (search):

| Date | Question | Bar | Result | Met? |
|---|---|---|---|---|
| 10-08 | role gear: embeddings, no reranker, 21 facts | ≥ 19/21 | 17/21, 18/21, 18/21 | no |
| 10-10 | BM25 against embeddings, ranking only | none | see below | – |
| 10-10 | BM25 against embeddings with the reader, 60 turns each | none | scene in the prompt 35 vs 2; right 31 vs 6 | – |
| 10-11 | BM25 over words against trigrams, 60 turns each | none | right 38 vs 39 (p ≥ 0.45) | – |
| 10-11 | 10 blocks instead of 5, 60 turns each | +5 turns with the fact and ≥ 85 % right with it | +3; 82.9 % | no |
| 10-11 | a sentence asking to abstain when the fact is missing | invented answers halved (≤ 13 of 28) | 23 of 28 | no |

Hand-played session (game):

| Date | Question | Bar | Result | Met? |
|---|---|---|---|---|
| 10-19 | plain headers, 6 turns | none | fact in the prompt 6/6; right 2/6 | – |
| 10-19 | story headers, 6 turns | ≥ 4/6 | 4/6 | yes, at the minimum |
| 10-19 | story against plain headers, 3 passes of 6 turns | +4 of 18 | 12/18 vs 9/18 (+3) | no |
| 10-19 | `atomic` as reader, 3 passes of 6 turns | ≥ 16/18 and first word ≤ 2 × `rapido` | 13/18 | no |

Role gear with embeddings and no reranker (21 facts; rules in the system prompt, of 18):

| Reader | Facts | Over valid answers | Truncated | Rules in the system prompt | First word (median) |
|---|---|---|---|---|---|
| `rapido` | 17/21 | 17/20 | 1 | 18/18 | 11.1 s |
| `rapido`, reasoning off | 18/21 | 18/21 | 0 | 8/18 | 11.1 s |
| `denso-38` | 18/21 | 18/21 | 0 | 17/18 | 14.0 s |

The prediction written before the run (by the AI assistant) said 18/18 rules for all three readers; reasoning off
followed 8. The same three facts failed for all three readers (two with their scene missing from the prompt).

Ranking only (2026-10-10): a needed scene in the top 5 blocks, for 18 game turns of an earlier 50-turn continuation,
15 facts and 18 rule turns:

| Queries | Embeddings | BM25 | Both fused (RRF) |
|---|---|---|---|
| game turns (18) | 12 | 17 | 15 |
| facts (15) | 13 | 10 | 10 |
| rule turns (18) | 1 | 3 | 2 |

Five blocks against ten (2026-10-11, 60 turns each):

| Arm | Scene in memory | Fact in the prompt | Right | Right with the fact | Right without it |
|---|---|---|---|---|---|
| BM25, 5 blocks | 33 | 32 | 44 | 31 | 13 |
| BM25, 10 blocks | 37 | 35 | 38 | 29 | 9 |

By the way of asking, with 5 blocks the fact reached the prompt for 19 of 20 exact names and 1 of 20 questions without
a shared word. The 50-turn continuation of 2026-10-08 (embeddings, no bar): of 24 turns that needed an old scene, 8 were
answered correctly.

## What this shows (interpretation)

- On this session BM25 finds names and places that embeddings miss: in a diagnosis run, the player's own turns took
  most of the top embedding slots (46 of the 50 pieces with the highest mean cosine were player turns).
- When BM25 brings the fact, the reader mostly uses it (31 of 32 with 5 blocks). The weak point is the question that
  shares no word with the scene.
- On the hand-played session the fact was always in the prompt (6 of 6), inside the memory; the misses were in how the reader
  used it. In 3 of the 6 first answers it replied to the memory's last line instead of the current message, which is
  what the story headers address.

## What it does not show

- That the story headers fixed it: +3 of 18 is short of the bar, and Fisher's test gives p = 0.50 (two-sided).
- Whether `atomic` is fast enough: its time measurement was invalid (the harness loaded `rapido` on every turn).
- The final configuration on the 21 facts and the rules: that run was declared and never reported.

## Limits

- One synthetic session written for the tests, and one hand-played session; questions and keys written by the AI assistant.
- Six turns, or three passes of six, at temperature 0.95: one answer is noise.
- The values of [examples/role-play.toml](../examples/role-play.toml) are those of the story-headers run on the
  hand-played session (4/6), not a tuned optimum.
