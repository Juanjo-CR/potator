<a id="english"></a>
**English | [Español](#espanol)**

# Potator

Context pruning proxy for local LLMs: keep long sessions inside a small context window.

- 15/21 facts recalled against 5/21 with plain truncation (118k-token session, 32k window).
- 55 % fewer tokens reprocessed per turn (median over 30 turns, batch against turn-by-turn recent policy,
  p = 2.6e-6).
- LongMemEval (200 questions): 83.5 % with 13 % of the tokens against 77.5 % with the full history, a statistical tie
  (p = 0.23). Measured on the lab's retrieval pipeline, not on this proxy.
- Agent mode (one task, two seeds): 2.0 of 65 without Potator, 61.5 with its structure only, 58.0 with structure plus
  pruning. Pruning itself showed no advantage.

## November benchmarks

Lab runs of 2026-11-08 to 2026-11-19 with the agent setup of [`docs/setup.md`](docs/setup.md): the 27B planner
(`denso-38`, reasoning effort "medium") and the Coder (IQ1_M) as executor. Every figure gives its sample, seeds and
p value, or says "no contrast" when no test was run. Rows in [`results/data/`](results/data/): one CSV per block.
These runs come from the lab harness, not from `potator/agent/`.

**a. Executor reasoning effort, low against xhigh** ([november-effort.csv](results/data/november-effort.csv))

33 micro-tasks (23 with a known trap, 10 controls), 32k window, caps of 20,000 tokens and 10 minutes, the same plan
per seed for both levels.

- Tests passed: low 95/99, xhigh 93/99; n = 99 per level (33 tasks × seeds 7, 13, 21); exact McNemar over
  task-seed pairs p = 0.69 (4 pairs only low, 2 only xhigh).
- Traps taken (tasks with a known trap): low 2/69, xhigh 5/69; n = 69 per level, seeds 7, 13, 21; no contrast.
- Reasoning tokens per run: low 1,958, xhigh 4,465 (56 % fewer); n = 99 per level, seeds 7, 13, 21; no contrast.
- Output tokens per run (reasoning + answer): low 3,772, xhigh 7,240 (48 % fewer); n = 99, seeds 7, 13, 21;
  no contrast.
- Agent minutes per run: low 2.73, xhigh 4.05 (33 % fewer); n = 99, seeds 7, 13, 21; no contrast.
- **Caution:** xhigh was run on another day (2026-11-17, the first phase of the same bench, rescored with the tests of
  2026-11-18) and hit a token or time cap in 7 of 99 runs; low hit none. The capped xhigh runs were cut short, so
  their tokens and minutes are lower than they would have been. Reasoning tokens are counted with the executor's
  vocabulary on the reasoning text the server returns, not taken from `usage`.

**b. Long tasks — EXPLORATORY: 4 runs per arm, 1 seed** ([november-long-tasks.csv](results/data/november-long-tasks.csv))

4 tasks (django, sphinx, sympy, pytest) with 6 injected bugs each, caps of 150,000 tokens and 90 minutes, sampling
seed 7. Arms: P (Potator pruning, 16k window), FIFO (drop the oldest turns, 16k), H64 (no pruning, 64k window).

- Bugs fixed: P 24/24, FIFO 24/24, H64 24/24; n = 4 runs per arm (1 per task), seed 7; no contrast.
- Files read again after their earlier read was pruned: FIFO 88 (141,603 tokens), P 36 (33,035 tokens); n = 4 runs
  per arm, seed 7; no contrast. H64 does not prune: 0.

**c. Negative results** ([november-analyzer.csv](results/data/november-analyzer.csv),
[november-long-tasks.csv](results/data/november-long-tasks.csv))

A code analyzer that puts the relevant code in the executor's context did not resolve more bugs. 20 tasks with one
injected bug each (6 SWE-bench repositories), 32k window, caps of 60,000 tokens and 35 minutes. Arms: no-analyzer,
planner-picked (the planner reads a repository map and picks the code) and query-picked (the code is picked by a
search on the step).

- First run, with a date leak (the mutated file was newer than the rest of the repository, and an executor could
  find it by date): no-analyzer 14/20, planner-picked 12/20, query-picked 14/20; n = 20 per arm, seed 7; exact
  McNemar p = 0.69 (no-analyzer against planner-picked), 1.0 (against query-picked), 0.69 (planner-picked against
  query-picked).
- Same runs without the 4 that reached the file by its date: no-analyzer 11, planner-picked 12, query-picked 13 of 20;
  n = 20 per arm, seed 7; no contrast (a correction made afterwards).
- Clean rerun, leak fixed (0 runs reached the file by date): no-analyzer 25/40, query-picked 23/40; n = 40 per arm
  (20 tasks × seeds 7, 13); no contrast: the pre-registered test was run only if query-picked resolved more, so the
  arm was dropped (4 pairs only no-analyzer, 2 only query-picked).
- P2 (P whose step report also lists the edits seen by git and the executor's findings, verbatim): 18/24 bugs on the
  long tasks of block b; n = 4 runs, seed 7; no contrast. All 6 missing bugs come from one run (django): the
  executor closed the final phase with an empty diff. Rereads after pruning: 20 (24,821 tokens).

**What these data do not show**

- That low reasoning is as accurate as xhigh: p = 0.69 with 6 discordant pairs means no difference was seen, not
  that there is none. The two levels did not run on the same day, and xhigh's caps cut its tokens and minutes.
- That the effort result holds outside these 33 short tasks, with another executor or with other plans.
- That P, FIFO and H64 fix long tasks equally well, or that FIFO rereads more than P as a property of the arm: 4 runs
  per arm, one seed, no dispersion and no test.
- That P2 is worse than P: its 6 missing bugs come from a single run.
- That the analyzer helps or hurts: no pair reaches p < 0.05, the first run had the date leak, the corrected figures
  are a subtraction made afterwards, and in the clean rerun query-picked resolved fewer than no-analyzer.
- That the first analyzer run and the clean rerun measure the same thing: the snapshot changed, the clean rerun added
  a seed and dropped planner-picked. Only seed 7 repeats: no-analyzer 14 (11 without the date route) then 13;
  query-picked 14 (13) then 12.

## Quick start

With an OpenAI-compatible server running (here Ollama; other servers in [`examples/`](examples/)):

```sh
python3 -m venv .venv && .venv/bin/pip install -e .
.venv/bin/potator check --config examples/ollama.toml    # tests every endpoint, explains problems
.venv/bin/potator serve --config examples/ollama.toml    # then point your client at http://127.0.0.1:8100/v1
```

Potator is a proxy that sits between a chat client and any OpenAI-compatible server (llama.cpp, Ollama, LM Studio,
vLLM, OpenRouter, DeepSeek). When a conversation no longer fits the model's window, it rebuilds the prompt from the
recent turns plus the old turns that best match the last message, using their original text, never a summary.
It is for people who run long chats or role-play on local models with small windows, and for agent experiments.

```mermaid
flowchart LR
    C[Your client] -->|chat request| P[Potator proxy]
    P -->|prompt fits| M[Model server]
    P -->|too long: keep recent turns, retrieve old blocks| S[(Turn store)]
    S -->|embeddings or BM25, optional reranker| P
    P -->|rebuilt prompt| M
    M -->|reply| C
```

## Three gears

| Gear | For | Where | Status |
|---|---|---|---|
| Neutral | general chats | `config.toml` (embeddings, optional reranker) | measured with limits: its bar was not met |
| Role | long role-play | [`examples/role-play.toml`](examples/role-play.toml) (BM25, story headers) | measured with limits: one bar met at the minimum, others not |
| Agent | an agent that runs shell commands | `potator/agent/`, `[agent.*]` in `config.toml` | experimental, unevaluated: the measured results come from another harness |

## Results

All bars and predictions were written before each run; who wrote them is in each report. Details in
[`results/`](results/).

| Question | Bar | Result | Met? |
|---|---|---|---|
| [LongMemEval](results/longmemeval.md), the lab's retrieval pipeline (whole sessions), not this proxy: top-5 sessions, 200 questions | ≥ 88 % | 83.5 % using 13 % of the full history's tokens; full history 77.5 % (difference not significant, p = 0.23) | no |
| [Neutral gear](results/long-session-neutral.md): 21 facts, 118k-token session, 32k window | ≥ 19/21 | 15/21; plain truncation 5/21 | no |
| [Neutral gear](results/long-session-neutral.md): tokens reprocessed per turn, batch against turn by turn | ≥ 30 % less, p ≤ 0.05 | 55 % less, p = 2.6e-6 | yes |
| [Role gear](results/long-session-role.md): embeddings, three readers | ≥ 19/21 | 17/21 to 18/21 | no |
| [Role](results/long-session-role.md): BM25 against embeddings, 60 turns each | none | fact in the prompt 35 against 2; right 31 against 6 | – |
| [Role](results/long-session-role.md): 10 BM25 blocks instead of 5 | +5 turns with the fact, ≥ 85 % right | +3; 82.9 % | no |
| [Role](results/long-session-role.md): hand-played session, story headers, 6 turns | ≥ 4/6 | 4/6 | yes, at the minimum |
| [Role](results/long-session-role.md): story against plain headers, 3 passes | +4 of 18 | +3 (12 against 9) | no |
| [Cloud readers](results/cloud-readers.md): DeepSeek V4.1 Flash, 40 LongMemEval questions | none | full history 82.5 %, oracle 80 % (local: 75 %, 95 %) | – |
| [Cloud readers](results/cloud-readers.md): 6 role-play prompts, 3 samples each | none | DeepSeek 13, Qwen 10, Claude 8 of 18 (local: 12, 13) | – |
| [Early agent-gear runs](results/agent-gear-early.md): long task of a simulated server | ≥ 2/3, no overflow | 27B planner + 1.75-bit Coder executor completed the long task 3/3 (27B + 9B: 0/3); no full-history control | early indications, experimental |
| [Agent gear](results/agent-gear.md): structure + pruning, structure alone, no Potator; 2 seeds | structure alone within 3 points of structure + pruning, both above no Potator | 58.0, 61.5 and 2.0 of 65; context peak 27.7k with pruning against 35.3k–40.6k of 40.96k without | no: pruning was not seen to help |
| [Agent gear](results/agent-gear.md): local setup against cloud on the game | none | After one polish run the local setup reached 63/65, playable; Grok 4.7 (cloud) 64/65, playable; one game, one seed each | – |
| [Agent gear](results/agent-gear.md): does a code analyzer help? | > 3 points | one valid unit per arm | not measured |

## Known issue in earlier agent results

The lab harness behind the agent results had the fault fixed in 0.1.1
([issue #1](https://github.com/Juanjo-CR/potator/issues/1)): a tool call cut at a length limit stayed in the history,
and llama.cpp then refused every later request with HTTP 500. In the game benches it ended 6 of the 8 given-up runs:
two correction passes of 27Cs-s2, two of R3b-planner-s3 ([agent-gear.md](results/agent-gear.md)) and two of 27Cp
in SMASH-PRO ([agent-gear-early.md](results/agent-gear-early.md)). The simulated-server benches and Smash Pixel hold no
cut tool call. No number was removed; each report marks the affected cells, and the CSVs in `results/data/` flag the
affected rows in a column `issue_1`. The 2.0/65 of no Potator does not come from this fault: its runs hold no cut tool
call. That arm had no rumination rescue either (the lab harness gave it only to the arms with structure,
`agente.py:411`), so "both above no Potator" compares structure plus rescue against neither. H2 is still not met:
pruning did not raise the score (58.0 with pruning, 61.5 with structure alone).

## How it was measured

One machine with an RTX 5070 Ti (16 GB) and an RTX 3060 (12 GB), llama.cpp b10683 where recorded. Local models:
Qwen3.6-35B-A3B (IQ4_XS) and Qwen3.8-27B variants; cloud models through OpenRouter. LongMemEval answers were judged
by DeepSeek V4.1 Flash and Qwen3.8 Flash with the benchmark's official prompt; every other test used string matching
against keys written before the run. Models, quantizations, windows, GPU placement, builds and every arm name:
[`docs/setup.md`](docs/setup.md).

## Differences from the measured setup

- The rule that a memory block never ends on a user turn left without its reply came with the story headers (lab
  commit 3fcc69a, 2026-10-19). It now also applies to the `conversation` style, whose header text is the measured one.
- `config.toml` ships with the reranker off, the memory before the last message and the batch policy. The neutral
  gear's 15/21 was measured with the reranker on, the memory before recent turns (arm B1) and turn by turn.
- Agent gear: the table under [Agent gear](#agent-gear-experimental-unevaluated) lists what `potator/agent/` includes,
  leaves out or does differently from the measured arm.

## What Potator does not do

- It may not save money with a cloud provider that caches prompt prefixes: once the history is pruned the prompt is
  rebuilt each turn, which can lose the cached prefix. No cost comparison is published.
- It does not understand the content. Retrieval is by similarity (embeddings, reranker) or exact words (BM25). A rule
  stated once at the start of a conversation was found in 0 of 18 ordinary turns; put rules in the system prompt.
- Only text and tool messages are handled (no images). A conversation is identified by the first line of its system
  prompt and its first user message.
- On servers without llama.cpp's `/tokenize` (Ollama, LM Studio, vLLM, cloud APIs) token counts are estimated at 4.5
  characters per token, a chosen value, not measured, plus a 30 % margin (`token_margin`). The margin is not a
  guarantee: keep `context` and `max_tokens` conservative.
- The proxy has no authentication; it is meant for `127.0.0.1`.
- The agent gear never runs commands itself and has not been evaluated.

## Configuration

One TOML file, [`config.toml`](config.toml), with a table per role:

| Table | Role | Needed by |
|---|---|---|
| `[models.reader]` | the chat model behind the proxy | the proxy |
| `[models.planner]` | writes the plan (optional: without it the run is cut into automatic steps) | agent gear |
| `[models.executor]` | runs the commands | agent gear |
| `[embeddings]`, `[reranker]` | search by meaning, re-ranking (both optional) | the proxy |

Each model has `base_url` (up to `/v1`), `model`, `context`, `max_tokens`, `api_key_env` and an optional `extra` table
of request parameters. Roles are independent: the planner can be in the cloud and the executor local. An unknown
setting is an error. Without embeddings old turns are searched by exact words (BM25), which needs no second server and
misses paraphrases.

| Server | Example | Tokens |
|---|---|---|
| llama.cpp | [`llama-cpp.toml`](examples/llama-cpp.toml) | exact (`/tokenize`) |
| Ollama | [`ollama.toml`](examples/ollama.toml) | estimated |
| LM Studio | [`lm-studio.toml`](examples/lm-studio.toml) | estimated |
| vLLM | [`vllm.toml`](examples/vllm.toml) | estimated |
| OpenRouter | [`openrouter.toml`](examples/openrouter.toml) | estimated |
| DeepSeek API | [`deepseek.toml`](examples/deepseek.toml) | estimated |
| cloud planner, local executor | [`mixed-cloud-planner-local-executor.toml`](examples/mixed-cloud-planner-local-executor.toml) | – |
| long role-play | [`role-play.toml`](examples/role-play.toml) | exact |

The measurements used llama.cpp servers only. The other examples follow each project's documented OpenAI-compatible
endpoint and were not tested here.

**API keys never go in the file.** A model names the environment variable that holds its key:

```toml
[models.reader]
base_url = "https://openrouter.ai/api/v1"
model = "deepseek/deepseek-v4.1-flash"
context = 64000
max_tokens = 2000
api_key_env = "OPENROUTER_API_KEY"   # then: export OPENROUTER_API_KEY=... in your shell
```

If a key, or anything that looks like one, is written in the file, Potator refuses to start and names the setting
without printing the value.

`potator check` connects to each endpoint, checks the key, that `model` is listed, that the server's context is at
least `context`, and that embeddings and reranker answer. It sends no chat request unless you add `--ping`.

## Agent gear (experimental, unevaluated)

```python
from potator.agent.runner import run_agent

result = run_agent("Install nginx and serve on port 8080", "config.toml", run_command=my_sandboxed_shell)
```

`run_command(cmd) -> (output, exit_code)` is yours, and it should run in a sandbox (a container without network, a
throwaway VM): the model can write any command. The published agent results ([results/agent-gear.md](results/agent-gear.md))
come from the lab's harness, which is not in this repository. `potator/agent/` implements the same design generically;
it is tested against fake servers and has never been run on a benchmark.

**Fixed in 0.1.1.** In 0.1.0 a tool call cut at the length limit, or one whose arguments were not JSON, was kept in the
history, and from then on llama.cpp answered every request with HTTP 500 ("Failed to parse tool call arguments as
JSON"), so the run died. Such a reply is now dropped without running it, the executor is told to write in smaller
chunks, and `run_agent` counts it in `truncated_calls`. Most of the measured agent results do not change. They come
from the lab's harness, which had the same fault; the runs it hit are listed in
[Known issue in earlier agent results](#known-issue-in-earlier-agent-results) (see also the
[later finding](results/agent-gear.md#later-finding-2026-11-06)).

| Piece of the measured arm (structure + pruning) | In `potator/agent/` |
|---|---|
| plan from the planner (`goal`, `requires`, `guidelines`, `expected`), validated | yes |
| a finished step replaced by a report built by a script, never by a model | yes |
| a step whose prompt passes `window - fat_margin` replaced by its report | yes |
| loop detector (no new entity in N calls, or the same error R times), then replan up to K times, then abandon | yes |
| error folders: an error touching the same entities as an earlier step's error gets that step's errors | yes |
| checklist closing every request: done and pending rows, failed commands not run again, pinned warning lines | yes |
| rumination rescue: one retry of a reply with no tool call that hits the length cap | yes |
| long outputs cut on entry, the original kept | yes |
| entity extraction | generic patterns (systemd, package managers, files, ports, HTTP); the lab's matched its simulated services |
| director checkpoints by the planner | not included |
| end guard: a final text refused while pending items remain | not included |
| bringing back the original calls that provide a step's `requires` | not included (`requires` is shown as text) |
| per-entity table of actions | not included (the checklist rows cover them) |
| final phase with its own tool-call cap | not included (the run ends at the last `step_done`) |
| only the first tool call of a reply executed | differs: every tool call is executed |
| a tool call cut at the length limit kept in the history | differs: dropped and not run (see "Fixed in 0.1.1") |

## Install and tests

```sh
git clone https://github.com/Juanjo-CR/potator.git && cd potator
python3 -m venv .venv && .venv/bin/pip install -e ".[test]"
.venv/bin/python -m pytest -q                # no network, no GPU
.venv/bin/ruff check . && .venv/bin/ruff format --check .
```

## Credits

Potator was designed by Juanjo, a high school (bachillerato) student in Andalusia, Spain. The ideas, the
pre-registered targets and the decisions about what to try next are his; several of his targets were not met, and the
reports say so. The code, the experiment scripts and the first drafts of the reports were written by AI coding
assistants (Claude, through Claude Code) under his direction. If you find an error, please open an issue.

## License

AGPL-3.0 ([`LICENSE`](LICENSE)). Companies that cannot comply with the AGPL can ask for a commercial license
([`COMMERCIAL.md`](COMMERCIAL.md)). Contact: juanjo-cr@proton.me

---

<a id="espanol"></a>
**[English](#english) | Español**

# Potator

Proxy de poda de contexto para LLM locales: mantiene las sesiones largas dentro de una ventana de contexto pequeña.

- 15/21 hechos recordados frente a 5/21 con el recorte simple (sesión de 118k tokens, ventana de 32k).
- 55 % menos tokens reprocesados por turno (mediana de 30 turnos, política «batch» frente a turno a turno,
  p = 2,6e-6).
- LongMemEval (200 preguntas): 83,5 % con el 13 % de los tokens frente a 77,5 % con la historia completa, un empate
  estadístico (p = 0,23). Medido en el pipeline de recuperación del laboratorio, no en este proxy.
- Modo agente (una tarea, dos semillas): 2,0 de 65 sin Potator, 61,5 solo con su estructura, 58,0 con estructura y
  poda. La poda en sí no mostró ventaja.

## Bancos de noviembre

Ejecuciones del laboratorio del 08/11/2026 al 19/11/2026 con el montaje de agente de [`docs/setup.md`](docs/setup.md):
el planificador 27B (`denso-38`, esfuerzo de razonamiento «medium») y el Coder (IQ1_M) como ejecutor. Cada cifra lleva
su muestra, sus semillas y su valor p, o «sin contraste» si no se hizo ninguna prueba. Las filas están en
[`results/data/`](results/data/): un CSV por bloque. Estas ejecuciones salen del arnés del laboratorio, no de
`potator/agent/`.

**a. Esfuerzo de razonamiento del ejecutor, low frente a xhigh** ([november-effort.csv](results/data/november-effort.csv))

33 microtareas (23 con una trampa conocida y 10 controles), ventana de 32k, topes de 20.000 tokens y 10 minutos, el
mismo plan por semilla para los dos niveles.

- Tests pasados: low 95/99, xhigh 93/99; n = 99 por nivel (33 tareas × semillas 7, 13 y 21); McNemar exacto por
  pares tarea-semilla p = 0,69 (4 pares solo low, 2 solo xhigh).
- Trampas en las que cae (tareas con trampa conocida): low 2/69, xhigh 5/69; n = 69 por nivel, semillas 7, 13 y 21;
  sin contraste.
- Tokens de razonamiento por ejecución: low 1.958, xhigh 4.465 (56 % menos); n = 99 por nivel, semillas 7, 13 y 21;
  sin contraste.
- Tokens de salida por ejecución (razonamiento + respuesta): low 3.772, xhigh 7.240 (48 % menos); n = 99, semillas
  7, 13 y 21; sin contraste.
- Minutos de agente por ejecución: low 2,73, xhigh 4,05 (33 % menos); n = 99, semillas 7, 13 y 21; sin contraste.
- **Aviso:** xhigh se corrió otro día (17/11/2026, la primera fase del mismo banco, repuntuada con los tests del
  18/11/2026) y chocó con un tope de tokens o de tiempo en 7 de 99 ejecuciones; low, en ninguna. Las de xhigh que
  chocaron se cortaron antes, así que sus tokens y minutos son menores de lo que habrían sido. Los tokens de
  razonamiento se cuentan con el vocabulario del ejecutor sobre el texto de razonamiento que devuelve el servidor, no
  salen de `usage`.

**b. Tareas largas — EXPLORATORIO: 4 ejecuciones por brazo, 1 semilla** ([november-long-tasks.csv](results/data/november-long-tasks.csv))

4 tareas (django, sphinx, sympy, pytest) con 6 bugs inyectados cada una, topes de 150.000 tokens y 90 minutos,
semilla de muestreo 7. Brazos: P (poda de Potator, ventana de 16k), FIFO (quita los turnos más antiguos, 16k) y H64
(sin poda, ventana de 64k).

- Bugs arreglados: P 24/24, FIFO 24/24, H64 24/24; n = 4 ejecuciones por brazo (1 por tarea), semilla 7; sin
  contraste.
- Ficheros que se vuelven a leer después de que su lectura anterior se podara: FIFO 88 (141.603 tokens), P 36
  (33.035 tokens); n = 4 ejecuciones por brazo, semilla 7; sin contraste. H64 no poda: 0.

**c. Resultados negativos** ([november-analyzer.csv](results/data/november-analyzer.csv),
[november-long-tasks.csv](results/data/november-long-tasks.csv))

Un analizador de código que pone el código relevante en el contexto del ejecutor no resolvió más bugs. 20 tareas con
un bug inyectado cada una (6 repositorios de SWE-bench), ventana de 32k, topes de 60.000 tokens y 35 minutos. Brazos:
no-analyzer (sin analizador), planner-picked (el planificador lee un mapa del repositorio y elige el código) y
query-picked (el código lo elige una búsqueda sobre el paso).

- Primera ejecución, con una fuga por fecha (el fichero mutado era más reciente que el resto del repositorio y un
  ejecutor podía encontrarlo por la fecha): no-analyzer 14/20, planner-picked 12/20, query-picked 14/20; n = 20 por
  brazo, semilla 7; McNemar exacto p = 0,69 (no-analyzer frente a planner-picked), 1,0 (frente a query-picked) y
  0,69 (planner-picked frente a query-picked).
- Las mismas ejecuciones sin las 4 que llegaron al fichero por su fecha: no-analyzer 11, planner-picked 12,
  query-picked 13 de 20; n = 20 por brazo, semilla 7; sin contraste (corrección hecha a posteriori).
- Repetición limpia, con la fuga arreglada (0 ejecuciones llegaron al fichero por la fecha): no-analyzer 25/40,
  query-picked 23/40; n = 40 por brazo (20 tareas × semillas 7 y 13); sin contraste: la prueba preregistrada solo se
  hacía si query-picked resolvía más, así que el brazo se descartó (4 pares solo no-analyzer, 2 solo query-picked).
- P2 (P cuyo informe de paso añade, literales, las ediciones que ve git y los hallazgos del ejecutor): 18/24 bugs en
  las tareas largas del bloque b; n = 4 ejecuciones, semilla 7; sin contraste. Los 6 bugs que faltan son todos de una
  ejecución (django): el ejecutor cerró la fase final con un diff vacío. Relecturas tras poda: 20 (24.821 tokens).

**Lo que estos datos no muestran**

- Que razonar en low acierte igual que en xhigh: p = 0,69 con 6 pares discordantes quiere decir que no se vio
  diferencia, no que no la haya. Los dos niveles no se corrieron el mismo día, y los topes de xhigh recortan sus
  tokens y sus minutos.
- Que el resultado del esfuerzo valga fuera de estas 33 tareas cortas, con otro ejecutor o con otros planes.
- Que P, FIFO y H64 arreglen igual de bien las tareas largas, ni que FIFO relea más que P como propiedad del brazo:
  4 ejecuciones por brazo, una semilla, sin dispersión y sin prueba.
- Que P2 sea peor que P: sus 6 bugs perdidos salen de una sola ejecución.
- Que el analizador ayude o perjudique: ningún par llega a p < 0,05, la primera ejecución tenía la fuga por fecha, las
  cifras corregidas son una resta hecha a posteriori y en la repetición limpia query-picked resolvió menos que
  no-analyzer.
- Que la primera ejecución del analizador y la repetición limpia midan lo mismo: cambió la instantánea, y la limpia
  añadió una semilla y quitó planner-picked. Solo se repite la semilla 7: no-analyzer 14 (11 sin la vía de la fecha)
  y luego 13; query-picked 14 (13) y luego 12.

## Inicio rápido

Con un servidor compatible con OpenAI en marcha (aquí Ollama; otros servidores en [`examples/`](examples/)):

```sh
python3 -m venv .venv && .venv/bin/pip install -e .
.venv/bin/potator check --config examples/ollama.toml    # prueba cada endpoint y explica los problemas
.venv/bin/potator serve --config examples/ollama.toml    # luego apunta tu cliente a http://127.0.0.1:8100/v1
```

Potator es un proxy que se coloca entre un cliente de chat y cualquier servidor compatible con OpenAI (llama.cpp,
Ollama, LM Studio, vLLM, OpenRouter, DeepSeek). Cuando una conversación ya no cabe en la ventana del modelo, reconstruye
el prompt con los turnos recientes y los turnos antiguos que mejor encajan con el último mensaje, con su texto original,
nunca con un resumen. Es para quien tiene chats largos o partidas de rol con modelos locales de ventana pequeña, y para
experimentos con agentes.

```mermaid
flowchart LR
    C[Tu cliente] -->|petición de chat| P[Proxy Potator]
    P -->|el prompt cabe| M[Servidor del modelo]
    P -->|demasiado largo: conserva lo reciente, recupera bloques antiguos| S[(Almacén de turnos)]
    S -->|embeddings o BM25, reranker opcional| P
    P -->|prompt reconstruido| M
    M -->|respuesta| C
```

## Tres marchas

| Marcha | Para | Dónde | Estado |
|---|---|---|---|
| Neutra | chats en general | `config.toml` (embeddings, reranker opcional) | medida con límites: no alcanzó su listón |
| Rol | rol largo | [`examples/role-play.toml`](examples/role-play.toml) (BM25, cabeceras «story») | medida con límites: un listón alcanzado justo en el mínimo, otros no |
| Agente | un agente que ejecuta comandos | `potator/agent/`, `[agent.*]` en `config.toml` | experimental, sin evaluar: los resultados medidos salen de otro arnés |

## Resultados

Todos los listones y predicciones se escribieron antes de cada ejecución; quién los escribió está en cada informe.
Detalle en [`results/`](results/) (en inglés).

| Pregunta | Listón | Resultado | ¿Alcanzado? |
|---|---|---|---|
| [LongMemEval](results/longmemeval.md), el pipeline de recuperación del laboratorio (sesiones enteras), no este proxy: las 5 mejores sesiones, 200 preguntas | ≥ 88 % | 83,5 % con el 13 % de los tokens de la historia completa; historia completa 77,5 % (diferencia no significativa, p = 0,23) | no |
| [Marcha neutra](results/long-session-neutral.md): 21 hechos, sesión de 118k tokens, ventana de 32k | ≥ 19/21 | 15/21; recorte simple 5/21 | no |
| [Marcha neutra](results/long-session-neutral.md): tokens reprocesados por turno, «batch» frente a turno a turno | ≥ 30 % menos, p ≤ 0,05 | 55 % menos, p = 2,6e-6 | sí |
| [Marcha de rol](results/long-session-role.md): embeddings, tres lectores | ≥ 19/21 | de 17/21 a 18/21 | no |
| [Rol](results/long-session-role.md): BM25 frente a embeddings, 60 turnos cada uno | ninguno | dato en el prompt 35 frente a 2; aciertos 31 frente a 6 | – |
| [Rol](results/long-session-role.md): 10 bloques BM25 en vez de 5 | +5 turnos con el dato, ≥ 85 % de aciertos | +3; 82,9 % | no |
| [Rol](results/long-session-role.md): sesión jugada a mano, cabeceras «story», 6 turnos | ≥ 4/6 | 4/6 | sí, justo en el mínimo |
| [Rol](results/long-session-role.md): cabeceras «story» frente a las simples, 3 pasadas | +4 de 18 | +3 (12 frente a 9) | no |
| [Lectores de nube](results/cloud-readers.md): DeepSeek V4.1 Flash, 40 preguntas de LongMemEval | ninguno | historia completa 82,5 %, oráculo 80 % (local: 75 %, 95 %) | – |
| [Lectores de nube](results/cloud-readers.md): 6 prompts de rol, 3 muestras cada uno | ninguno | DeepSeek 13, Qwen 10, Claude 8 de 18 (locales: 12, 13) | – |
| [Primeras ejecuciones de la marcha de agente](results/agent-gear-early.md): tarea larga de un servidor simulado | ≥ 2/3, sin desbordes | Planificador 27B + ejecutor Coder de 1,75 bits completó la tarea larga 3/3 (27B + 9B: 0/3); sin control con historia completa | indicios tempranos, experimental |
| [Marcha de agente](results/agent-gear.md): estructura + poda, solo estructura, sin Potator; 2 semillas | solo estructura a 3 puntos o menos de estructura + poda, ambas por encima de sin Potator | 58,0, 61,5 y 2,0 de 65; pico de contexto 27,7k con poda frente a 35,3k–40,6k de 40,96k sin ella | no: no se ve que la poda ayude |
| [Marcha de agente](results/agent-gear.md): local frente a nube en el juego | ninguno | Tras una pasada de pulido el montaje local llegó a 63/65, jugable; Grok 4.7 (nube) 64/65, jugable; un juego, una semilla cada uno | – |
| [Marcha de agente](results/agent-gear.md): ¿ayuda un analizador de código? | > 3 puntos | una unidad válida por brazo | no medido |

## Problema conocido en resultados anteriores de la marcha de agente

El arnés del laboratorio del que salen los resultados de agente tenía el fallo corregido en 0.1.1
([issue #1](https://github.com/Juanjo-CR/potator/issues/1)): una llamada a herramienta cortada en un tope de longitud
se quedaba en el historial y llama.cpp rechazaba después todas las peticiones con HTTP 500. En los bancos del juego
terminó 6 de las 8 ejecuciones abandonadas: dos pasadas de corrección de 27Cs-s2, dos de R3b-planner-s3
([agent-gear.md](results/agent-gear.md)) y dos de 27Cp en SMASH-PRO ([agent-gear-early.md](results/agent-gear-early.md)).
Los bancos del servidor simulado y Smash Pixel no tienen ninguna llamada cortada. No se ha quitado ninguna cifra; cada
informe marca las celdas afectadas, y los CSV de `results/data/` señalan las filas afectadas en una columna `issue_1`.
El 2,0/65 de sin Potator no viene de este fallo: sus ejecuciones no tienen ninguna llamada cortada. Ese brazo tampoco
tenía rescate de rumiación (el arnés del laboratorio solo se lo daba a los brazos con estructura, `agente.py:411`), así
que «ambas por encima de sin Potator» compara estructura más rescate frente a ninguna de las dos. H2 sigue sin
cumplirse: la poda no subió la nota (58,0 con poda, 61,5 solo con estructura).

## Cómo se midió

Una máquina con una RTX 5070 Ti (16 GB) y una RTX 3060 (12 GB), llama.cpp b10683 donde consta. Modelos locales:
Qwen3.6-35B-A3B (IQ4_XS) y variantes de Qwen3.8-27B; modelos de nube a través de OpenRouter. Las respuestas de
LongMemEval las juzgaron DeepSeek V4.1 Flash y Qwen3.8 Flash con el prompt oficial del benchmark; el resto de pruebas
compara con claves escritas antes de ejecutar. Modelos, cuantizaciones, ventanas, reparto en GPU, builds y el nombre de
cada brazo: [`docs/setup.md`](docs/setup.md).

## Diferencias respecto a lo medido

- La regla de que un bloque de memoria nunca acabe en un turno de usuario sin su respuesta llegó con las cabeceras
  «story» (commit 3fcc69a del laboratorio, 2026-10-19). Ahora también se aplica con el estilo `conversation`, cuyas
  cabeceras son las medidas.
- `config.toml` trae el reranker apagado, la memoria antes del último mensaje y la política «batch». El 15/21 de la
  marcha neutra se midió con el reranker encendido, la memoria antes de los turnos recientes (brazo B1) y turno a turno.
- Marcha de agente: la tabla de [Marcha de agente](#marcha-de-agente-experimental-sin-evaluar) dice qué incluye
  `potator/agent/`, qué deja fuera y qué hace distinto del brazo medido.

## Lo que Potator no hace

- Puede que no ahorre dinero con un proveedor de nube que cachea prefijos: una vez podada la historia, el prompt se
  reconstruye en cada turno y puede perder el prefijo en caché. No se publica ninguna comparación de costes.
- No entiende el contenido. Recupera por similitud (embeddings, reranker) o por palabras exactas (BM25). Una regla dicha
  una vez al principio de una conversación se encontró en 0 de 18 turnos normales; pon las reglas en el system prompt.
- Solo maneja mensajes de texto y de herramientas (sin imágenes). Una conversación se identifica por la primera línea de
  su system prompt y su primer mensaje de usuario.
- En servidores sin el `/tokenize` de llama.cpp (Ollama, LM Studio, vLLM, APIs de nube) los tokens se estiman a 4,5
  caracteres por token, un valor elegido, no medido, más un margen del 30 % (`token_margin`). El margen no es una
  garantía: mantén `context` y `max_tokens` conservadores.
- El proxy no tiene autenticación; está pensado para `127.0.0.1`.
- La marcha de agente nunca ejecuta comandos por sí misma y no está evaluada.

## Configuración

Un único fichero TOML, [`config.toml`](config.toml), con una tabla por papel:

| Tabla | Papel | Lo necesita |
|---|---|---|
| `[models.reader]` | el modelo de chat detrás del proxy | el proxy |
| `[models.planner]` | escribe el plan (opcional: sin él la ejecución se corta en pasos automáticos) | marcha de agente |
| `[models.executor]` | ejecuta los comandos | marcha de agente |
| `[embeddings]`, `[reranker]` | búsqueda por significado, reordenación (ambos opcionales) | el proxy |

Cada modelo lleva `base_url` (hasta `/v1`), `model`, `context`, `max_tokens`, `api_key_env` y una tabla opcional `extra`
con parámetros de la petición. Los papeles son independientes: el planificador puede estar en la nube y el ejecutor en
local. Un ajuste desconocido es un error. Sin embeddings los turnos antiguos se buscan por palabras exactas (BM25), que
no necesita un segundo servidor y no encuentra paráfrasis.

| Servidor | Ejemplo | Tokens |
|---|---|---|
| llama.cpp | [`llama-cpp.toml`](examples/llama-cpp.toml) | exactos (`/tokenize`) |
| Ollama | [`ollama.toml`](examples/ollama.toml) | estimados |
| LM Studio | [`lm-studio.toml`](examples/lm-studio.toml) | estimados |
| vLLM | [`vllm.toml`](examples/vllm.toml) | estimados |
| OpenRouter | [`openrouter.toml`](examples/openrouter.toml) | estimados |
| API de DeepSeek | [`deepseek.toml`](examples/deepseek.toml) | estimados |
| planificador en la nube, ejecutor local | [`mixed-cloud-planner-local-executor.toml`](examples/mixed-cloud-planner-local-executor.toml) | – |
| rol largo | [`role-play.toml`](examples/role-play.toml) | exactos |

Las mediciones usaron solo servidores llama.cpp. Los demás ejemplos siguen el endpoint compatible con OpenAI que
documenta cada proyecto y no se probaron aquí.

**Las claves de API nunca van en el fichero.** Un modelo nombra la variable de entorno que guarda su clave:

```toml
[models.reader]
base_url = "https://openrouter.ai/api/v1"
model = "deepseek/deepseek-v4.1-flash"
context = 64000
max_tokens = 2000
api_key_env = "OPENROUTER_API_KEY"   # y luego: export OPENROUTER_API_KEY=... en tu shell
```

Si una clave, o algo que lo parezca, está escrita en el fichero, Potator se niega a arrancar y nombra el ajuste sin
imprimir el valor.

`potator check` se conecta a cada endpoint, comprueba la clave, que `model` aparece en la lista, que el contexto del
servidor es al menos `context`, y que embeddings y reranker responden. No envía ninguna petición de chat salvo que
añadas `--ping`.

## Marcha de agente (experimental, sin evaluar)

```python
from potator.agent.runner import run_agent

result = run_agent("Install nginx and serve on port 8080", "config.toml", run_command=mi_shell_aislada)
```

`run_command(cmd) -> (salida, código_de_salida)` es tuyo, y debería ejecutarse en un entorno aislado (un contenedor sin
red, una máquina virtual desechable): el modelo puede escribir cualquier comando. Los resultados de agente publicados
([results/agent-gear.md](results/agent-gear.md)) salen del arnés del laboratorio, que no está en este repositorio.
`potator/agent/` implementa el mismo diseño de forma genérica; está probado contra servidores falsos y nunca se ha
ejecutado en un benchmark.

**Corregido en 0.1.1.** En 0.1.0 una llamada a herramienta cortada en el tope de longitud, o con argumentos que no eran
JSON, se quedaba en el historial, y desde ese momento llama.cpp respondía HTTP 500 a todas las peticiones ("Failed to
parse tool call arguments as JSON") y la ejecución moría. Ahora esa respuesta se descarta sin ejecutarla, se pide al
ejecutor que escriba en trozos más pequeños y `run_agent` la cuenta en `truncated_calls`. La mayoría de los resultados
de agente medidos no cambian. Salen del arnés del laboratorio, que tenía el mismo fallo; las ejecuciones afectadas están
en [Problema conocido en resultados anteriores de la marcha de
agente](#problema-conocido-en-resultados-anteriores-de-la-marcha-de-agente) (ver también el [hallazgo
posterior](results/agent-gear.md#later-finding-2026-11-06)).

| Pieza del brazo medido (estructura + poda) | En `potator/agent/` |
|---|---|
| plan del planificador (`goal`, `requires`, `guidelines`, `expected`), validado | sí |
| un paso terminado se sustituye por un informe hecho por un script, nunca por un modelo | sí |
| un paso cuyo prompt pasa de `window - fat_margin` se sustituye por su informe | sí |
| detector de bucle (N llamadas sin entidad nueva, o el mismo error R veces), luego replanificar hasta K veces y abandonar | sí |
| carpetas de error: un error que toca las mismas entidades que el de un paso anterior recibe los errores de ese paso | sí |
| lista de control al final de cada petición: filas hechas y pendientes, comandos fallidos que no se repiten, avisos fijados | sí |
| rescate de rumiación: un reintento de una respuesta sin herramienta que llega al tope de longitud | sí |
| salidas largas recortadas al entrar, con el original guardado | sí |
| extracción de entidades | patrones genéricos (systemd, gestores de paquetes, ficheros, puertos, HTTP); la del laboratorio reconocía sus servicios simulados |
| revisiones del director (el planificador) | no incluido |
| guardia de fin: se rechaza un texto final mientras queden pendientes | no incluido |
| traer las llamadas originales que aportan lo que un paso «requires» | no incluido (`requires` se muestra como texto) |
| tabla de acciones por entidad | no incluido (las filas de la lista de control las cubren) |
| fase final con su propio tope de llamadas | no incluido (la ejecución termina en el último `step_done`) |
| solo se ejecuta la primera llamada a herramienta de cada respuesta | distinto: se ejecutan todas |
| una llamada a herramienta cortada en el tope de longitud se queda en el historial | distinto: se descarta y no se ejecuta (ver «Corregido en 0.1.1») |

## Instalación y tests

```sh
git clone https://github.com/Juanjo-CR/potator.git && cd potator
python3 -m venv .venv && .venv/bin/pip install -e ".[test]"
.venv/bin/python -m pytest -q                # sin red ni GPU
.venv/bin/ruff check . && .venv/bin/ruff format --check .
```

## Créditos

Potator lo diseñó Juanjo, estudiante de bachillerato en Andalucía (España). Las ideas, los objetivos prerregistrados y
las decisiones sobre qué probar después son suyos; varios de sus objetivos no se alcanzaron, y los informes lo dicen.
El código, los scripts de los experimentos y los primeros borradores de los informes los escribieron asistentes de IA
para programar (Claude, a través de Claude Code) bajo su dirección. Si encuentras un error, abre un issue.

## Licencia

AGPL-3.0 ([`LICENSE`](LICENSE)). Las empresas que no puedan cumplir la AGPL pueden pedir una licencia comercial
([`COMMERCIAL.md`](COMMERCIAL.md)). Contacto: juanjo-cr@proton.me
