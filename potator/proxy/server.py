"""The OpenAI-compatible proxy: a conversation that fits passes untouched, a longer one is rebuilt by budget.py."""

from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

from ..config import Config, load_config
from .budget import build_context, with_system_suffix
from .indexer import index_new_turns
from .logs import RequestLogger
from .reranker import RerankerManager
from .sse import TimingsTap, pick_timings
from .store import Conversation, Store, compute_conversation_id
from .tokenizer import Tokenizer

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("potator")

_config: Config = load_config()
for _note in _config.notes:
    logger.warning(_note)
_reranker: RerankerManager | None = (
    RerankerManager(_config) if (_config.reranker_manage and _config.reranker_enabled) else None
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # fail at startup, not on the first request, when a key named in the config is missing from the environment
    _config.model_headers(), _config.embeddings_headers(), _config.reranker_headers()
    watcher = None
    if _reranker is not None and _config.reranker_idle_seconds > 0:
        watcher = asyncio.create_task(_reranker.run_watcher())
    yield
    if watcher is not None:
        watcher.cancel()
    if _reranker is not None:
        await _reranker.shutdown()


app = FastAPI(title="Potator proxy", lifespan=lifespan)

_store = Store(_config.store_directory)
_request_logger = RequestLogger(
    _config.logs_path, _config.recent_policy, _config.context_limit, _config.search_method, _config.prompts_path
)
_client = httpx.AsyncClient(timeout=httpx.Timeout(600.0, connect=10.0))
_sync_client = httpx.Client(timeout=30.0)
_tokenizers: dict[str | None, Tokenizer] = {}


def _tokenizer_for(model: str | None) -> Tokenizer:
    if model not in _tokenizers:
        _tokenizers[model] = Tokenizer(
            _config.server_root,
            client=_sync_client,
            model=model,
            mode=_config.tokenizer_mode,
            margin=_config.token_margin,
            headers=_config.model_headers(),
        )
    return _tokenizers[model]


@app.exception_handler(httpx.HTTPError)
async def upstream_unreachable(request: Request, exc: httpx.HTTPError):
    """The model server did not answer: say so in the OpenAI error shape instead of a bare 500."""
    return JSONResponse(
        status_code=502,
        content={
            "error": {
                "message": f"Potator could not reach the model server at {_config.model_url} ({type(exc).__name__}). "
                "Is it running? Run `potator check` to test every configured endpoint.",
                "type": "upstream_error",
            }
        },
    )


async def _stored_conversation(messages: list[dict]) -> tuple[Conversation, float]:
    """The stored conversation, reconciled with `messages` and indexed; and the seconds indexing took."""
    conversation_id = compute_conversation_id(messages)
    conversation = _store.load(conversation_id) or Conversation(conversation_id=conversation_id)
    t0 = time.monotonic()
    new_turns, truncated = _store.reconcile(conversation, messages)
    if truncated and not new_turns:
        _store.save(conversation)
    if new_turns:
        await index_new_turns(
            _store,
            conversation,
            new_turns,
            _config.embeddings_url,
            _config.pieces_char_threshold,
            _client,
            _config.embeddings_headers(),
            _config.embeddings_model,
        )
    return conversation, time.monotonic() - t0


async def _forward(outgoing: dict, headers: dict, log):
    """Sends the rebuilt request upstream, streaming or not; `log(generation_s, timings)` runs when it is done."""
    t0 = time.monotonic()
    if outgoing.get("stream"):

        async def proxy_stream():
            tap = TimingsTap()
            async with _client.stream("POST", _config.chat_url, json=outgoing, headers=_config.model_headers()) as up:
                async for chunk in up.aiter_raw():
                    tap.feed(chunk)
                    yield chunk
            log(time.monotonic() - t0, tap.timings)

        return StreamingResponse(proxy_stream(), media_type="text/event-stream", headers=headers)

    r = await _client.post(_config.chat_url, json=outgoing, headers=_config.model_headers())
    try:
        payload = r.json()
    except ValueError:
        message = f"The model server answered HTTP {r.status_code} with a non-JSON body: {r.text[:200]!r}"
        return JSONResponse(status_code=502, content={"error": {"message": message, "type": "upstream_error"}})
    log(time.monotonic() - t0, pick_timings(payload.get("timings")) if isinstance(payload, dict) else None)
    return JSONResponse(content=payload, status_code=r.status_code, headers=headers)


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    body = await request.json()
    if _config.model_name:
        body["model"] = _config.model_name  # the configured model replaces whatever name the client sent
    for k, v in _config.model_extra.items():
        body.setdefault(k, v)  # configured parameters are defaults: the client's own win
    if _config.model_max_tokens:
        body.setdefault("max_tokens", _config.model_max_tokens)
    count_tokens = _tokenizer_for(body.get("model")).count
    messages = body.get("messages", [])
    system_prompt = next((m["content"] for m in messages if m["role"] == "system"), "")
    # the conversation id uses the client's own system prompt; the suffix only changes what is sent on
    effective_system = with_system_suffix(system_prompt, _config.system_suffix)

    conversation, indexing_s = await _stored_conversation(messages)
    recent_start_before = conversation.recent_start
    assembly = await build_context(
        conversation, effective_system, conversation.turns, _config, count_tokens, _client, _reranker
    )
    if conversation.recent_start != recent_start_before:
        _store.save(conversation)

    cid = conversation.conversation_id
    _request_logger.log_prompt(cid, assembly.messages)
    prompt_tokens = sum(count_tokens(m["content"]) for m in assembly.messages)
    warning = assembly.warning_header()

    def log(generation_s: float, timings: dict | None) -> None:
        _request_logger.log(cid, prompt_tokens, assembly, indexing_s, generation_s, timings)

    return await _forward(
        dict(body, messages=assembly.messages), {"X-Potator-Warning": warning} if warning else {}, log
    )


@app.get("/health")
async def health():
    return {"status": "ok"}
