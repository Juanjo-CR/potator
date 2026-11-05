# Contributing

Issues and focused pull requests are welcome.

## Setup and checks

```sh
python3 -m venv .venv
.venv/bin/pip install -e ".[test]"
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/python -m pytest -q          # no network, no GPU
```

The tests use fake OpenAI-compatible servers (`tests/fakeapi.py`). Add a test with every change of behaviour, and a
test for every new config key.

## Rules

- No secrets, ever: keys go in environment variables named by `api_key_env`, never in configs, tests or issues.
- Code, comments, messages and docs in English. A comment says why, not what.
- Published numbers in `results/` and `docs/` are records of finished runs. A correction is added as a dated
  "Correction" line, the original number stays.
- A claim in the README must point to a report in `results/`.

## Reporting bugs

Use the issue templates. Include the output of `potator check` (it never prints keys), your config with keys and
private URLs removed, and the model server you use.

## License

By contributing you agree that your contribution is licensed under the AGPL-3.0 and that the author may also offer it
under a separate commercial license (`COMMERCIAL.md`).
