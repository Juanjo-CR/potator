# Results

Each report answers one question, says first whether its bar was met, and keeps interpretation apart from what was
measured. Models, hardware and arm names: [../docs/setup.md](../docs/setup.md). Pre-registrations:
[../docs/preregistrations/](../docs/preregistrations/).

| Question | Report |
|---|---|
| Do the 5 most relevant whole sessions answer LongMemEval as well as the full history? | [longmemeval.md](longmemeval.md) |
| Can the proxy answer 19 of 21 facts on a 118k-token session through a 32k window? | [long-session-neutral.md](long-session-neutral.md) |
| In a long role-play, which search brings an old fact back, and does the reader use it? | [long-session-role.md](long-session-role.md) |
| Do cloud models read long contexts better than the local ones, on the same inputs? | [cloud-readers.md](cloud-readers.md) |
| Early indications from an experimental harness (simulated server, first game benches); treat with caution | [agent-gear-early.md](agent-gear-early.md) |
| Does the agent gear's structure, its pruning or a code analyzer help a local model build a working game? | [agent-gear.md](agent-gear.md) |

Long tables are in [data/](data/) as CSV.

The proxy experiments before the fix of 2026-10-19 used the memory headers that are now the default `conversation`
style ("[Retrieved memory]", "[turns a-b]"); the runs after it used the `story` style, except one arm of a check that
kept the old headers on purpose. Each report says which.

The reports were translated from the lab's Spanish originals and rewritten in one format for publication. The lab
repository, its scripts and its raw data are not published.
