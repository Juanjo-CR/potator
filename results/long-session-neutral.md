# Can the proxy answer 19 of 21 fact questions on a 118k-token session through a 32k window?

2026-10-07 · Pre-registration: [long-session-neutral.md](../docs/preregistrations/long-session-neutral.md) and its
[execution log](../docs/preregistrations/long-session-neutral-log.md) · Setup: [setup.md](../docs/setup.md)

## Result

The bar was not met: the primary arm (memory before recent turns) answered 15 of 21 facts, against a bar of 19 and a
prediction (by the AI assistant) of 20. The second condition held: plain truncation answered 5 of 21, clearly below
(McNemar p = 0.0063). So the acceptance test as a whole was not passed. Rules given at the start of the conversation
were followed in 0 of 18 turns by every arm; the same rules in the system prompt, 18 of 18. One cost result held:
fixing the recent window and cutting it in one go ("batch") cut the median tokens reprocessed per turn by 55 % when the
memory sits right before the last message.

## Setup

- Data: one synthetic role-play session, 210 scenes, 1,762 alternating messages, 118,089 tokens. 23 fact questions,
  2 of them defective and excluded, so 21; 18 rule turns and 2 controls.
- Reader `rapido`, temperature 0, seed 42, 3,000 output tokens; an answer cut at the limit counts as a failure (the
  retries with 8,000 tokens are secondary data).
- Proxy: 32,000-token window with 3,000 kept for the answer, blocks of 2,500 tokens, 5 blocks, query = the last
  message, recent policy "turn by turn" in the accuracy tests, embeddings + reranker. Memory headers: the default
  `conversation` style ("[Retrieved memory]", "[turns a-b]").
- Checker: string match against pre-written keys; no model judges. One run per condition.

## Arms

| Plain name | What it is |
|---|---|
| plain truncation (A) | the newest messages that fit in 29,000 tokens, sent straight to the model |
| memory before recent turns (B1) | the proxy, `memory.position = "before_recent"` (primary) |
| memory before the last message (B2) | the proxy, `memory.position = "right_before_last_message"` |
| 128k window (C) | the whole session in `rapido-128k`, measured on 2026-09-27: 21/21 facts, 18/18 rules |

## Numbers

Facts (invalid = failure; beginning 7, middle 6, end 6, primacy 2):

| Arm | Total (95 % CI) | Beginning | Middle | End | Primacy | Invalid |
|---|---|---|---|---|---|---|
| plain truncation | 5/21 (11-45 %) | 0/7 | 0/6 | 5/6 | 0/2 | 9 |
| memory before recent turns | 15/21 (50-86 %) | 6/7 | 5/6 | 4/6 | 0/2 | 4 |
| memory before the last message | 15/21 (50-86 %) | 6/7 | 5/6 | 3/6 | 1/2 | 4 |

McNemar against plain truncation: memory before recent turns 11 against 1 discordant pairs, p = 0.006348; memory
before the last message 12 against 2, p = 0.01294.

Was the fact's scene in the prompt?

| Arm | Retrieved as memory | In the recent window | In neither | Right with the scene | Right without it |
|---|---|---|---|---|---|
| plain truncation | – | 6 | 15 | 5/6 | 0/15 |
| memory before recent turns | 12 | 6 | 3 | 15/18 | 0/3 |
| memory before the last message | 12 | 6 | 3 | 15/18 | 0/3 |

Rules followed (of 18; controls without a false positive, of 2):

| Arm | Rules in the system prompt | Rules at the start of the first message | Controls |
|---|---|---|---|
| plain truncation | 18/18 | 0/18 | 2/2 and 2/2 |
| memory before recent turns | 18/18 | 0/18 | 2/2 and 2/2 |
| memory before the last message | 18/18 | 0/18 | 2/2 and 2/2 |

One answer was invalid: memory before the last message, rules at the start of the first message.

Time to first word per turn (median, first request of each conversation excluded):

| Arm | Time to first word | Proxy assembly | Model prefill | First requests (with indexing) |
|---|---|---|---|---|
| plain truncation | 0.3 s | 0.0 s | 0.2 s | 1 s, 22 s, 0 s |
| memory before recent turns | 25.1 s | 2.5 s | 20.4 s | 77 s, 70 s, 68 s |
| memory before the last message | 13.6 s | 2.6 s | 9.2 s | 70 s, 69 s, 68 s |

Reranker cold against warm (three probes): assembly 4.08 s against 3.16 s on average, a load of 0.77 s on average.

Thirty turns with the window full, four conditions (all columns in
[data/long-session-neutral-replay.csv](data/long-session-neutral-replay.csv)):

| Memory position | Recent policy | Turns | Median tokens reprocessed | Turns with cache reuse | First word (median) |
|---|---|---|---|---|---|
| before recent turns | batch | 29 | 22,635 | 0 | 19.9 s |
| before recent turns | turn by turn | 30 | 29,192 | 0 | 24.3 s |
| before the last message | batch | 30 | 13,064 | 30 | 12.7 s |
| before the last message | turn by turn | 30 | 29,171 | 3 | 24.1 s |

Before the last message, batch against turn by turn: 29,171 → 13,064 (-55 %), Wilcoxon p = 2.561e-06, over the
declared rule (≥ 30 % and p ≤ 0.05). One turn of the first condition came back without timings, hence 29 turns.

Of the 19 invalid answers retried with 8,000 tokens, 1 became correct (plain truncation, fact 15) and 5 hit the limit
again.

## What this shows (interpretation)

- When the scene reached the prompt the reader answered 15 of 18; with it missing, 0 of 3. Each proxy arm also had 4
  answers cut at the token limit, all counted as failures.
- A rule stated once at the start of a conversation is not found by ordinary turns: the block holding it was retrieved
  in 0 of 18 rule turns. Rules belong in the system prompt.
- Putting the memory before the last message lets llama.cpp reuse the system prompt and recent turns; with the batch
  policy it reused a cached prefix on all 30 turns.

## What it does not show

- Retrieval with ordinary turns as queries: the 21 fact questions are explicit questions, the easy case. Only the 18
  rule turns test ordinary turns, and they failed.
- The accuracy of the batch policy: accuracy was measured with "turn by turn" only.

## Limits

- One synthetic session, one run per condition; a difference of one question is noise.
- The budget counts message text, not the chat template: the real prompts were about 1,000 to 2,200 tokens over 32,000.
- Plain truncation is a direct client, not the proxy with its memory off.
- `config.toml` defaults to the memory before the last message and the batch policy, both chosen after this run; the
  run itself used "before recent turns" and "turn by turn".
