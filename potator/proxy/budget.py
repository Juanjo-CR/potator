"""Assembles the prompt: [system] + [memory] + [recent turns] + [last message] within the token budget.

Everything but build_context() is pure (no I/O). build_context() falls back to plain truncation, never raises,
when embeddings or the reranker fail."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import httpx

from ..config import Config
from .blocks import Block, build_blocks, score_blocks, select_top_blocks
from .lexical import BM25, char_trigrams
from .reranker import Lease, RerankerManager
from .retrieval import RetrievalError, cosine_similarity, get_embeddings, rerank
from .store import Conversation, StoredPiece, Turn

logger = logging.getLogger("potator")

TokenCounter = Callable[[str], int]


@dataclass
class AssemblyResult:
    passthrough: bool
    messages: list[dict]
    retrieved_blocks: list[Block] = field(default_factory=list)
    recent_range: tuple[int, int] | None = None
    fallback_reason: str | None = None
    # "unused" (no rerank this request) | "disabled" (reranker switched off) | "cold" | "warm" | "external"
    reranker_state: str = "unused"
    recent_trimmed: bool = False  # batch policy: the window was cut on this request
    pruned_range: tuple[int, int] | None = None  # turns that left the verbatim window on this request
    recent_start: int | None = None  # batch policy: first turn of the verbatim window after this request
    timings: dict[str, float] = field(default_factory=dict)
    # set when the system prompt and the last message do not fit the context limit (the system is never pruned)
    warning: dict | None = None

    def warning_header(self) -> str | None:
        """Value of the X-Potator-Warning response header, or None."""
        w = self.warning
        if not w:
            return None
        return (
            f"{w['code']}; system_tokens={w['system_tokens']}; last_message_tokens={w['last_message_tokens']}; "
            f"limit={w['limit']}"
        )


def with_system_suffix(system_prompt: str, suffix: str) -> str:
    """Appends `suffix` (config `prompt.system_suffix`) at the end of the system prompt, separated by a blank
    line; if the request has no system prompt, the suffix alone is the system prompt. "" leaves it untouched."""
    if not suffix:
        return system_prompt
    return f"{system_prompt}\n\n{suffix}" if system_prompt else suffix


# "conversation" is the wording the published measurements used (results/README.md); "story" also marks the memory as
# the past, because role-play readers answered its last line instead of the current message.
MEMORY_HEADERS = {
    "conversation": "[Retrieved memory]",
    "story": (
        "[Retrieved memory: earlier events of this story, already played. They are background, not the "
        "current conversation: do not continue or answer them, reply only to the current message.]"
    ),
}
MEMORY_HEADER = MEMORY_HEADERS["conversation"]


def fits_budget(system_prompt: str, turns: list[Turn], token_counter: TokenCounter, prompt_budget: int) -> bool:
    total = token_counter(system_prompt) if system_prompt else 0
    for t in turns:
        total += token_counter(t.size_text())
    return total <= prompt_budget


def pick_recent_turns(
    candidates: list[Turn], token_counter: TokenCounter, budget: int
) -> tuple[list[Turn], list[Turn]]:
    """(recent, older), both chronological: the newest turns that fit in `budget`, cut at a turn boundary."""
    if budget <= 0:
        return [], list(candidates)
    recent: list[Turn] = []
    used = 0
    for t in reversed(candidates):
        t_tokens = token_counter(t.size_text())
        if recent and used + t_tokens > budget:
            break
        recent.append(t)
        used += t_tokens
    recent.reverse()
    older = candidates[: len(candidates) - len(recent)]
    return recent, older


def pick_recent_batch(
    candidates: list[Turn], token_counter: TokenCounter, limit: int, start_idx: int, keep: float = 0.5
) -> tuple[list[Turn], list[Turn], bool]:
    """(recent, older, trimmed) for the "batch" policy.

    The window starts at `start_idx` and is left alone while it fits in `limit` (a stable prefix the server can cache);
    past the limit it is cut in one go to the newest turns that fit in `keep` * limit."""
    recent = [t for t in candidates if t.idx >= start_idx]
    if recent and sum(token_counter(t.size_text()) for t in recent) <= limit:
        return recent, candidates[: len(candidates) - len(recent)], False
    recent, older = pick_recent_turns(candidates, token_counter, int(limit * keep))
    return recent, older, True


def keep_tool_pairs(before_last: list[Turn], recent: list[Turn], last_message: Turn) -> tuple[list[Turn], list[Turn]]:
    """(recent, older) with the cut moved so that no tool call is separated from its result.

    The window never starts on a tool result. If the last message is a tool result, the whole current exchange stays
    in the window even over budget, from the user message that opened it (chat templates such as Qwen's raise
    "No user query found" without one). `recent` must be a suffix of `before_last`."""
    s = len(before_last) - len(recent)
    while s < len(before_last) and before_last[s].role == "tool":
        s += 1
    if last_message.role == "tool":
        h = len(before_last)
        while h > 0 and before_last[h - 1].role == "tool":
            h -= 1
        s = min(s, max(h - 1, 0))
        opened_by = next((i for i in range(len(before_last) - 1, -1, -1) if before_last[i].role == "user"), None)
        if opened_by is not None:
            s = min(s, opened_by)
    return before_last[s:], before_last[:s]


def fit_blocks_to_budget(
    blocks_by_score_desc: list[Block], token_counter: TokenCounter, budget: int, style: str = "conversation"
) -> list[Block]:
    """Greedy fit in score order: a block that does not fit is skipped and smaller, lower-scored ones are tried."""
    chosen: list[Block] = []
    used = 0
    for b in blocks_by_score_desc:
        rendered = b.render(style)
        if not rendered:
            continue
        b_tokens = token_counter(rendered)
        if used + b_tokens > budget:
            continue
        chosen.append(b)
        used += b_tokens
    return sorted(chosen, key=lambda b: b.start_turn)


def build_search_query(last_message: Turn, previous: Turn | None, mode: str) -> str:
    if mode == "last_message" or previous is None:
        return last_message.content
    return f"{previous.content}\n{last_message.content}"


def assemble_messages(
    system_prompt: str,
    memory_text: str,
    recent_turns: list[Turn],
    last_message: Turn,
    position: str,
    style: str = "conversation",
) -> list[dict]:
    """The outgoing messages.

    The memory is never a message of its own (Qwen-family templates reject a system message that is not the first):
    "before_recent" appends it to the leading system message, "right_before_last_message" puts it at the top of the
    last message."""
    memory_section = f"{MEMORY_HEADERS[style]}\n\n{memory_text}" if memory_text else ""
    if last_message.role == "tool":
        position = "before_recent"  # never glue the memory to the result of a tool
    messages: list[dict] = []

    if position == "before_recent" and memory_section:
        system_content = f"{system_prompt}\n\n{memory_section}" if system_prompt else memory_section
    else:
        system_content = system_prompt
    if system_content:
        messages.append({"role": "system", "content": system_content})

    messages.extend(t.message() for t in recent_turns)

    last = last_message.message()
    if position == "right_before_last_message" and memory_section:
        last["content"] = f"{memory_section}\n\n[Current message]\n{last['content']}"
    messages.append(last)
    return messages


def _release_when_done(task: asyncio.Task[Lease]) -> None:
    """Releases a lease that finishes starting after the request gave up on it (embeddings failed meanwhile)."""

    def cb(t: asyncio.Task[Lease]) -> None:
        if t.cancelled() or t.exception() is not None:
            return
        asyncio.get_running_loop().create_task(t.result().release())

    task.add_done_callback(cb)


async def _retrieve_memory(
    client: httpx.AsyncClient,
    config: Config,
    older_turns: list[Turn],
    stored_pieces: list[StoredPiece],
    query: str,
    token_counter: TokenCounter,
    memory_budget: int,
    timings: dict[str, float],
    reranker: RerankerManager | None = None,
) -> tuple[list[Block], str]:
    """(budget-fitted memory blocks, reranker state). Raises RetrievalError; the caller decides the fallback."""
    t0 = time.monotonic()
    older_idx = {t.idx for t in older_turns}
    candidates = [p for p in stored_pieces if p.turn_idx in older_idx]
    if not candidates:
        return [], "unused"
    if config.reranker_enabled:
        piece_scores, state = await _reranked_scores(client, config, candidates, query, timings, reranker)
    else:
        # each block is ranked by its best piece over every piece older than the recent window
        if config.search_method.startswith("bm25"):
            terms = char_trigrams if config.search_method == "bm25_trigrams" else None
            scores, _ = BM25([p.text for p in candidates], terms, config.search_extra_stopwords).scores(query)
        else:
            query_emb = await _query_embedding(client, config, query)
            scores = [cosine_similarity(query_emb, p.embedding) for p in candidates]
        piece_scores, state = _best_per_turn(zip(candidates, scores, strict=True)), "disabled"
        timings.update(embeddings_s=time.monotonic() - t0, rerank_s=0.0, reranker_load_s=0.0)
    blocks = build_blocks(older_turns, token_counter, config.block_tokens)
    score_blocks(blocks, piece_scores)
    top_blocks = sorted(select_top_blocks(blocks, config.n_blocks), key=lambda b: -b.score)
    return fit_blocks_to_budget(top_blocks, token_counter, memory_budget, config.memory_style), state


def _best_per_turn(scored, floor: float = float("-inf")) -> dict[int, float]:
    """turn index -> best score among its (piece, score) pairs."""
    best: dict[int, float] = {}
    for p, score in scored:
        best[p.turn_idx] = max(best.get(p.turn_idx, floor), score)
    return best


async def _query_embedding(client: httpx.AsyncClient, config: Config, query: str) -> list[float]:
    vectors = await get_embeddings(
        client, config.embeddings_url, [query], config.embeddings_headers(), config.embeddings_model
    )
    return vectors[0]


async def _reranked_scores(
    client: httpx.AsyncClient,
    config: Config,
    candidates: list[StoredPiece],
    query: str,
    timings: dict[str, float],
    reranker: RerankerManager | None,
) -> tuple[dict[int, float], str]:
    """The reranker's best score per turn over the 50 pieces most similar by embeddings, and the reranker state."""
    t0 = time.monotonic()
    # start the reranker while the query is embedded, so a cold load overlaps with that step
    lease_task = asyncio.create_task(reranker.acquire()) if reranker is not None else None
    lease: Lease | None = None
    state = "external"
    timings["reranker_load_s"] = 0.0
    scored: list[tuple[StoredPiece, float]] = []
    try:
        query_emb = await _query_embedding(client, config, query)
        top50 = sorted(candidates, key=lambda p: cosine_similarity(query_emb, p.embedding), reverse=True)[:50]
        timings["embeddings_s"] = time.monotonic() - t0
        if lease_task is not None:
            lease = await lease_task
            state, timings["reranker_load_s"] = lease.state, lease.load_s
        t0 = time.monotonic()
        # pieces are capped at ~400 tokens, so batch_tokens // 500 of them stay under the server's batch size
        batch_size = max(1, config.reranker_batch_tokens // 500)
        for i in range(0, len(top50), batch_size):
            batch = top50[i : i + batch_size]
            scores = await rerank(
                client,
                config.reranker_url,
                query,
                [p.text for p in batch],
                config.reranker_batch_tokens,
                config.reranker_headers(),
                config.reranker_model,
            )
            scored.extend(zip(batch, scores, strict=False))
        timings["rerank_s"] = time.monotonic() - t0
    finally:
        if lease is not None:
            await lease.release()
        elif lease_task is not None:
            _release_when_done(lease_task)
    return _best_per_turn(scored, floor=0.0), state


def _system_does_not_fit(
    conversation: Conversation,
    system_prompt: str,
    before_last: list[Turn],
    last_message: Turn,
    config: Config,
    system_tokens: int,
    last_tokens: int,
    elapsed: float,
) -> AssemblyResult:
    """System prompt and last message alone exceed the limit: send them (plus the call a final tool result needs),
    no memory, and leave the stored window start as it was."""
    recent, _ = keep_tool_pairs(before_last, [], last_message)
    warning = dict(
        code="system-exceeds-limit",
        system_tokens=system_tokens,
        last_message_tokens=last_tokens,
        limit=config.context_limit,
    )
    logger.warning(
        "system prompt (%d tokens) + last message (%d) exceed the context limit (%d): sending the minimal "
        "window, no memory",
        system_tokens,
        last_tokens,
        config.context_limit,
    )
    messages = assemble_messages(system_prompt, "", recent, last_message, config.memory_position, config.memory_style)
    return AssemblyResult(
        passthrough=False,
        messages=messages,
        recent_range=(recent[0].idx, recent[-1].idx) if recent else None,
        recent_start=conversation.recent_start if config.recent_policy == "batch" else None,
        timings={"preprocess_s": elapsed, "assembly_s": elapsed},
        warning=warning,
    )


def _pick_window(
    conversation: Conversation,
    before_last: list[Turn],
    last_message: Turn,
    config: Config,
    token_counter: TokenCounter,
    budget: int,
) -> tuple[list[Turn], list[Turn], bool]:
    """(recent, older, trimmed) under the configured recent policy, with no tool call cut from its result."""
    if config.recent_policy == "batch":
        recent, _, trimmed = pick_recent_batch(
            before_last, token_counter, budget, conversation.recent_start, config.prune_keep
        )
        recent, older = keep_tool_pairs(before_last, recent, last_message)
        conversation.recent_start = recent[0].idx if recent else len(before_last)
        return recent, older, trimmed
    recent, _ = pick_recent_turns(before_last, token_counter, budget)
    recent, older = keep_tool_pairs(before_last, recent, last_message)
    return recent, older, False


async def build_context(
    conversation: Conversation,
    system_prompt: str,
    all_turns: list[Turn],
    config: Config,
    token_counter: TokenCounter,
    client: httpx.AsyncClient,
    reranker: RerankerManager | None = None,
) -> AssemblyResult:
    timings: dict[str, float] = {}
    t_pre0 = time.monotonic()

    if fits_budget(system_prompt, all_turns, token_counter, config.context_limit):
        messages = [{"role": "system", "content": system_prompt}] if system_prompt else []
        messages.extend(t.message() for t in all_turns)
        elapsed = time.monotonic() - t_pre0
        return AssemblyResult(
            passthrough=True, messages=messages, timings={"preprocess_s": elapsed, "assembly_s": elapsed}
        )

    last_message = all_turns[-1]
    before_last = all_turns[:-1]
    system_tokens, last_tokens = token_counter(system_prompt or ""), token_counter(last_message.size_text())
    if system_tokens + last_tokens > config.context_limit:
        return _system_does_not_fit(
            conversation,
            system_prompt,
            before_last,
            last_message,
            config,
            system_tokens,
            last_tokens,
            time.monotonic() - t_pre0,
        )
    fixed_tokens = system_tokens + last_tokens + token_counter(MEMORY_HEADERS[config.memory_style])
    remaining = max(config.context_limit - fixed_tokens, 0)
    recent_budget = max(remaining - config.max_memory_budget, 0)

    batch = config.recent_policy == "batch"
    start_before = conversation.recent_start
    recent, older, trimmed = _pick_window(conversation, before_last, last_message, config, token_counter, recent_budget)
    timings["preprocess_s"] = time.monotonic() - t_pre0

    fallback_reason = None
    blocks: list[Block] = []
    reranker_state = "unused"
    if older:
        previous = before_last[-1] if before_last else None
        query = build_search_query(last_message, previous, config.search_query)
        memory_budget = remaining - sum(token_counter(t.size_text()) for t in recent)
        try:
            blocks, reranker_state = await _retrieve_memory(
                client, config, older, conversation.pieces, query, token_counter, memory_budget, timings, reranker
            )
        except RetrievalError as e:
            logger.warning("retrieval failed (%s), falling back to plain truncation", e)
            fallback_reason = str(e)
            # no memory: the recent window gets the whole remaining budget instead
            recent, older, trimmed = _pick_window(
                conversation, before_last, last_message, config, token_counter, remaining
            )

    memory_text = "\n\n".join(b.render(config.memory_style) for b in blocks)
    messages = assemble_messages(
        system_prompt, memory_text, recent, last_message, config.memory_position, config.memory_style
    )
    recent_range = (recent[0].idx, recent[-1].idx) if recent else None
    pruned_range = (
        (start_before, conversation.recent_start - 1)
        if batch and trimmed and conversation.recent_start > start_before
        else None
    )
    timings["assembly_s"] = time.monotonic() - t_pre0  # whole build_context, incl. embeddings + reranker load + rerank
    return AssemblyResult(
        passthrough=False,
        messages=messages,
        retrieved_blocks=blocks,
        recent_range=recent_range,
        fallback_reason=fallback_reason,
        reranker_state=reranker_state,
        recent_trimmed=trimmed,
        pruned_range=pruned_range,
        recent_start=conversation.recent_start if batch else None,
        timings=timings,
    )
