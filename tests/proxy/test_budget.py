import asyncio

from potator.config import Config
from potator.proxy import budget
from potator.proxy.blocks import Block, build_blocks, score_blocks, select_top_blocks
from potator.proxy.budget import (
    MEMORY_HEADER,
    assemble_messages,
    build_context,
    build_search_query,
    fit_blocks_to_budget,
    fits_budget,
    pick_recent_turns,
)
from potator.proxy.retrieval import RetrievalError
from potator.proxy.store import Conversation, StoredPiece, Turn


def count(text: str) -> int:
    """Fake token counter: 1 token per character / 10 (deterministic)."""
    return len(text) // 10


def mk_turns(n: int, size: int = 100) -> list[Turn]:
    return [
        Turn(idx=i, role="user" if i % 2 == 0 else "assistant", content=f"{i:03d}" + "x" * (size - 3)) for i in range(n)
    ]


def mk_config(**overrides) -> Config:
    base = dict(
        host="127.0.0.1",
        port=0,
        model_url="http://m",
        embeddings_url="http://e",
        reranker_url="http://r",
        reranker_batch_tokens=2048,
        reranker_enabled=True,
        reranker_manage=True,
        reranker_idle_seconds=120,
        reranker_binary="llama-server",
        reranker_model_path="m.gguf",
        reranker_ctx_size=4096,
        reranker_n_gpu_layers=99,
        reranker_device="",
        reranker_startup_timeout_s=1.0,
        reranker_log_path="/tmp/unused-reranker.log",
        total_window=400,
        output_reserve=0,
        block_tokens=50,
        n_blocks=2,
        recent_policy="turn_by_turn",
        prune_at=0.0,
        prune_keep=0.5,
        search_query="last_message",
        search_method="embeddings",
        memory_position="before_recent",
        pieces_char_threshold=1600,
        store_directory="/tmp/unused",
        logs_path="/tmp/unused.jsonl",
    )
    base.update(overrides)
    return Config(**base)


# ---------- fits_budget ----------


def test_fits_budget_counts_system_and_turns():
    turns = mk_turns(3)  # 10 tokens each
    assert fits_budget("s" * 100, turns, count, 40)  # 10 + 30
    assert not fits_budget("s" * 100, turns, count, 39)


# ---------- pick_recent_turns ----------


def test_pick_recent_fills_from_the_end_in_chronological_order():
    turns = mk_turns(6)  # 10 tokens each
    recent, older = pick_recent_turns(turns, count, 25)
    assert [t.idx for t in recent] == [4, 5]
    assert [t.idx for t in older] == [0, 1, 2, 3]


def test_pick_recent_zero_budget_returns_everything_as_older():
    turns = mk_turns(3)
    recent, older = pick_recent_turns(turns, count, 0)
    assert recent == [] and older == turns


def test_pick_recent_always_keeps_at_least_the_last_turn_even_if_oversized():
    turns = mk_turns(3, size=500)  # 50 tokens each
    recent, older = pick_recent_turns(turns, count, 10)
    assert [t.idx for t in recent] == [2]


# ---------- blocks ----------


def test_build_blocks_cuts_at_turn_boundaries():
    turns = mk_turns(7)  # 10 tokens each, block limit 25 -> 2 turns per block
    blocks = build_blocks(turns, count, 25)
    assert [(b.start_turn, b.end_turn) for b in blocks] == [(0, 1), (2, 3), (4, 5), (6, 6)]
    assert all(len(b.turns) == b.end_turn - b.start_turn + 1 for b in blocks)


def test_oversized_turn_becomes_its_own_block():
    turns = [Turn(0, "user", "a" * 100), Turn(1, "user", "b" * 1000), Turn(2, "user", "c" * 100)]
    blocks = build_blocks(turns, count, 30)
    assert [(b.start_turn, b.end_turn) for b in blocks] == [(0, 0), (1, 1), (2, 2)]


def test_default_headers_are_the_measured_ones():
    # the wording of the published measurements (results/README.md): changing it breaks their reproduction
    assert budget.MEMORY_HEADERS["conversation"] == "[Retrieved memory]" == MEMORY_HEADER
    assert (
        Block(2, 3, [Turn(2, "user", "hi"), Turn(3, "assistant", "yo")]).render()
        == "[turns 2-3]\nuser: hi\nassistant: yo"
    )
    assert Block(5, 5, [Turn(5, "assistant", "x")]).render() == "[turn 5]\nassistant: x"
    msgs = assemble_messages("SYS", "MEM", [], Turn(9, "user", "LAST"), "right_before_last_message")
    assert msgs[-1]["content"] == "[Retrieved memory]\n\nMEM\n\n[Current message]\nLAST"


def test_story_style_marks_the_memory_as_the_past():
    msgs = assemble_messages("SYS", "MEM", [], Turn(9, "user", "LAST"), "before_recent", "story")
    assert msgs[0]["content"].startswith("SYS\n\n[Retrieved memory: earlier events of this story, already played.")


def test_block_header_and_render():
    b = Block(2, 4, [Turn(2, "user", "hi"), Turn(3, "assistant", "yo"), Turn(4, "user", "ok")])
    assert b.render().startswith("[turns 2-3]")  # the trailing user turn is dropped
    assert b.render("story").startswith("[Earlier in the story, turns 2-3]")
    assert Block(5, 5, [Turn(5, "assistant", "x")]).render() == "[turn 5]\nassistant: x"


def test_block_render_never_ends_on_a_player_turn_without_its_reply():
    b = Block(2, 4, [Turn(2, "user", "hi"), Turn(3, "assistant", "yo"), Turn(4, "user", "ok")])
    assert b.render() == "[turns 2-3]\nuser: hi\nassistant: yo"
    b = Block(2, 5, [Turn(2, "assistant", "a"), Turn(3, "user", "b"), Turn(4, "user", "c"), Turn(5, "user", "d")])
    assert b.render() == "[turn 2]\nassistant: a"
    assert Block(6, 7, [Turn(6, "user", "x"), Turn(7, "user", "y")]).render() == ""


def test_fit_blocks_skips_blocks_that_render_empty_and_counts_the_trimmed_text():
    only_player = Block(0, 0, [Turn(0, "user", "x" * 50)])
    ends_on_player = Block(1, 3, [Turn(1, "user", "a"), Turn(2, "assistant", "b"), Turn(3, "user", "y" * 500)])
    chosen = fit_blocks_to_budget([only_player, ends_on_player], count, 40)
    assert chosen == [ends_on_player]  # the 500 trailing characters are not in the rendered block


def test_score_and_select_top_blocks_sorted_chronologically():
    blocks = build_blocks(mk_turns(8), count, 25)  # 4 blocks of 2 turns
    score_blocks(blocks, {0: 0.1, 3: 0.9, 4: 0.5, 7: 0.7})
    assert [b.score for b in blocks] == [0.1, 0.9, 0.5, 0.7]
    top = select_top_blocks(blocks, 2)
    assert [b.start_turn for b in top] == [2, 6]  # best two (0.9, 0.7), chronological


def test_best_block_wins_when_memory_is_tight(monkeypatch):
    turns = mk_turns(30)
    cfg = mk_config(total_window=200, block_tokens=30, n_blocks=2)

    async def embed(client, url, texts, headers=None, model=""):
        return [[1.0, 0.0] for _ in texts]

    async def rr(client, url, query, docs, batch_tokens=2048, headers=None, model=""):
        return [0.9 if "005" in d else 0.1 for d in docs]

    monkeypatch.setattr(budget, "get_embeddings", embed)
    monkeypatch.setattr(budget, "rerank", rr)
    res = run(build_context(conv_with(turns), "SYS", turns, cfg, count, None))
    assert (
        max(res.retrieved_blocks, key=lambda b: b.score).start_turn
        <= 5
        <= max(res.retrieved_blocks, key=lambda b: b.score).end_turn
    )


def test_fit_blocks_skips_non_fitting_but_keeps_trying_smaller():
    big = Block(0, 0, [Turn(0, "assistant", "a" * 500)])
    small = Block(5, 5, [Turn(5, "assistant", "b" * 50)])
    chosen = fit_blocks_to_budget([big, small], count, 20)
    assert chosen == [small]


# ---------- search query ----------


def test_build_search_query_modes():
    last, prev = Turn(5, "user", "Q"), Turn(4, "assistant", "A")
    assert build_search_query(last, prev, "last_message") == "Q"
    assert build_search_query(last, prev, "last_exchange") == "A\nQ"
    assert build_search_query(last, None, "last_exchange") == "Q"


# ---------- assemble_messages ----------


def test_assemble_memory_before_recent_goes_inside_the_single_system_message():
    recent = [Turn(3, "user", "r1"), Turn(4, "assistant", "r2")]
    msgs = assemble_messages("SYS", "MEM", recent, Turn(5, "user", "LAST"), "before_recent")
    assert [m["role"] for m in msgs] == ["system", "user", "assistant", "user"]
    assert msgs[0]["content"] == f"SYS\n\n{MEMORY_HEADER}\n\nMEM"
    assert msgs[0]["content"].startswith("SYS")  # original system prompt intact as prefix
    assert [m["content"] for m in msgs[1:]] == ["r1", "r2", "LAST"]


def test_assemble_memory_right_before_last_message_prefixes_last_content():
    recent = [Turn(3, "user", "r1"), Turn(4, "assistant", "r2")]
    msgs = assemble_messages("SYS", "MEM", recent, Turn(5, "user", "LAST"), "right_before_last_message")
    assert [m["role"] for m in msgs] == ["system", "user", "assistant", "user"]
    assert msgs[0]["content"] == "SYS"
    assert [m["content"] for m in msgs[1:3]] == ["r1", "r2"]
    assert msgs[-1]["content"] == f"{MEMORY_HEADER}\n\nMEM\n\n[Current message]\nLAST"


def test_assemble_never_emits_a_non_leading_system_message():
    for pos in ("before_recent", "right_before_last_message"):
        msgs = assemble_messages("SYS", "MEM", [Turn(1, "user", "a")], Turn(2, "user", "b"), pos)
        assert all(m["role"] != "system" for m in msgs[1:])
    msgs = assemble_messages("", "MEM", [], Turn(0, "user", "b"), "before_recent")
    assert msgs[0] == {"role": "system", "content": f"{MEMORY_HEADER}\n\nMEM"}


def test_assemble_without_memory_or_system():
    msgs = assemble_messages("", "", [], Turn(0, "user", "LAST"), "before_recent")
    assert msgs == [{"role": "user", "content": "LAST"}]


# ---------- build_context ----------


def run(coro):
    return asyncio.run(coro)


def conv_with(turns: list[Turn]) -> Conversation:
    pieces = [
        StoredPiece(piece_id=f"t{t.idx}", turn_idx=t.idx, part_idx=None, text=t.content, embedding=[1.0, 0.0])
        for t in turns
    ]
    return Conversation(conversation_id="c", turns=turns, pieces=pieces, indexed_up_to=len(turns))


def test_passthrough_when_everything_fits():
    turns = mk_turns(10)  # 100 tokens
    res = run(build_context(conv_with(turns), "SYS", turns, mk_config(total_window=1000), count, None))
    assert res.passthrough and res.timings["assembly_s"] >= 0
    assert res.messages == [{"role": "system", "content": "SYS"}] + [
        {"role": t.role, "content": t.content} for t in turns
    ]
    assert res.retrieved_blocks == []


def test_over_budget_assembles_system_memory_recent_last(monkeypatch):
    turns = mk_turns(30)  # 300 tokens, window 200
    cfg = mk_config(total_window=200, block_tokens=30, n_blocks=2)

    async def fake_embed(client, url, texts, headers=None, model=""):
        return [[1.0, 0.0] for _ in texts]

    async def fake_rerank(client, url, query, docs, batch_tokens=2048, headers=None, model=""):
        return [0.9 if "005" in d else 0.1 for d in docs]

    monkeypatch.setattr(budget, "get_embeddings", fake_embed)
    monkeypatch.setattr(budget, "rerank", fake_rerank)

    res = run(build_context(conv_with(turns), "SYS", turns, cfg, count, None))
    assert not res.passthrough
    assert res.fallback_reason is None
    # system intact first, last message last, verbatim
    assert res.messages[0]["role"] == "system" and res.messages[0]["content"].startswith("SYS")
    assert res.messages[-1]["content"] == turns[-1].content
    assert res.timings["assembly_s"] >= res.timings["rerank_s"] + res.timings["embeddings_s"]
    # the block containing turn 5 was retrieved
    assert any(b.start_turn <= 5 <= b.end_turn for b in res.retrieved_blocks)
    # recent turns are not also retrieved as memory
    assert all(b.end_turn < res.recent_range[0] for b in res.retrieved_blocks)
    # total fits the budget
    assert sum(count(m["content"]) for m in res.messages) <= cfg.prompt_budget
    # memory lives inside the single system message, after the original prompt
    assert res.messages[0]["content"].startswith(f"SYS\n\n{MEMORY_HEADER}")
    assert all(m["role"] != "system" for m in res.messages[1:])


def test_memory_in_the_prompt_is_marked_as_past_and_no_block_ends_on_a_player_line(monkeypatch):
    turns = mk_turns(30)  # even idx = user, odd = assistant; 3-turn blocks, so several end on a user turn
    cfg = mk_config(total_window=200, block_tokens=30, n_blocks=3)

    async def fake_embed(client, url, texts, headers=None, model=""):
        return [[1.0, 0.0] for _ in texts]

    async def fake_rerank(client, url, query, docs, batch_tokens=2048, headers=None, model=""):
        return [0.5 for _ in docs]

    monkeypatch.setattr(budget, "get_embeddings", fake_embed)
    monkeypatch.setattr(budget, "rerank", fake_rerank)
    res = run(build_context(conv_with(turns), "SYS", turns, cfg, count, None))
    assert res.retrieved_blocks
    memory = res.messages[0]["content"].split(MEMORY_HEADER + "\n\n", 1)[1]
    for block_text in memory.split("\n\n"):
        lines = [line for line in block_text.split("\n") if line.startswith(("user:", "assistant:"))]
        assert block_text.startswith("[turn")
        assert lines and lines[-1].startswith("assistant:")


def test_retrieval_failure_falls_back_to_truncation(monkeypatch):
    turns = mk_turns(30)
    cfg = mk_config(total_window=200, block_tokens=30, n_blocks=2)

    async def failing_embed(client, url, texts, headers=None, model=""):
        raise RetrievalError("embeddings down")

    monkeypatch.setattr(budget, "get_embeddings", failing_embed)

    res = run(build_context(conv_with(turns), "SYS", turns, cfg, count, None))
    assert not res.passthrough
    assert "embeddings down" in res.fallback_reason
    assert res.retrieved_blocks == []
    assert not any(MEMORY_HEADER in m["content"] for m in res.messages)
    assert res.messages[0]["content"] == "SYS"
    # truncation uses the whole remaining budget for recent turns and stays in budget
    assert sum(count(m["content"]) for m in res.messages) <= cfg.prompt_budget
    assert res.messages[-1]["content"] == turns[-1].content
    assert res.recent_range[1] == turns[-2].idx


def test_rerank_failure_also_falls_back(monkeypatch):
    turns = mk_turns(30)
    cfg = mk_config(total_window=200, block_tokens=30, n_blocks=2)

    async def ok_embed(client, url, texts, headers=None, model=""):
        return [[1.0, 0.0] for _ in texts]

    async def failing_rerank(client, url, query, docs, batch_tokens=2048, headers=None, model=""):
        raise RetrievalError("reranker down")

    monkeypatch.setattr(budget, "get_embeddings", ok_embed)
    monkeypatch.setattr(budget, "rerank", failing_rerank)

    res = run(build_context(conv_with(turns), "SYS", turns, cfg, count, None))
    assert res.fallback_reason == "reranker down"
    assert res.retrieved_blocks == []


def test_config_properties():
    cfg = mk_config(total_window=32000, output_reserve=3000, block_tokens=2500, n_blocks=5)
    assert cfg.prompt_budget == 29000
    assert cfg.max_memory_budget == 13750  # 5 blocks of 2750 (2500 + 10% for headers/roles)
