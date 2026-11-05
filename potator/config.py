"""Loads config.toml: the proxy settings into an immutable Config, the agent tables into a dict."""

from __future__ import annotations

import os
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .models import ConfigError, auth_headers, check_no_secrets, load_roles, server_root

SEARCH_METHODS = ("embeddings", "bm25", "bm25_trigrams")
MEMORY_STYLES = ("conversation", "story")

PROXY_KEYS = {
    "server": {"host", "port"},
    "embeddings": {"enabled", "base_url", "model", "api_key_env"},
    "reranker": {
        "enabled",
        "url",
        "model",
        "api_key_env",
        "batch_tokens",
        "manage",
        "idle_seconds",
        "binary",
        "model_path",
        "ctx_size",
        "n_gpu_layers",
        "device",
        "startup_timeout_s",
        "log_path",
    },
    "budget": {"block_tokens", "n_blocks", "recent_policy", "prune_at", "prune_keep"},
    "search": {"query", "method", "extra_stopwords"},
    "prompt": {"system_suffix"},
    "memory": {"position", "style"},
    "pieces": {"char_threshold"},
    "store": {"directory"},
    "logs": {"path", "prompts_path"},
}

AGENT_DEFAULTS: dict = {
    "executor": {"max_calls": 60},
    "window": {"tokens": 32000, "fat_margin": 8000},
    "planner": {"min_steps": 3, "max_steps": 10},
    "steps": {"auto_calls": 8},
    "report": {"last_calls": 5, "keep_lines": 40, "max_tokens": 8000},
    "loop": {"no_new_calls": 8, "same_error_repeats": 3, "max_replans": 2},
    "big_output": {"tokens": 4000},
    "checklist": {"enabled": True, "max_rows": 40, "max_failed": 10, "pinned_tokens": 1500},
    "error_folders": {"enabled": True},
    "rescue": {"enabled": True, "min_tokens": 4000, "reasoning_effort": "low"},
}


@dataclass(frozen=True)
class Config:
    host: str
    port: int
    model_url: str
    embeddings_url: str
    reranker_url: str
    reranker_batch_tokens: int
    reranker_enabled: bool
    reranker_manage: bool
    reranker_idle_seconds: int
    reranker_binary: str
    reranker_model_path: str
    reranker_ctx_size: int
    reranker_n_gpu_layers: int
    reranker_device: str
    reranker_startup_timeout_s: float
    reranker_log_path: str
    total_window: int
    output_reserve: int
    block_tokens: int
    n_blocks: int
    recent_policy: str  # "turn_by_turn" | "batch"
    prune_at: float  # 0 = off; else prune when the prompt reaches this fraction of total_window
    prune_keep: float  # fraction of the recent-window limit kept after a prune
    search_query: str  # "last_message" | "last_exchange"
    search_method: str  # one of SEARCH_METHODS
    memory_position: str  # "before_recent" | "right_before_last_message"
    pieces_char_threshold: int
    store_directory: str
    logs_path: str
    prompts_path: str = ""
    system_suffix: str = ""
    model_name: str = ""  # replaces the "model" the client sends ("" = pass the client's through)
    model_api_key_env: str = ""
    model_extra: dict = field(default_factory=dict)  # default request parameters; the client's own win
    model_max_tokens: int = 0
    tokenizer_mode: str = "auto"
    token_margin: float = 0.30
    embeddings_enabled: bool = True
    embeddings_model: str = ""
    embeddings_api_key_env: str = ""
    reranker_model: str = ""
    reranker_api_key_env: str = ""
    memory_style: str = "conversation"
    search_extra_stopwords: tuple = ()
    notes: tuple = ()  # what the config implies, shown at startup and by `potator check`

    def __post_init__(self):
        if self.search_method not in SEARCH_METHODS:
            raise ValueError(f"invalid search.method: {self.search_method!r}")
        if self.search_method.startswith("bm25") and self.reranker_enabled:
            raise ValueError(
                f'search.method = "{self.search_method}" is only implemented with reranker.enabled = false '
                "(blocks are ranked by their best piece's BM25 score; no reranker stage)"
            )

    def model_headers(self) -> dict:
        return auth_headers(self.model_api_key_env, "[models.reader]")

    def embeddings_headers(self) -> dict:
        return auth_headers(self.embeddings_api_key_env, "[embeddings]")

    def reranker_headers(self) -> dict:
        return auth_headers(self.reranker_api_key_env, "[reranker]")

    @property
    def chat_url(self) -> str:
        return self.model_url.rstrip("/") + "/chat/completions"

    @property
    def server_root(self) -> str:
        return server_root(self.model_url)

    @property
    def prompt_budget(self) -> int:
        return self.total_window - self.output_reserve

    @property
    def context_limit(self) -> int:
        """Prompt size that triggers pruning: `prune_at` of the window when set, else the whole prompt budget."""
        return int(self.prune_at * self.total_window) if self.prune_at > 0 else self.prompt_budget

    @property
    def max_memory_budget(self) -> int:
        # 10 % headroom per block for its header line and the role prefixes
        return self.n_blocks * int(self.block_tokens * 1.1)


def resolve_path(value: str, base: Path) -> str:
    """`~`, `$VAR` and relative paths (against the config file's directory) resolved; "" stays ""."""
    if not value:
        return value
    p = Path(os.path.expandvars(os.path.expanduser(value)))
    return str(p if p.is_absolute() else Path(base) / p)


def default_path() -> Path:
    return Path(os.environ.get("POTATOR_CONFIG") or "config.toml")


def read_config(path: Path) -> dict:
    """The parsed TOML file, refused if it holds anything that looks like a key."""
    path = Path(path)
    if not path.exists():
        raise ConfigError(
            f"Config file not found: {path}. Pass --config FILE or run from the folder that has config.toml."
        )
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path} is not valid TOML: {e}") from e
    check_no_secrets(data)
    unknown = set(data) - set(PROXY_KEYS) - {"models", "agent"}
    if unknown:
        raise ConfigError(f"Unknown table(s) {sorted(unknown)}. Allowed: {sorted([*PROXY_KEYS, 'models', 'agent'])}.")
    for table, keys in PROXY_KEYS.items():
        section = data.get(table, {})
        if not isinstance(section, dict):
            raise ConfigError(f"[{table}] must be a table.")
        if extra := set(section) - keys:
            raise ConfigError(f"[{table}]: unknown setting(s) {sorted(extra)}. Allowed: {sorted(keys)}.")
    return data


def agent_settings(data: dict, executor_context: int = 0) -> dict:
    """AGENT_DEFAULTS overridden by the [agent.*] tables, type-checked; window capped to the executor's context."""
    cfg = {k: dict(v) for k, v in AGENT_DEFAULTS.items()}
    for sec, vals in data.get("agent", {}).items():
        if sec not in cfg or not isinstance(vals, dict):
            raise ConfigError(f"unknown table [agent.{sec}]. Allowed: {sorted(cfg)}.")
        for k, v in vals.items():
            if k not in cfg[sec]:
                raise ConfigError(f"[agent.{sec}]: unknown setting {k!r}. Allowed: {sorted(cfg[sec])}.")
            want = type(AGENT_DEFAULTS[sec][k])
            if not isinstance(v, want) or (want is int and isinstance(v, bool)):
                raise ConfigError(f"[agent.{sec}].{k} must be {want.__name__}, got {v!r}")
            cfg[sec][k] = v
    if executor_context:
        cfg["window"]["tokens"] = min(cfg["window"]["tokens"], executor_context)
    if not 1 <= cfg["planner"]["min_steps"] <= cfg["planner"]["max_steps"] <= 14:
        raise ConfigError("[agent.planner]: min_steps / max_steps must satisfy 1 <= min_steps <= max_steps <= 14.")
    if cfg["window"]["fat_margin"] >= cfg["window"]["tokens"]:
        raise ConfigError("[agent.window]: fat_margin must be below tokens (and below models.executor.context).")
    if cfg["steps"]["auto_calls"] < 1 or cfg["executor"]["max_calls"] < 1:
        raise ConfigError("[agent.steps].auto_calls and [agent.executor].max_calls must be at least 1.")
    return cfg


def _retrieval(d: dict, notes: list[str], base: Path) -> dict:
    """The Config fields of embeddings, reranker and search, with what one switch implies for the others."""
    em, rr, search = d.get("embeddings", {}), d.get("reranker", {}), d.get("search", {})
    emb_on = em.get("enabled", bool(em))  # no [embeddings] table = not configured = off
    if emb_on and not em.get("base_url"):
        raise ConfigError("[embeddings] needs base_url (or set enabled = false to search by exact words, BM25).")
    rr_on = rr.get("enabled", bool(rr))
    if rr_on and not rr.get("url"):
        raise ConfigError("[reranker] needs url (or set enabled = false).")
    if rr.get("manage", False):
        if not rr.get("model_path"):
            raise ConfigError("reranker.manage = true requires reranker.model_path")
        if rr.get("idle_seconds", 120) < 0:
            raise ConfigError("reranker.idle_seconds must be >= 0")
        if not sys.platform.startswith("linux"):
            raise ConfigError(
                "reranker.manage = true only works on Linux (it uses prctl to stop the reranker if the "
                "proxy dies). Start the reranker yourself and set manage = false."
            )
    method = search.get("method", "embeddings")
    if method not in SEARCH_METHODS:
        raise ConfigError(f"invalid search.method: {method!r}")
    if not emb_on:
        # the reranker only re-scores the embeddings' top 50, so without embeddings there is none
        method = "bm25" if method == "embeddings" else method
        rr_on = False
        notes.append(
            "Embeddings are disabled: old turns are searched by exact words (BM25), not by meaning, and the "
            "reranker is off. This works for names and keywords but misses paraphrases."
        )
    stop = search.get("extra_stopwords", [])
    if not (isinstance(stop, list) and all(isinstance(w, str) for w in stop)):
        raise ConfigError("search.extra_stopwords must be a list of words.")
    return dict(
        embeddings_url=em.get("base_url", "").rstrip("/") + "/embeddings" if emb_on else "",
        embeddings_enabled=emb_on,
        embeddings_model=em.get("model", ""),
        embeddings_api_key_env=em.get("api_key_env", ""),
        reranker_url=rr.get("url", ""),
        reranker_batch_tokens=rr.get("batch_tokens", 2048),
        reranker_enabled=rr_on,
        reranker_manage=rr.get("manage", False),
        reranker_idle_seconds=rr.get("idle_seconds", 120),
        reranker_binary=rr.get("binary", "llama-server"),
        reranker_model_path=resolve_path(rr.get("model_path", ""), base),
        reranker_ctx_size=rr.get("ctx_size", 4096),
        reranker_n_gpu_layers=rr.get("n_gpu_layers", 99),
        reranker_device=rr.get("device", ""),
        reranker_startup_timeout_s=rr.get("startup_timeout_s", 60),
        reranker_log_path=resolve_path(rr.get("log_path", "reranker.log"), base),
        reranker_model=rr.get("model", ""),
        reranker_api_key_env=rr.get("api_key_env", ""),
        search_method=method,
        search_extra_stopwords=tuple(stop),
    )


def _budget(d: dict, context: int, max_tokens: int) -> dict:
    bud = d.get("budget", {})
    policy = bud.get("recent_policy", "batch")
    if policy not in ("turn_by_turn", "batch"):
        raise ConfigError(f"invalid budget.recent_policy: {policy!r}")
    prune_at, prune_keep = float(bud.get("prune_at", 0.0)), float(bud.get("prune_keep", 0.5))
    if not 0.0 <= prune_at < 1.0:
        raise ConfigError(f"invalid budget.prune_at: {prune_at!r} (0 = off, else a fraction below 1)")
    if not 0.0 < prune_keep < 1.0:
        raise ConfigError(f"invalid budget.prune_keep: {prune_keep!r}")
    if prune_at > 0 and int(prune_at * context) > context - max_tokens:
        raise ConfigError("budget.prune_at * context must not exceed context - max_tokens")
    return dict(
        policy=policy,
        prune_at=prune_at,
        prune_keep=prune_keep,
        block_tokens=bud.get("block_tokens", 2500),
        n_blocks=bud.get("n_blocks", 5),
    )


def _choice(d: dict, table: str, key: str, default: str, allowed: tuple) -> str:
    value = d.get(table, {}).get(key, default)
    if value not in allowed:
        raise ConfigError(f"invalid {table}.{key}: {value!r}. Allowed: {list(allowed)}.")
    return value


def load_config(path: str | Path | None = None) -> Config:
    """The proxy settings of the config file ($POTATOR_CONFIG or ./config.toml by default)."""
    path = Path(path) if path else default_path()
    d = read_config(path)
    base = path.resolve().parent
    roles = load_roles(d)
    reader = roles["reader"]
    if not reader.enabled:
        raise ConfigError("[models.reader] cannot be disabled: it is the model behind the proxy.")
    if reader.context <= 0:
        raise ConfigError("[models.reader].context (the model's context window in tokens) is required, e.g. 32000.")
    executor = roles.get("executor")
    agent_settings(d, executor.context if executor else 0)  # an agent typo fails here too, not only in run_agent

    notes: list[str] = []
    retrieval = _retrieval(d, notes, base)
    bud = _budget(d, reader.context, reader.max_tokens)
    host = d.get("server", {}).get("host", "127.0.0.1")
    if host not in ("127.0.0.1", "localhost", "::1"):
        notes.append(
            f"WARNING: the proxy listens on {host}, not only on this machine, and it has NO authentication: "
            "anyone who can reach it can spend your API credits and read stored conversations. "
            "Use 127.0.0.1 unless the network is trusted."
        )
    try:
        return Config(
            **retrieval,
            host=host,
            port=d.get("server", {}).get("port", 8100),
            model_url=reader.base_url.rstrip("/"),
            total_window=reader.context,
            output_reserve=reader.max_tokens,
            block_tokens=bud["block_tokens"],
            n_blocks=bud["n_blocks"],
            recent_policy=bud["policy"],
            prune_at=bud["prune_at"],
            prune_keep=bud["prune_keep"],
            search_query=_choice(d, "search", "query", "last_message", ("last_message", "last_exchange")),
            memory_position=_choice(
                d, "memory", "position", "right_before_last_message", ("before_recent", "right_before_last_message")
            ),
            memory_style=_choice(d, "memory", "style", "conversation", MEMORY_STYLES),
            pieces_char_threshold=d.get("pieces", {}).get("char_threshold", 1600),
            store_directory=resolve_path(d.get("store", {}).get("directory", "store"), base),
            logs_path=resolve_path(d.get("logs", {}).get("path", "logs/proxy.jsonl"), base),
            prompts_path=resolve_path(d.get("logs", {}).get("prompts_path", ""), base),
            system_suffix=d.get("prompt", {}).get("system_suffix", ""),
            model_name=reader.model,
            model_api_key_env=reader.api_key_env,
            model_extra=dict(reader.extra),
            model_max_tokens=reader.max_tokens,
            tokenizer_mode=reader.tokenizer,
            token_margin=reader.token_margin,
            notes=tuple(notes),
        )
    except ValueError as e:  # Config.__post_init__
        raise ConfigError(str(e)) from e
