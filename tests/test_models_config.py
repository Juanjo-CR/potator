"""Roles, the no-secrets rule and `potator check`, against fake OpenAI-compatible servers (tests/fakeapi.py)."""

import pytest
from fakeapi import FakeAPI

from potator.cli import run_check
from potator.config import load_config
from potator.models import ConfigError, load_roles
from potator.proxy.tokenizer import Tokenizer


def write(tmp_path, text, name="c.toml"):
    p = tmp_path / name
    p.write_text(text)
    return p


READER = '[models.reader]\nbase_url = "{u}"\nmodel = "fake-model"\ncontext = 8000\nmax_tokens = 500\n'


# ---------- secrets never live in the file ----------


@pytest.mark.parametrize(
    "bad",
    [
        'api_key = "sk-or-v1-abcdef0123456789abcdef"',  # a key under a secret-looking name
        'api_key_env = "sk-or-v1-abcdef0123456789abcdef"',  # a key pasted where the variable NAME goes
        'api_key_env = "lowercase_name"',  # not an env var name
        'api_key_env = "A1B2C3D4E5F6A1B2C3D4E5F6A1B2C3D4E5F6"',  # an all-caps hex key
        'token = "hunter2"',
        'password = "x"',
        'model = "sk-abcdefghijklmnop1234"',  # key-shaped value under an innocent name
        'base_url = "https://user:pass@example.com/v1"',  # credentials in a URL
        'base_url = "https://example.com/v1?api_key=abc"',
        'model = "0123456789abcdef0123456789abcdef"',  # opaque 32-char token
    ],
)
def test_a_key_in_the_file_is_refused_without_echoing_it(tmp_path, bad):
    p = write(tmp_path, "[models.reader]\ncontext = 8000\n" + bad + "\n")
    with pytest.raises(ConfigError) as e:
        load_config(p)
    msg = str(e.value)
    assert "api_key_env" in msg or "environment variable" in msg
    for secret in ("sk-or-v1", "hunter2", "pass@", "A1B2C3", "0123456789abcdef", "abcdefghijklmnop"):
        assert secret not in msg


def test_a_proper_api_key_env_is_accepted(tmp_path):
    p = write(
        tmp_path,
        '[models.reader]\nbase_url = "http://localhost:1/v1"\ncontext = 8000\napi_key_env = "OPENROUTER_API_KEY"\n',
    )
    assert load_config(p).model_api_key_env == "OPENROUTER_API_KEY"


def test_missing_env_var_stops_with_its_name(tmp_path, monkeypatch):
    monkeypatch.delenv("MY_KEY", raising=False)
    p = write(tmp_path, '[models.reader]\nbase_url = "http://localhost:1/v1"\ncontext = 8000\napi_key_env = "MY_KEY"\n')
    with pytest.raises(ConfigError, match="MY_KEY is not set"):
        load_config(p).model_headers()
    monkeypatch.setenv("MY_KEY", "sk-test-value-123456789")
    assert load_config(p).model_headers() == {"Authorization": "Bearer sk-test-value-123456789"}


# ---------- roles ----------


def test_roles_planner_optional_and_validation(tmp_path):
    d = {
        "models": {
            "reader": {"base_url": "http://a/v1", "context": 100},
            "executor": {"base_url": "http://b/v1"},
            "planner": {"enabled": False},
        }
    }
    r = load_roles(d)
    assert r["planner"].enabled is False and r["executor"].base_url == "http://b/v1"
    for bad in (
        {"models": {"reader": {"base_url": "localhost"}}},
        {"models": {"reader": {"base_url": "http://a/v1", "bogus": 1}}},
        {"models": {"reader": {"base_url": "http://a/v1", "context": 10, "max_tokens": 10}}},
        {"models": {"boss": {"base_url": "http://a/v1"}}},
        {"model": {"url": "http://x"}},
        {},
    ):
        with pytest.raises(ConfigError):
            load_roles(bad)


def test_unknown_tables_and_keys_are_refused_by_name(tmp_path):
    for extra, name in (
        ("[budget]\ntotal_window = 100\n", "total_window"),
        ("[serverr]\nport = 1\n", "serverr"),
        ("[agent.loop]\nbogus = 1\n", "bogus"),
        ('[memory]\nstyle = "novel"\n', "novel"),
    ):
        with pytest.raises(ConfigError, match=name):
            load_config(write(tmp_path, READER.format(u="http://x/v1") + extra))


def test_no_embeddings_falls_back_to_bm25_and_says_so(tmp_path):
    c = load_config(write(tmp_path, READER.format(u="http://x/v1")))
    assert (c.embeddings_enabled, c.search_method, c.reranker_enabled) == (False, "bm25", False)
    assert any("BM25" in n for n in c.notes)


def test_non_loopback_host_warns(tmp_path):
    c = load_config(write(tmp_path, '[server]\nhost = "0.0.0.0"\n' + READER.format(u="http://x/v1")))
    assert any("NO authentication" in n for n in c.notes)
    assert not load_config(write(tmp_path, READER.format(u="http://x/v1"), "d.toml")).notes or all(
        "WARNING" not in n for n in load_config(tmp_path / "d.toml").notes
    )


# ---------- potator check ----------


def check(tmp_path, text, **kw):
    lines = []
    code = run_check(write(tmp_path, text), out=lines.append, **kw)
    return code, "\n".join(lines)


def test_check_ok_with_ping_and_key(tmp_path, monkeypatch):
    api = FakeAPI(require_key="sk-test-key-0000000000")
    monkeypatch.setenv("TEST_API_KEY", "sk-test-key-0000000000")
    try:
        code, out = check(
            tmp_path,
            READER.format(u=api.base)
            + 'api_key_env = "TEST_API_KEY"\n'
            + f'[models.executor]\nbase_url = "{api.base}"\nmodel = "fake-model"\napi_key_env = "TEST_API_KEY"\n'
            + f'[embeddings]\nbase_url = "{api.base}"\napi_key_env = "TEST_API_KEY"\n',
            ping=True,
        )
        assert code == 0, out
        assert (
            "model found; server context 32768 >= configured 8000" in out
            and "test request answered" in out
            and "vectors of 3 numbers" in out
        )
        assert "sk-test-key" not in out
        assert any(
            r["headers"].get("Authorization") == "Bearer sk-test-key-0000000000"
            for r in api.paths("/v1/chat/completions")
        )
    finally:
        api.close()


def test_check_explains_wrong_model_key_connection_and_context(tmp_path, monkeypatch):
    api = FakeAPI(
        models=[{"id": "llama3.2:latest"}, {"id": "qwen-small", "context_length": 4096}], require_key="right-key-123"
    )
    monkeypatch.setenv("BAD_KEY", "wrong-key-123")
    monkeypatch.delenv("NOT_SET", raising=False)
    try:
        code, out = check(
            tmp_path,
            f'[models.reader]\nbase_url = "{api.base}"\nmodel = "llama3.2"\ncontext = 8000\napi_key_env = "BAD_KEY"\n',
        )
        assert (
            code == 1 and "rejected the credentials (HTTP 401)" in out and "$BAD_KEY" in out and "wrong-key" not in out
        )
        monkeypatch.setenv("BAD_KEY", "right-key-123")
        code, out = check(
            tmp_path,
            f'[models.reader]\nbase_url = "{api.base}"\nmodel = "llama3"\ncontext = 8000\napi_key_env = "BAD_KEY"\n',
        )
        assert (
            code == 1 and "'llama3' is not in the server's model list" in out and "llama3.2:latest" in out
        )  # close match suggested
        code, out = check(
            tmp_path,
            f'[models.reader]\nbase_url = "{api.base}"\nmodel = "llama3.2"\ncontext = 8000\napi_key_env = "BAD_KEY"\n',
        )
        assert code == 0 and "model found" in out  # ":latest" tag may be omitted
        code, out = check(
            tmp_path,
            f'[models.reader]\nbase_url = "{api.base}"\nmodel = "qwen-small"\ncontext = 8000\n'
            'api_key_env = "BAD_KEY"\n',
        )
        assert code == 1 and "reports a maximum of 4096 tokens" in out
        code, out = check(
            tmp_path,
            f'[models.reader]\nbase_url = "{api.base}"\nmodel = "x"\ncontext = 8000\napi_key_env = "NOT_SET"\n',
        )
        assert code == 1 and "NOT_SET is not set" in out
    finally:
        api.close()
    code, out = check(tmp_path, '[models.reader]\nbase_url = "http://127.0.0.1:9/v1"\nmodel = "x"\ncontext = 8000\n')
    assert code == 1 and "cannot connect" in out and "Is the server running" in out


def test_check_reports_a_key_in_the_file_and_optional_parts(tmp_path):
    code, out = check(tmp_path, '[models.reader]\ncontext = 1\napi_key = "sk-abcdefghijklmnop123456"\n')
    assert code == 1 and "looks like a secret" in out and "sk-abcdef" not in out
    api = FakeAPI()
    try:
        code, out = check(tmp_path, READER.format(u=api.base))
        assert code == 0 and "embeddings: disabled" in out and "BM25" in out and "models.planner: not configured" in out
    finally:
        api.close()


# ---------- token estimates are conservative ----------


def test_estimated_token_counts_carry_a_30_percent_margin_by_default_and_it_is_configurable(tmp_path):
    text = "x" * 4500  # 4.5 characters per token -> 1000 raw, 1300 with the default margin
    assert Tokenizer("http://unused", mode="estimate").count(text) == 1300
    assert Tokenizer("http://unused", mode="estimate", margin=0.0).count(text) == 1000
    assert Tokenizer("http://unused", mode="estimate", margin=0.5).count(text) == 1500
    c = load_config(write(tmp_path, READER.format(u="http://x/v1") + "token_margin = 0.5\n"))
    assert (
        c.token_margin == 0.5
        and load_config(write(tmp_path, READER.format(u="http://x/v1"), "d.toml")).token_margin == 0.30
    )
    with pytest.raises(ConfigError, match="token_margin"):
        load_config(write(tmp_path, READER.format(u="http://x/v1") + "token_margin = 5\n", "e.toml"))


def test_exact_counts_get_no_margin_and_a_failed_tokenize_falls_back_to_the_margined_estimate():
    api = FakeAPI(tokenize=True)
    try:
        root = api.base[:-3]
        assert (
            Tokenizer(root, mode="llamacpp").count("y" * 400) == 100
        )  # the fake server's own count, untouched by the margin
        assert (
            Tokenizer("http://127.0.0.1:9", mode="llamacpp").count("y" * 450) == 130
        )  # server unreachable: estimate + margin
    finally:
        api.close()
