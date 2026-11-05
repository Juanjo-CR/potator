"""Every proxy key config.toml accepts changes the loaded Config; and the [memory] style / [search] extra_stopwords /
reranker.manage rules."""

import re
import sys

import pytest

from potator.config import PROXY_KEYS, load_config
from potator.models import ConfigError
from potator.proxy.lexical import BM25

BASE = """[models.reader]
base_url = "http://x/v1"
context = 32000
max_tokens = 3000
[embeddings]
base_url = "http://e/v1"
[reranker]
enabled = false
url = "http://r/rerank"
model_path = "r.gguf"
"""
CHANGED = {
    ("server", "host"): '"0.0.0.0"',
    ("server", "port"): "9000",
    ("embeddings", "enabled"): "false",
    ("embeddings", "base_url"): '"http://e2/v1"',
    ("embeddings", "model"): '"m"',
    ("embeddings", "api_key_env"): '"EMB_KEY"',
    ("reranker", "enabled"): "true",
    ("reranker", "url"): '"http://r2/rerank"',
    ("reranker", "model"): '"m"',
    ("reranker", "api_key_env"): '"RR_KEY"',
    ("reranker", "batch_tokens"): "1024",
    ("reranker", "manage"): "true",
    ("reranker", "idle_seconds"): "60",
    ("reranker", "binary"): '"other-server"',
    ("reranker", "model_path"): '"x.gguf"',
    ("reranker", "ctx_size"): "2048",
    ("reranker", "n_gpu_layers"): "10",
    ("reranker", "device"): '"CUDA1"',
    ("reranker", "startup_timeout_s"): "5",
    ("reranker", "log_path"): '"r.log"',
    ("budget", "block_tokens"): "100",
    ("budget", "n_blocks"): "3",
    ("budget", "recent_policy"): '"turn_by_turn"',
    ("budget", "prune_at"): "0.5",
    ("budget", "prune_keep"): "0.3",
    ("search", "query"): '"last_exchange"',
    ("search", "method"): '"bm25"',
    ("search", "extra_stopwords"): '["dm"]',
    ("prompt", "system_suffix"): '"S"',
    ("memory", "position"): '"before_recent"',
    ("memory", "style"): '"story"',
    ("pieces", "char_threshold"): "500",
    ("store", "directory"): '"s2"',
    ("logs", "path"): '"l2.jsonl"',
    ("logs", "prompts_path"): '"p.jsonl"',
}


def with_key(table: str, key: str, value: str) -> str:
    """BASE with `key = value` in [table] (replacing the key if BASE sets it there)."""
    head = f"[{table}]\n"
    if head not in BASE:
        return BASE + f"{head}{key} = {value}\n"
    before, after = BASE.split(head, 1)
    section, rest = (after.split("\n[", 1) + [""])[:2]
    section = re.sub(rf"^{key} = .*\n?", "", section, flags=re.M)
    return f"{before}{head}{key} = {value}\n{section}" + (f"\n[{rest}" if rest else "")


def test_the_table_covers_every_proxy_key():
    assert set(CHANGED) == {(t, k) for t, keys in PROXY_KEYS.items() for k in keys}


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reranker.manage is Linux only")
@pytest.mark.parametrize(("table", "key"), sorted(CHANGED))
def test_every_proxy_key_changes_the_loaded_config(tmp_path, table, key):
    base, changed = tmp_path / "base.toml", tmp_path / "changed.toml"
    base.write_text(BASE)
    text = with_key(table, key, CHANGED[(table, key)])
    if (table, key) == ("reranker", "enabled"):
        text = text.replace("enabled = false\n", "", 1)
    changed.write_text(text)
    assert load_config(changed) != load_config(base)


def test_extra_stopwords_are_folded_and_ignored_by_bm25():
    docs = ["Héroe: abre la puerta", "Narrador: la puerta cruje"]
    with_labels, _ = BM25(docs).scores("heroe puerta")
    without, terms = BM25(docs, extra_stopwords=("HÉROE", "narrador")).scores("heroe puerta")
    assert with_labels[0] > with_labels[1] and without[0] == without[1] and terms == ["puerta"]


def test_extra_stopwords_must_be_a_list(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text(with_key("search", "extra_stopwords", '"dm"'))
    with pytest.raises(ConfigError, match="extra_stopwords"):
        load_config(p)


def test_managed_reranker_is_refused_outside_linux(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    p = tmp_path / "c.toml"
    p.write_text(with_key("reranker", "manage", "true"))
    with pytest.raises(ConfigError, match="only works on Linux"):
        load_config(p)
