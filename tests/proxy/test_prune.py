import asyncio
import json
from pathlib import Path

import pytest
from test_budget import count, mk_config, mk_turns

from potator.config import load_config
from potator.proxy import budget
from potator.proxy.budget import AssemblyResult, build_context, pick_recent_batch
from potator.proxy.logs import RequestLogger
from potator.proxy.store import Conversation, StoredPiece

CONFIG_TOML = Path(__file__).resolve().parents[2] / "config.toml"


def run(coro):
    return asyncio.run(coro)


def cfg(**kw):
    # window 400, prune at 50 % -> context limit 200; memory reserve 2 * 33 = 66; last message 10
    # -> recent limit 200 - 10 - 66 = 124 tokens; after a prune: 62 tokens (6 turns of 10)
    base = dict(
        total_window=400,
        output_reserve=0,
        block_tokens=30,
        n_blocks=2,
        recent_policy="batch",
        prune_at=0.5,
        reranker_enabled=False,
    )
    base.update(kw)
    return mk_config(**base)


def conv_for(turns, recent_start=0):
    pieces = [StoredPiece(f"t{t.idx}", t.idx, None, t.content, [0.0, 1.0]) for t in turns]
    return Conversation("c", turns=turns, pieces=pieces, indexed_up_to=len(turns), recent_start=recent_start)


@pytest.fixture(autouse=True)
def fake_embeddings(monkeypatch):
    async def embed(client, url, texts, headers=None, model=""):
        return [[1.0, 0.0] for _ in texts]

    monkeypatch.setattr(budget, "get_embeddings", embed)


def test_context_limit_is_the_fraction_of_the_window_when_set():
    assert cfg().context_limit == 200
    assert cfg(prune_at=0.0).context_limit == cfg(prune_at=0.0).prompt_budget == 400


def test_a_conversation_between_the_fraction_and_the_budget_is_not_passed_through_when_pruning_is_on():
    turns = mk_turns(25)  # 250 tokens: above 200, below 400
    on = run(build_context(conv_for(turns), "", turns, cfg(), count, None))
    off = run(build_context(conv_for(turns), "", turns, cfg(prune_at=0.0), count, None))
    assert not on.passthrough and off.passthrough


def test_first_prune_reports_the_range_that_left_the_window_and_later_prunes_are_contiguous():
    all_turns = mk_turns(80)
    conv = conv_for(all_turns)
    ranges, starts = [], []
    for n in range(30, 70):  # one new turn per request
        conv.turns = all_turns[:n]
        res = run(build_context(conv, "", conv.turns, cfg(), count, None))
        assert res.recent_start == conv.recent_start == res.recent_range[0]
        assert sum(count(t.content) for t in all_turns[res.recent_range[0] : n - 1]) <= 124
        if res.recent_trimmed:
            ranges.append(res.pruned_range)
            starts.append(conv.recent_start)
        else:
            assert res.pruned_range is None
    assert len(ranges) >= 4
    assert ranges[0][0] == 0  # the first prune starts from the beginning
    previous_start = 0
    for rng, start in zip(ranges, starts, strict=False):
        assert rng == (previous_start, start - 1)  # contiguous: left the window, nothing skipped
        previous_start = start


def test_keep_fraction_controls_how_much_survives_a_cut():
    turns = mk_turns(40)
    half = pick_recent_batch(turns, count, 200, start_idx=0)[0]
    quarter = pick_recent_batch(turns, count, 200, start_idx=0, keep=0.25)[0]
    assert sum(count(t.content) for t in half) == 100 and sum(count(t.content) for t in quarter) == 50


def test_config_validation_of_the_prune_options(tmp_path):
    text = CONFIG_TOML.read_text()
    assert load_config().prune_at == 0.0 or load_config().prune_at > 0  # loads either way

    def with_values(at, keep):
        p = tmp_path / f"{at}_{keep}.toml"
        t = text.replace("prune_at = 0.0", f"prune_at = {at}") if "prune_at = 0.0" in text else text
        t = t.replace("prune_keep = 0.5", f"prune_keep = {keep}")
        p.write_text(t)
        return p

    ok = load_config(with_values(0.85, 0.5))
    assert ok.prune_at == 0.85 and ok.context_limit == int(0.85 * ok.total_window)
    for bad_at, bad_keep in ((1.0, 0.5), (-0.1, 0.5), (0.95, 0.5), (0.5, 0.0), (0.5, 1.0)):
        with pytest.raises(ValueError):
            load_config(with_values(bad_at, bad_keep))


def test_log_line_carries_the_pruned_range_and_the_limit(tmp_path):
    logger = RequestLogger(str(tmp_path / "p.jsonl"), "batch", 55705)
    assembly = AssemblyResult(
        passthrough=False,
        messages=[],
        recent_trimmed=True,
        pruned_range=(3, 9),
        recent_start=10,
        timings={"assembly_s": 0.1},
    )
    logger.log("conv", 123, assembly, 0.0, 1.0)
    entry = json.loads((tmp_path / "p.jsonl").read_text())
    assert entry["pruned_range"] == [3, 9] and entry["recent_start"] == 10 and entry["context_limit"] == 55705
