# Do cloud models read long contexts better than the local ones, on the same inputs?

2026-09-27 and 2026-10-23 · Pre-registration: none recorded for the first run; the second was declared in a lab file
that is not published (it set no bar) · Setup: [setup.md](../docs/setup.md)

## Result

Neither run set a bar, so neither passes or fails. On 40 LongMemEval questions DeepSeek V4.1 Flash as reader scored
33/40 (82.5 %) with the full history and 32/40 (80 %) with the oracle. The local reader on the same questions scored
30/40 and 38/40. On the six role-play prompts of the hand-played session, three samples each, the cloud readers scored 13
(DeepSeek), 10 (Qwen3.8 Flash) and 8 (Claude Sonnet 5.5, blind) of 18, against 12 and 13 for the two local readers in
earlier runs. None of the differences is distinguishable from noise.

## Setup

- LongMemEval pilot (2026-09-27): the 40 pilot questions, full history and oracle. Reader DeepSeek V4.1 Flash through
  OpenRouter, served by DeepInfra (not the DeepSeek API; see [setup.md](../docs/setup.md)), temperature 0, seed 42,
  3,000 output tokens, the official prompt. Judges: DeepSeek V4.1 Flash and Qwen3.8 Flash. Cost: $0.7219 to generate,
  $0.726 with the judging.
- Role-play prompts (2026-10-23): the six prompts that the proxy built for the first story-headers pass of `rapido` on
  the hand-played role-play session, not published ([long-session-role.md](long-session-role.md)), about 20,000 tokens
  each, sent unchanged. DeepSeek and Qwen through OpenRouter with `rapido`'s sampling (temperature 0.95, top-p 0.95,
  reasoning effort medium, 11,991 output tokens). Claude through `claude -p` in a new empty folder, with every tool,
  setting source, plugin, MCP server and memory turned off. Checker: string match against the keys of each turn. Cost:
  OpenRouter $0.144; Claude $0.909 at list price, paid by the subscription.

## Arms

| Plain name | What it is |
|---|---|
| full history | LongMemEval: the whole history in the prompt |
| oracle | LongMemEval: only the evidence sessions |
| cloud reader | DeepSeek V4.1 Flash, Qwen3.8 Flash or Claude Sonnet 5.5 on the same prompts |
| local reader | `rapido-128k` (LongMemEval); `rapido` and `atomic` (role-play, earlier runs) |

## Numbers

LongMemEval, 40 questions:

| Reader | Judge | Full history | Oracle |
|---|---|---|---|
| DeepSeek V4.1 Flash | DeepSeek V4.1 Flash | 33/40 (82.5 %) | 32/40 (80.0 %) |
| DeepSeek V4.1 Flash | Qwen3.8 Flash | 32/40 (80.0 %) | 32/40 (80.0 %) |
| `rapido-128k` | DeepSeek V4.1 Flash | 30/40 (75.0 %) | 38/40 (95.0 %) |
| `rapido-128k` | Qwen3.8 Flash | 29/40 (72.5 %) | 38/40 (95.0 %) |

The two judges agreed on 79 of 80 answers of the DeepSeek reader. Counted for this publication from the judge file,
question by question: the oracle's 8 failures are 3 answers cut at 3,000 tokens with no visible text (bf659f65,
3a704032, 5a7937c8), 3 failed abstentions (031748ae_abs, a96c20ee_abs, 6aeb4375_abs) and 2 wrong answers (46a3abf7,
830ce83f). The full history's 7 failures are 4 cut answers, 2 failed abstentions and 1 wrong answer. DeepSeek cut 7 of
80 answers at the limit; `rapido-128k` cut 1.

Role-play, six turns, three samples each (OK = all keys present, not cut):

| Reader | OK of 18 | Fisher against `rapido` (two-sided) |
|---|---|---|
| `rapido` (earlier run, its own history) | 12 | – |
| `atomic` (earlier run, its own history) | 13 | – |
| DeepSeek V4.1 Flash | 13 | p = 1.0 |
| Qwen3.8 Flash | 10 | p = 0.73 |
| Claude Sonnet 5.5, blind | 8 | p = 0.32 |

DeepSeek against Claude: p = 0.18. In all six prompts the fact was in the prompt, inside the memory.

## What this shows (interpretation)

- With DeepSeek reading, the full history did as well as the oracle (82.5 against 80 %); with the local reader the
  oracle was 20 points ahead. The local model's drop on 116k-token histories does not show up in this cloud model.
- The oracle's 80 % for DeepSeek is mostly answers cut at the token limit and abstentions, not misread evidence.

## What it does not show

- That any reader is better on role-play: 18 samples per reader, no difference above noise.
- Claude's ability as such: it got a plain-text transcript after Claude Code's own system prompt, with default
  sampling that cannot be set.
- The official DeepSeek API: the reader ran on a third-party provider through OpenRouter.

## Limits

- The local role-play scores come from earlier runs in which, from the second turn on, the history held the local
  reader's own answers; the cloud readers got the six prompts of one pass. The comparison is approximate.
- 40 questions and 6 turns. The LongMemEval pilot has no recorded pre-registration.
- OpenRouter chose DeepSeek's provider in the role-play run (9 calls each to two providers).
