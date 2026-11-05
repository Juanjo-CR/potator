"""The proxy in front of a fake OpenAI-compatible server: model, key and extra parameters from the config, the token
estimate without /tokenize, and exact-word (BM25) memory when embeddings are off."""

import importlib

import pytest
from fakeapi import FakeAPI
from fastapi.testclient import TestClient


def start_proxy(tmp_path, monkeypatch, api, extra_toml=""):
    cfg = tmp_path / "c.toml"
    cfg.write_text(f'''[models.reader]
base_url = "{api.base}"
model = "configured-model"
context = 1000
max_tokens = 100
api_key_env = "FAKE_KEY"
tokenizer = "auto"
[models.reader.extra]
temperature = 0.2
top_p = 0.9
[budget]
block_tokens = 200
n_blocks = 2
{extra_toml}''')
    monkeypatch.setenv("FAKE_KEY", "key-for-the-fake-server")
    monkeypatch.setenv("POTATOR_CONFIG", str(cfg))
    # the server reads its config at import time, so it is (re)imported after POTATOR_CONFIG is set
    return importlib.reload(importlib.import_module("potator.proxy.server"))


@pytest.fixture
def api():
    a = FakeAPI(require_key="key-for-the-fake-server", chat_replies=[{"role": "assistant", "content": "Zorbulon"}])
    yield a
    a.close()


def test_model_key_and_extra_params_reach_the_server_and_tokens_are_estimated(tmp_path, monkeypatch, api):
    server = start_proxy(tmp_path, monkeypatch, api)
    with TestClient(server.app) as c:
        r = c.post(
            "/v1/chat/completions",
            json={
                "model": "whatever-the-client-says",
                "temperature": 0.9,
                "messages": [{"role": "user", "content": "hello"}],
            },
        )
        assert r.status_code == 200 and r.json()["choices"][0]["message"]["content"] == "Zorbulon"
        c.post("/v1/chat/completions", json={"messages": [{"role": "user", "content": "hello again"}]})
    sent = api.paths("/v1/chat/completions")[0]
    assert sent["headers"]["Authorization"] == "Bearer key-for-the-fake-server"
    assert sent["body"]["model"] == "configured-model"  # the configured model replaces the client's
    assert (
        sent["body"]["temperature"] == 0.9 and sent["body"]["top_p"] == 0.9
    )  # the client's parameter wins; the missing one is filled
    assert sent["body"]["max_tokens"] == 100
    assert len(api.paths("/tokenize")) == 1  # tried once (HTTP 404), then switched to the estimate for good


def test_unreachable_model_server_gives_a_clear_502(tmp_path, monkeypatch, api):
    server = start_proxy(tmp_path, monkeypatch, api)
    api.close()
    with TestClient(server.app) as c:
        r = c.post("/v1/chat/completions", json={"messages": [{"role": "user", "content": "hi"}]})
    assert r.status_code == 502 and "Run `potator check`" in r.json()["error"]["message"]


def test_without_embeddings_old_turns_are_found_by_exact_words(tmp_path, monkeypatch, api):
    server = start_proxy(tmp_path, monkeypatch, api)
    assert server._config.embeddings_enabled is False and server._config.search_method == "bm25"
    msgs = [
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "My cat is called Zorbulon, remember that."},
    ]
    for i in range(30):
        msgs += [
            {"role": "assistant", "content": f"Noted ({i}). " + "lorem ipsum dolor sit amet " * 12},
            {"role": "user", "content": f"Filler message {i}. " + "tempus fugit " * 20},
        ]
    msgs.append({"role": "user", "content": "What is my cat called?"})
    with TestClient(server.app) as c:
        r = c.post("/v1/chat/completions", json={"messages": msgs})
    assert r.status_code == 200
    sent = api.paths("/v1/chat/completions")[0]["body"]["messages"]
    assert len(sent) < len(msgs) and any(
        "Zorbulon" in m["content"] for m in sent
    )  # pruned, and the old turn came back through BM25
    assert api.paths("/v1/embeddings") == [] and api.paths("/v1/rerank") == []


def test_estimated_prompt_never_exceeds_the_context_even_for_text_that_tokenizes_poorly(tmp_path, monkeypatch, api):
    """Without /tokenize the budget uses chars / 4.5 * 1.3 = chars / 3.46; a 3.6 chars/token text must still fit."""
    server = start_proxy(tmp_path, monkeypatch, api)
    msgs = [{"role": "system", "content": "You are a helpful assistant."}]
    for i in range(40):
        msgs += [
            {"role": "user", "content": f"Question {i}: " + "alpha beta gamma delta " * 14},
            {"role": "assistant", "content": f"Answer {i}: " + "epsilon zeta eta theta " * 14},
        ]
    msgs.append({"role": "user", "content": "And now? " + "iota kappa " * 10})
    with TestClient(server.app) as c:
        assert c.post("/v1/chat/completions", json={"messages": msgs}).status_code == 200
    sent = api.paths("/v1/chat/completions")[0]["body"]
    true_tokens = sum(len(m["content"]) for m in sent["messages"]) / 3.6
    assert len(sent["messages"]) < len(msgs)
    assert true_tokens + sent["max_tokens"] <= 1000  # context = 1000 in start_proxy
