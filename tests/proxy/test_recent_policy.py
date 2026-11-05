import asyncio
from pathlib import Path

import pytest
from test_budget import count, mk_config, mk_turns

from potator.config import load_config
from potator.proxy import budget
from potator.proxy.budget import build_context, pick_recent_batch, pick_recent_turns
from potator.proxy.retrieval import RetrievalError
from potator.proxy.sse import TimingsTap, pick_timings
from potator.proxy.store import Conversation, Store, StoredPiece, Turn

CONFIG_TOML = Path(__file__).resolve().parents[2] / "config.toml"


def run(coro):
    return asyncio.run(coro)


# ---------- pure policy ----------


def test_batch_keeps_window_start_while_it_fits():
    turns = mk_turns(20)  # 10 tokens each
    recent, older, trimmed = pick_recent_batch(turns, count, 100, start_idx=10)
    assert [t.idx for t in recent] == list(range(10, 20))
    assert [t.idx for t in older] == list(range(10))
    assert trimmed is False


def test_batch_cuts_to_half_the_limit_when_it_overflows():
    turns = mk_turns(21)  # window 10..20 = 110 tokens > limit 100
    recent, older, trimmed = pick_recent_batch(turns, count, 100, start_idx=10)
    assert trimmed is True
    assert [t.idx for t in recent] == list(range(16, 21))  # newest 50 tokens
    assert [t.idx for t in older] == list(range(16))


def test_batch_from_scratch_trims_on_first_overflow():
    turns = mk_turns(30)  # start 0 -> 300 tokens > 100
    recent, _, trimmed = pick_recent_batch(turns, count, 100, start_idx=0)
    assert trimmed and sum(count(t.content) for t in recent) <= 50


def test_batch_zero_limit_keeps_nothing_but_never_crashes():
    recent, older, trimmed = pick_recent_batch(mk_turns(5), count, 0, start_idx=0)
    assert recent == [] and len(older) == 5 and trimmed


def _simulate(policy: str, n_turns: int = 80, limit: int = 100):
    """Prompt = recent turns + the newest message (no memory). Returns the
    window start after every step and the tokens llama.cpp would have to
    reprocess (everything after the common prefix with the previous prompt)."""
    all_turns = mk_turns(n_turns)
    start, prev, starts, reprocessed = 0, None, [], []
    for n in range(12, n_turns):
        candidates = all_turns[:n]
        if policy == "batch":
            recent, _, _ = pick_recent_batch(candidates, count, limit, start)
            start = recent[0].idx
        else:
            recent, _ = pick_recent_turns(candidates, count, limit)
        prompt = [t.content for t in recent] + [all_turns[n].content]
        common = 0
        if prev is not None:
            for a, b in zip(prev, prompt, strict=False):
                if a != b:
                    break
                common += count(a)
        reprocessed.append(sum(count(c) for c in prompt) - common)
        starts.append(recent[0].idx)
        prev = prompt
    return starts, reprocessed


def test_turn_by_turn_slides_every_turn_and_batch_does_not():
    tbt_starts, tbt_cost = _simulate("turn_by_turn")
    batch_starts, batch_cost = _simulate("batch")

    def changes(xs):
        return sum(1 for a, b in zip(xs, xs[1:], strict=False) if a != b)

    assert changes(tbt_starts) > 3 * changes(batch_starts)
    # once the window is full, turn-by-turn reprocesses (almost) the whole window every turn
    assert sum(tbt_cost[-30:]) / 30 > 80
    # batch only reprocesses the newest turns between cuts, so it is far cheaper on average
    assert sum(batch_cost[-30:]) / 30 < 0.6 * sum(tbt_cost[-30:]) / 30


# ---------- build_context ----------


def conv_with(turns, recent_start=0):
    pieces = [StoredPiece(f"t{t.idx}", t.idx, None, t.content, [1.0, 0.0]) for t in turns]
    return Conversation("c", turns=turns, pieces=pieces, indexed_up_to=len(turns), recent_start=recent_start)


def patch_retrieval(monkeypatch, embed_fails=False):
    async def embed(client, url, texts, headers=None, model=""):
        if embed_fails:
            raise RetrievalError("embeddings down")
        return [[1.0, 0.0] for _ in texts]

    async def rr(client, url, query, docs, batch_tokens=2048, headers=None, model=""):
        return [0.5 for _ in docs]

    monkeypatch.setattr(budget, "get_embeddings", embed)
    monkeypatch.setattr(budget, "rerank", rr)


def test_build_context_batch_persists_window_start_between_requests(monkeypatch):
    patch_retrieval(monkeypatch)
    cfg = mk_config(total_window=200, block_tokens=30, n_blocks=2, recent_policy="batch")
    all_turns = mk_turns(40)

    async def go():
        conv = conv_with(all_turns[:30])
        first = await build_context(conv, "SYS", conv.turns, cfg, count, None)
        start_after_first = conv.recent_start
        conv.turns = all_turns[:31]  # one more turn arrives
        conv.pieces.append(StoredPiece("t30", 30, None, all_turns[30].content, [1.0, 0.0]))
        second = await build_context(conv, "SYS", conv.turns, cfg, count, None)
        return first, start_after_first, second, conv.recent_start

    first, start1, second, start2 = run(go())
    assert first.recent_trimmed is True and start1 == first.recent_range[0]
    assert second.recent_trimmed is False and start2 == start1
    assert second.recent_range[0] == first.recent_range[0]  # same prefix, window just grew
    assert second.recent_range[1] == first.recent_range[1] + 1


def test_build_context_turn_by_turn_leaves_recent_start_alone(monkeypatch):
    patch_retrieval(monkeypatch)
    cfg = mk_config(total_window=200, block_tokens=30, n_blocks=2, recent_policy="turn_by_turn")
    turns = mk_turns(30)
    conv = conv_with(turns)
    res = run(build_context(conv, "SYS", turns, cfg, count, None))
    assert conv.recent_start == 0 and res.recent_trimmed is False


def test_batch_policy_still_falls_back_when_retrieval_fails(monkeypatch):
    patch_retrieval(monkeypatch, embed_fails=True)
    cfg = mk_config(total_window=200, block_tokens=30, n_blocks=2, recent_policy="batch")
    turns = mk_turns(30)
    res = run(build_context(conv_with(turns), "SYS", turns, cfg, count, None))
    assert "embeddings down" in res.fallback_reason and res.retrieved_blocks == []
    assert sum(count(m["content"]) for m in res.messages) <= cfg.prompt_budget
    assert res.messages[-1]["content"] == turns[-1].content


# ---------- config + store ----------


def test_config_policy_default_and_validation(tmp_path):
    cfg = load_config(CONFIG_TOML)
    # defaults chosen after results/long-session-neutral.md (cache reuse with the batch policy)
    assert (cfg.recent_policy, cfg.memory_position) == ("batch", "right_before_last_message")
    text = CONFIG_TOML.read_text()
    assert 'recent_policy = "batch"' in text
    for value, ok in (("batch", True), ("turn_by_turn", True), ("lote", False)):
        p = tmp_path / f"{value}.toml"
        p.write_text(text.replace('recent_policy = "batch"', f'recent_policy = "{value}"'))
        if ok:
            assert load_config(p).recent_policy == value
        else:
            with pytest.raises(ValueError, match="recent_policy"):
                load_config(p)


def test_store_roundtrips_recent_start(tmp_path):
    store = Store(str(tmp_path))
    store.save(Conversation("abc", turns=[Turn(0, "user", "hi")], recent_start=7))
    assert store.load("abc").recent_start == 7


# ---------- SSE timings tap ----------


def test_timings_tap_reads_final_chunk_even_when_split_mid_line_and_mid_character():
    final = (
        b'data: {"choices":[],"timings":{"prompt_n":123,"cache_n":4000,"prompt_ms":55.5,'
        b'"predicted_n":7,"predicted_ms":90.0,"other":1}}\n\ndata: [DONE]\n\n'
    )
    body = 'data: {"choices":[{"delta":{"content":"ñandú"}}]}\n\n'.encode() + final
    tap = TimingsTap()
    for i in range(0, len(body), 7):  # arbitrary 7-byte chunks
        tap.feed(body[i : i + 7])
    assert tap.timings == {"prompt_n": 123, "cache_n": 4000, "prompt_ms": 55.5, "predicted_n": 7, "predicted_ms": 90.0}


def test_timings_tap_ignores_garbage_and_pick_timings_handles_none():
    tap = TimingsTap()
    tap.feed(b'data: {"timings": oops}\n\ndata: [DONE]\n\n')
    assert tap.timings is None
    assert pick_timings(None) is None and pick_timings({}) is None
    assert pick_timings({"prompt_n": 5, "x": 1}) == {"prompt_n": 5}
