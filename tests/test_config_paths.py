"""Relative paths resolve against the config file's directory; ~ and $VAR are expanded; "" stays "".
Every shipped config (config.toml and examples/*.toml) must load and carry no personal paths."""

import shutil
from pathlib import Path

import pytest

from potator.config import load_config, resolve_path

ROOT = Path(__file__).resolve().parent.parent
CONFIGS = [ROOT / "config.toml", *sorted((ROOT / "examples").glob("*.toml"))]


def test_resolve_path(monkeypatch, tmp_path):
    monkeypatch.setenv("POTATOR_X", "/data")
    assert resolve_path("", tmp_path) == ""
    assert resolve_path("store", tmp_path) == str(tmp_path / "store")
    assert resolve_path("/abs/store", tmp_path) == "/abs/store"
    assert resolve_path("$POTATOR_X/m.gguf", tmp_path) == "/data/m.gguf"
    assert resolve_path("~/m.gguf", tmp_path) == str(Path.home() / "m.gguf")


def test_config_toml_paths_are_relative_to_the_file(tmp_path):
    shutil.copy(ROOT / "config.toml", tmp_path / "config.toml")
    c = load_config(tmp_path / "config.toml")
    assert c.store_directory == str(tmp_path / "store")
    assert c.logs_path == str(tmp_path / "logs" / "proxy.jsonl")
    assert c.reranker_model_path == str(tmp_path / "models" / "qwen3-reranker-0.6b-q8_0.gguf")


@pytest.mark.parametrize("path", CONFIGS, ids=lambda p: p.name)
def test_every_shipped_config_loads_and_has_no_personal_paths(path):
    load_config(path)
    text = path.read_text()
    assert str(Path.home()) not in text
