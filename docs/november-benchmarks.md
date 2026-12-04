<a id="english"></a>
**English | [Español](#espanol)**

# November benchmarks

Lab runs of 2026-11-08 to 2026-11-19 with the agent setup of [`setup.md`](setup.md): the 27B planner
(`denso-38`, reasoning effort "medium") and the Coder (IQ1_M) as executor. Every figure gives its sample, seeds and
p value, or says "no contrast" when no test was run. Rows in [`results/data/`](../results/data/): one CSV per block.
These runs come from the lab harness, not from `potator/agent/`.

## a. Executor reasoning effort, low against xhigh

Data: [november-effort.csv](../results/data/november-effort.csv).

33 micro-tasks (23 with a known trap, 10 controls), 32k window, caps of 20,000 tokens and 10 minutes, the same plan
per seed for both levels.

Potator was in the loop in both levels: every run used arm 27Cp of [`setup.md`](setup.md#arms) (structure + pruning:
plan, checklist, director, step reports replacing finished steps) in the lab harness, with the same settings. Only the
executor's reasoning effort changed.

- Tests passed: low 95/99, xhigh 93/99; n = 99 per level (33 tasks × seeds 7, 13, 21); exact McNemar over
  task-seed pairs p = 0.69 (4 pairs only low, 2 only xhigh).
- Traps taken (tasks with a known trap): low 2/69, xhigh 5/69; n = 69 per level, seeds 7, 13, 21; no contrast.
- Reasoning tokens per run: low 1,958, xhigh 4,465 (56 % fewer); n = 99 per level, seeds 7, 13, 21; no contrast.
- Output tokens per run (reasoning + answer): low 3,772, xhigh 7,240 (48 % fewer); n = 99, seeds 7, 13, 21;
  no contrast.
- Agent minutes per run: low 2.73, xhigh 4.04 (32 % fewer); n = 99, seeds 7, 13, 21; no contrast.
- **Caution:** xhigh was run on another day (2026-11-17, the first phase of the same bench, rescored with the tests of
  2026-11-18) and hit a token or time cap in 7 of 99 runs; low hit none. The capped xhigh runs were cut short, so
  their tokens and minutes are lower than they would have been. Reasoning tokens are counted with the executor's
  vocabulary on the reasoning text the server returns, not taken from `usage`.

## b. Long tasks — EXPLORATORY: 4 runs per arm, 1 seed

Data: [november-long-tasks.csv](../results/data/november-long-tasks.csv).

4 tasks (django, sphinx, sympy, pytest) with 6 injected bugs each, caps of 150,000 tokens and 90 minutes, sampling
seed 7. Arms: P (Potator pruning, 16k window), FIFO (drop the oldest turns, 16k), H64 (no pruning, 64k window).

- Bugs fixed: P 24/24, FIFO 24/24, H64 24/24; n = 4 runs per arm (1 per task), seed 7; no contrast.
- Files read again after their earlier read was pruned: FIFO 88 (141,603 tokens), P 36 (33,035 tokens); n = 4 runs
  per arm, seed 7; no contrast. H64 does not prune: 0.

## c. Negative results

Data: [november-analyzer.csv](../results/data/november-analyzer.csv),
[november-long-tasks.csv](../results/data/november-long-tasks.csv).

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

## What these data do not show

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

## Known limitation

With [llama-swap](https://github.com/mostlygeek/llama-swap) in front of llama.cpp, `/tokenize` answers 404, so the
reader's `tokenizer = "auto"` falls back to the character estimate for the whole session.

<a id="espanol"></a>
**[English](#english) | Español**

# Bancos de noviembre

Ejecuciones del laboratorio del 08/11/2026 al 19/11/2026 con el montaje de agente de [`setup.md`](setup.md):
el planificador 27B (`denso-38`, esfuerzo de razonamiento «medium») y el Coder (IQ1_M) como ejecutor. Cada cifra lleva
su muestra, sus semillas y su valor p, o «sin contraste» si no se hizo ninguna prueba. Las filas están en
[`results/data/`](../results/data/): un CSV por bloque. Estas ejecuciones salen del arnés del laboratorio, no de
`potator/agent/`.

## a. Esfuerzo de razonamiento del ejecutor, low frente a xhigh

Datos: [november-effort.csv](../results/data/november-effort.csv).

33 microtareas (23 con una trampa conocida y 10 controles), ventana de 32k, topes de 20.000 tokens y 10 minutos, el
mismo plan por semilla para los dos niveles.

Potator estaba en el circuito en los dos niveles: todas las ejecuciones usaron el brazo 27Cp de
[`setup.md`](setup.md#arms) (estructura + poda: plan, lista de comprobación, director e informes de paso que sustituyen
a los pasos terminados) en el arnés del laboratorio, con la misma configuración. Solo cambió el esfuerzo de
razonamiento del ejecutor.

- Tests pasados: low 95/99, xhigh 93/99; n = 99 por nivel (33 tareas × semillas 7, 13 y 21); McNemar exacto por
  pares tarea-semilla p = 0,69 (4 pares solo low, 2 solo xhigh).
- Trampas en las que cae (tareas con trampa conocida): low 2/69, xhigh 5/69; n = 69 por nivel, semillas 7, 13 y 21;
  sin contraste.
- Tokens de razonamiento por ejecución: low 1.958, xhigh 4.465 (56 % menos); n = 99 por nivel, semillas 7, 13 y 21;
  sin contraste.
- Tokens de salida por ejecución (razonamiento + respuesta): low 3.772, xhigh 7.240 (48 % menos); n = 99, semillas
  7, 13 y 21; sin contraste.
- Minutos de agente por ejecución: low 2,73, xhigh 4,04 (32 % menos); n = 99, semillas 7, 13 y 21; sin contraste.
- **Aviso:** xhigh se corrió otro día (17/11/2026, la primera fase del mismo banco, repuntuada con los tests del
  18/11/2026) y chocó con un tope de tokens o de tiempo en 7 de 99 ejecuciones; low, en ninguna. Las de xhigh que
  chocaron se cortaron antes, así que sus tokens y minutos son menores de lo que habrían sido. Los tokens de
  razonamiento se cuentan con el vocabulario del ejecutor sobre el texto de razonamiento que devuelve el servidor, no
  salen de `usage`.

## b. Tareas largas — EXPLORATORIO: 4 ejecuciones por brazo, 1 semilla

Datos: [november-long-tasks.csv](../results/data/november-long-tasks.csv).

4 tareas (django, sphinx, sympy, pytest) con 6 bugs inyectados cada una, topes de 150.000 tokens y 90 minutos,
semilla de muestreo 7. Brazos: P (poda de Potator, ventana de 16k), FIFO (quita los turnos más antiguos, 16k) y H64
(sin poda, ventana de 64k).

- Bugs arreglados: P 24/24, FIFO 24/24, H64 24/24; n = 4 ejecuciones por brazo (1 por tarea), semilla 7; sin
  contraste.
- Ficheros que se vuelven a leer después de que su lectura anterior se podara: FIFO 88 (141.603 tokens), P 36
  (33.035 tokens); n = 4 ejecuciones por brazo, semilla 7; sin contraste. H64 no poda: 0.

## c. Resultados negativos

Datos: [november-analyzer.csv](../results/data/november-analyzer.csv),
[november-long-tasks.csv](../results/data/november-long-tasks.csv).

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
  query-picked 23/40; n = 40 por brazo (20 tareas × semillas 7 y 13); sin contraste: la prueba prerregistrada solo se
  hacía si query-picked resolvía más, así que el brazo se descartó (4 pares solo no-analyzer, 2 solo query-picked).
- P2 (P cuyo informe de paso añade, literales, las ediciones que ve git y los hallazgos del ejecutor): 18/24 bugs en
  las tareas largas del bloque b; n = 4 ejecuciones, semilla 7; sin contraste. Los 6 bugs que faltan son todos de una
  ejecución (django): el ejecutor cerró la fase final con un diff vacío. Relecturas tras poda: 20 (24.821 tokens).

## Lo que estos datos no muestran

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

## Limitación conocida

Con [llama-swap](https://github.com/mostlygeek/llama-swap) delante de llama.cpp, `/tokenize` responde 404, así que el
`tokenizer = "auto"` del lector cae a la estimación por caracteres durante toda la sesión.
