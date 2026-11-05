"""`potator check` tests every configured endpoint and explains each problem; `potator serve` starts the proxy.

`check` sends no chat request unless --ping is given (one 1-token request per role: a fraction of a cent on a paid API).
"""

from __future__ import annotations

import argparse
import difflib
import os
import sys
from pathlib import Path

import httpx
import uvicorn

from .config import Config, default_path, load_config, read_config
from .models import ConfigError, Role, load_roles

OK, WARN, FAIL = "[ OK ]", "[WARN]", "[FAIL]"


def _connect_problem(url: str, e: Exception) -> str:
    if isinstance(e, httpx.ConnectError):
        return (
            f"cannot connect to {url}. Is the server running and is the address/port right?"
            f" (`curl {url}` should answer)"
        )
    if isinstance(e, httpx.TimeoutException):
        return f"{url} did not answer in time (the server may be loading a model or is behind a firewall)."
    return f"request to {url} failed: {type(e).__name__}: {e}"


def _http_problem(r: httpx.Response, api_key_env: str) -> str:
    c = r.status_code
    if c in (401, 403):
        which = f"the key in ${api_key_env}" if api_key_env else "no key (api_key_env is empty)"
        return f"the server rejected the credentials (HTTP {c}); you sent {which}. Check the key for this service."
    if c == 404:
        return (
            "HTTP 404: this address has no such endpoint. For most servers base_url must end in /v1 "
            "(OpenRouter: https://openrouter.ai/api/v1)."
        )
    if c == 429:
        return "HTTP 429: rate limit or no credit on the account."
    return f"HTTP {c}: {r.text[:200]!r}"


def _model_entries(payload) -> list[dict]:
    if not isinstance(payload, dict):
        return []
    items = payload.get("data") if payload.get("data") is not None else payload.get("models")
    return [m for m in items or [] if isinstance(m, dict)]


def _reported_context(m: dict) -> int:
    for k in ("context_length", "max_model_len", "n_ctx", "context_window", "max_context_length"):
        if isinstance(m.get(k), int):
            return m[k]
    meta = m.get("meta") or {}
    return int(meta.get("n_ctx", 0) or 0) if isinstance(meta, dict) else 0


def _check_model_listed(r: Role, entries: list[dict]) -> tuple[str, str] | None:
    ids = [str(m.get("id") or m.get("name") or "") for m in entries]
    if not r.model:
        return (
            WARN,
            f"models.{r.name}.model is empty: the server will use its default model (some servers reject that).",
        )
    if not ids:
        return None
    match = [
        m
        for m, i in zip(entries, ids, strict=False)
        if i in (r.model, f"{r.model}:latest") or i.split("/")[-1] == r.model
    ]
    if not match:
        close = difflib.get_close_matches(r.model, ids, n=3, cutoff=0.4)
        hint = f" Did you mean: {', '.join(close)}?" if close else f" First models listed: {', '.join(ids[:5])}."
        return FAIL, f"models.{r.name}.model = {r.model!r} is not in the server's model list.{hint}"
    rep = _reported_context(match[0])
    if rep and r.context and r.context > rep:
        return FAIL, (
            f"models.{r.name}.context = {r.context} but the server reports a maximum of {rep} tokens "
            "for this model. Lower context."
        )
    if rep:
        return OK, f"models.{r.name}: model found; server context {rep} >= configured {r.context}."
    return OK, (
        f"models.{r.name}: model found. The server does not report its context, "
        f"so context = {r.context} cannot be verified."
    )


def check_role(r: Role, client: httpx.Client, ping: bool) -> list[tuple[str, str]]:
    label = f"models.{r.name} ({r.base_url}, model {r.model or '<none set>'})"
    try:
        headers = r.headers()
        resp = client.get(r.models_url, headers=headers)
    except ConfigError as e:
        return [(FAIL, f"{label}: {e}")]
    except httpx.HTTPError as e:
        return [(FAIL, f"{label}: {_connect_problem(r.base_url, e)}")]
    out: list[tuple[str, str]] = []
    if resp.status_code == 404:
        out.append(
            (
                WARN,
                f"{label}: the server does not list models (HTTP 404 on /models): cannot verify that the model exists.",
            )
        )
    elif resp.status_code >= 400:
        return [(FAIL, f"{label}: {_http_problem(resp, r.api_key_env)}")]
    else:
        try:
            entries = _model_entries(resp.json())
        except ValueError:
            entries = []
        out.append((OK, f"{label}: connected ({len(entries)} models listed)."))
        if found := _check_model_listed(r, entries):
            out.append(found)
    if ping and not any(s == FAIL for s, _ in out):
        out.append(_ping(r, client, headers))
    return out


def _ping(r: Role, client: httpx.Client, headers: dict) -> tuple[str, str]:
    body = r.body([{"role": "user", "content": "Reply with: ok"}], max_tokens=8)
    try:
        resp = client.post(r.chat_url, json=body, headers=headers, timeout=120)
    except httpx.HTTPError as e:
        return FAIL, f"models.{r.name}: test request failed: {_connect_problem(r.chat_url, e)}"
    if resp.status_code >= 400:
        return FAIL, f"models.{r.name}: test request failed: {_http_problem(resp, r.api_key_env)}"
    return OK, f"models.{r.name}: test request answered (1 short reply)."


def check_embeddings(cfg: Config, client: httpx.Client) -> tuple[str, str]:
    if not cfg.embeddings_enabled:
        return (
            WARN,
            "embeddings: disabled. Old turns are searched by exact words (BM25), not by meaning; the reranker is off.",
        )
    url = cfg.embeddings_url
    body = {"input": ["ping"], **({"model": cfg.embeddings_model} if cfg.embeddings_model else {})}
    try:
        r = client.post(url, json=body, headers=cfg.embeddings_headers())
    except ConfigError as ex:
        return FAIL, f"embeddings: {ex}"
    except httpx.HTTPError as ex:
        return (
            FAIL,
            f"embeddings ({url}): {_connect_problem(url, ex)} Or set embeddings.enabled = false (exact-word search).",
        )
    if r.status_code >= 400:
        return FAIL, f"embeddings ({url}): {_http_problem(r, cfg.embeddings_api_key_env)}"
    try:
        n = len(r.json()["data"][0]["embedding"])
    except (ValueError, KeyError, IndexError, TypeError):
        return FAIL, f"embeddings ({url}): the answer is not an OpenAI-style embeddings response."
    return OK, f"embeddings ({url}): working, vectors of {n} numbers."


def check_reranker(cfg: Config, client: httpx.Client) -> tuple[str, str]:
    if not cfg.reranker_enabled:
        return WARN, "reranker: off (no second-stage re-scoring; blocks are ranked by embedding similarity or BM25)."
    if cfg.reranker_manage:
        if Path(cfg.reranker_model_path).exists():
            return OK, "reranker: managed by Potator (started on demand)."
        return FAIL, f"reranker: model file not found: {cfg.reranker_model_path}"
    url = cfg.reranker_url
    body = {"query": "ping", "documents": ["pong"], **({"model": cfg.reranker_model} if cfg.reranker_model else {})}
    try:
        r = client.post(url, json=body, headers=cfg.reranker_headers())
    except ConfigError as ex:
        return FAIL, f"reranker: {ex}"
    except httpx.HTTPError as ex:
        return FAIL, f"reranker ({url}): {_connect_problem(url, ex)} Or set reranker.enabled = false."
    if r.status_code >= 400:
        return FAIL, f"reranker ({url}): {_http_problem(r, cfg.reranker_api_key_env)}"
    return OK, f"reranker ({url}): working."


NOT_CONFIGURED = {
    "planner": "models.planner: not configured / disabled. The agent gear runs without a planner (automatic steps).",
    "executor": "models.executor: not configured. Only needed by the agent gear.",
}


def run_check(path: Path, ping: bool = False, out=print) -> int:
    """Prints one line per finding; returns 1 if anything failed, else 0."""
    try:
        cfg = load_config(path)
        roles = load_roles(read_config(path))
    except ConfigError as e:
        out(f"{FAIL} {e}")
        return 1
    results = [(OK, f"config file {path}: valid, no keys inside (keys are read from the environment).")]
    results += [(WARN, n) for n in cfg.notes]
    with httpx.Client(timeout=20.0) as client:
        for name in ("reader", "planner", "executor"):
            r = roles.get(name)
            if r is not None and r.enabled:
                results.extend(check_role(r, client, ping))
            elif name in NOT_CONFIGURED:
                results.append((WARN, NOT_CONFIGURED[name]))
        results.append(check_embeddings(cfg, client))
        results.append(check_reranker(cfg, client))
    for status, msg in results:
        out(f"{status} {msg}")
    bad = sum(1 for s, _ in results if s == FAIL)
    out(f"\n{bad} problem(s) found." if bad else "\nEverything configured is reachable.")
    return 1 if bad else 0


def serve(path: Path) -> int:
    try:
        os.environ["POTATOR_CONFIG"] = str(path.resolve())
        cfg = load_config(path)
        for role in load_roles(read_config(path)).values():
            if role.enabled:
                role.headers()  # a key named in the config but missing from the environment stops us here
        cfg.embeddings_headers(), cfg.reranker_headers()
    except ConfigError as e:
        print(f"Potator will not start: {e}", file=sys.stderr)
        return 2
    for n in cfg.notes:
        print(n, file=sys.stderr)
    uvicorn.run("potator.proxy.server:app", host=cfg.host, port=cfg.port)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="potator", description="Context pruning for LLMs behind any OpenAI-compatible API."
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, help_ in (("check", "test every configured endpoint and explain problems"), ("serve", "start the proxy")):
        p = sub.add_parser(name, help=help_)
        p.add_argument(
            "--config",
            "-c",
            type=Path,
            default=default_path(),
            help="config file (default: $POTATOR_CONFIG or ./config.toml)",
        )
        if name == "check":
            p.add_argument(
                "--ping",
                action="store_true",
                help="also send one 1-token chat request per model role (costs a fraction of a cent on paid APIs)",
            )
    a = ap.parse_args(argv)
    return run_check(a.config, a.ping) if a.cmd == "check" else serve(a.config)
