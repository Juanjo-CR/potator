"""Tool calls: the proxy sends tool_calls and tool messages on as they came, and never leaves a tool message
without the call that asked for it, neither when pruning the verbatim window nor in the retrieved memory."""

import asyncio
import json
import re

import pytest
from test_budget import count, mk_config

from potator.proxy import budget
from potator.proxy.blocks import Block
from potator.proxy.budget import MEMORY_HEADER, assemble_messages, build_context, keep_tool_pairs
from potator.proxy.store import Conversation, Store, StoredPiece, Turn, message_extra


def call(cid, name="get_weather", args='{"city": "Madrid"}'):
    return {"id": cid, "type": "function", "function": {"name": name, "arguments": args}}


def messages_with_tools(rounds: int, size: int = 100) -> list[dict]:
    """user question, assistant calls two tools, two tool results, assistant answer; `rounds` times."""
    out = []
    for r in range(rounds):
        out.append({"role": "user", "content": f"q{r:02d} " + "x" * size})
        out.append(
            {"role": "assistant", "content": None, "tool_calls": [call(f"a{r}"), call(f"b{r}", "get_time", "{}")]}
        )
        out.append(
            {"role": "tool", "tool_call_id": f"a{r}", "name": "get_weather", "content": f"sunny{r} " + "y" * size}
        )
        out.append({"role": "tool", "tool_call_id": f"b{r}", "name": "get_time", "content": f"noon{r}"})
        out.append({"role": "assistant", "content": f"answer{r} " + "z" * size})
    return out


def to_turns(messages: list[dict]) -> list[Turn]:
    return [Turn(i, m["role"], m.get("content") or "", message_extra(m)) for i, m in enumerate(messages)]


def conv_with(turns):
    pieces = [StoredPiece(f"t{t.idx}", t.idx, None, t.content or "-", [1.0, 0.0]) for t in turns]
    return Conversation("c", turns=turns, pieces=pieces, indexed_up_to=len(turns))


def run(coro):
    return asyncio.run(coro)


def assert_no_orphan_tool(messages: list[dict]) -> None:
    """Every tool message follows (in a run of tool messages) the assistant message whose tool_calls hold its id."""
    for i, m in enumerate(messages):
        if m["role"] != "tool":
            continue
        j = i
        while j > 0 and messages[j]["role"] == "tool":
            j -= 1
        head = messages[j]
        ids = {c["id"] for c in head.get("tool_calls") or []}
        assert head["role"] == "assistant" and m["tool_call_id"] in ids, f"orphan tool message at {i}: {m}"


# ---------- store: the message goes through whole ----------


def test_turn_keeps_every_field_and_a_null_content_becomes_empty(tmp_path):
    msgs = messages_with_tools(1)
    turns = Store(str(tmp_path)).reconcile(Conversation("c"), [{"role": "system", "content": "S"}] + msgs)[0]
    assert [t.message() for t in turns] == [dict(m, content=m["content"] or "") for m in msgs]
    assert turns[1].extra["tool_calls"][0]["id"] == "a0" and turns[2].extra["tool_call_id"] == "a0"
    store = Store(str(tmp_path))
    store.save(Conversation("c", turns=turns))
    assert [t.message() for t in store.load("c").turns] == [t.message() for t in turns]


def test_old_stores_without_extra_still_load(tmp_path):
    (tmp_path / "c.json").write_text(
        json.dumps(dict(conversation_id="c", turns=[dict(idx=0, role="user", content="hi")], pieces=[])),
        encoding="utf-8",
    )
    t = Store(str(tmp_path)).load("c").turns[0]
    assert t.extra is None and t.message() == {"role": "user", "content": "hi"}


def test_reconcile_notices_a_changed_tool_call(tmp_path):
    store = Store(str(tmp_path))
    msgs = messages_with_tools(2)
    conv = Conversation("c")
    conv.turns, _ = store.reconcile(conv, msgs)[0], None
    msgs2 = json.loads(json.dumps(msgs))
    msgs2[6]["tool_calls"][0]["function"]["arguments"] = '{"city": "Paris"}'
    new, truncated = store.reconcile(conv, msgs2)
    assert truncated and len(conv.turns) == 6 and len(new) == len(msgs2) - 6


def test_tool_calls_count_in_the_size_of_a_turn():
    t = Turn(0, "assistant", "", {"tool_calls": [call("a")]})
    assert count(t.size_text()) > count(t.content)


# ---------- the verbatim window ----------


def test_window_never_starts_on_a_tool_result():
    turns = to_turns(
        messages_with_tools(2)
    )  # 0 user,1 calls,2 tool,3 tool,4 answer,5 user,6 calls,7 tool,8 tool,9 answer
    last = Turn(10, "user", "next")
    recent, older = keep_tool_pairs(turns, turns[3:], last)  # a cut that landed between the results
    assert [t.idx for t in recent] == [4, 5, 6, 7, 8, 9] and [t.idx for t in older] == [0, 1, 2, 3]


def test_last_tool_message_keeps_the_whole_exchange_even_with_no_budget():
    turns = to_turns(messages_with_tools(2))[:8]  # ... 5 user, 6 calls, 7 tool(a1); the next message is tool(b1)
    last = Turn(8, "tool", "noon1", {"tool_call_id": "b1", "name": "get_time"})
    for recent_in in ([], turns[-1:]):
        recent, older = keep_tool_pairs(turns, recent_in, last)
        # from the player message that opened the exchange: a template needs a user query, not only the call
        assert [t.idx for t in recent] == [5, 6, 7] and recent[0].role == "user"


def test_a_multi_step_exchange_is_kept_from_its_user_message():
    msgs = [
        {"role": "user", "content": "q"},
        {"role": "assistant", "content": "a"},
        {"role": "user", "content": "roll twice"},
        {"role": "assistant", "content": None, "tool_calls": [call("x1")]},
        {"role": "tool", "tool_call_id": "x1", "content": "3"},
        {"role": "assistant", "content": None, "tool_calls": [call("x2")]},
    ]
    turns = to_turns(msgs)
    last = Turn(6, "tool", "5", {"tool_call_id": "x2"})
    recent, older = keep_tool_pairs(turns, [], last)
    assert [t.idx for t in recent] == [2, 3, 4, 5] and [t.idx for t in older] == [0, 1]


# ---------- the memory text ----------


def test_block_text_has_no_half_pair():
    turns = to_turns(messages_with_tools(2))
    text = Block(2, 6, turns[2:7]).render()  # 2 results, an answer, a question and a call: only the answer is whole
    assert text == Block(4, 4, turns[4:5]).render() and text.startswith("[turn 4]\nassistant: answer0")
    whole = Block(0, 4, turns[0:5]).render()
    assert '[calls tool get_weather({"city": "Madrid"})]' in whole and "tool (get_weather): sunny0" in whole
    assert "tool (get_time): noon0" in whole and whole.rstrip().splitlines()[-1].startswith("assistant: answer0")


def test_memory_goes_to_the_system_when_the_last_message_is_a_tool_result():
    last = Turn(5, "tool", "result", {"tool_call_id": "a", "name": "f"})
    prev = Turn(4, "assistant", "", {"tool_calls": [call("a", "f")]})
    msgs = assemble_messages("SYS", "MEM", [prev], last, "right_before_last_message")
    assert msgs[0]["content"] == f"SYS\n\n{MEMORY_HEADER}\n\nMEM"
    assert msgs[-1] == {"role": "tool", "content": "result", "tool_call_id": "a", "name": "f"}


# ---------- build_context: a long tool conversation that has to be pruned ----------


@pytest.mark.parametrize("policy", ["turn_by_turn", "batch"])
@pytest.mark.parametrize("last_is_tool", [False, True])
def test_pruned_tool_conversation_never_orphans_a_tool_message(monkeypatch, policy, last_is_tool):
    async def embed(client, url, texts, headers=None, model=""):
        return [[1.0, 0.0] for _ in texts]

    async def rerank(client, url, query, docs, batch_tokens=2048, headers=None, model=""):
        return [0.5 for _ in docs]

    monkeypatch.setattr(budget, "get_embeddings", embed)
    monkeypatch.setattr(budget, "rerank", rerank)
    msgs = messages_with_tools(8, size=200)  # 40 messages, ~75 fake tokens per round (the window is 400)
    if not last_is_tool:
        msgs.append({"role": "user", "content": "one more question " + "w" * 100})
    else:
        msgs = msgs[:-1]  # ends on the second tool result of round 7
    turns = to_turns(msgs)
    cfg = mk_config(
        total_window=400, block_tokens=60, n_blocks=2, recent_policy=policy, memory_position="right_before_last_message"
    )
    res = run(build_context(conv_with(turns), "SYS", turns, cfg, count, None))
    assert not res.passthrough and res.retrieved_blocks
    assert_no_orphan_tool(res.messages)
    # what was kept verbatim is exactly what the client sent
    by_tail = {json.dumps(t.message(), sort_keys=True) for t in turns}
    for m in res.messages[1:-1]:
        assert json.dumps(m, sort_keys=True) in by_tail
    last = res.messages[-1]
    if last_is_tool:
        assert last == turns[-1].message() and MEMORY_HEADER in res.messages[0]["content"]
        assert res.messages[-2]["role"] == "tool" or res.messages[-2].get("tool_calls")
        assert any(m["role"] == "user" for m in res.messages)  # a user query is always there
    else:
        assert last["content"].endswith(turns[-1].content)
    # the retrieved memory has no result without its call, in any block
    memory = res.messages[0]["content"] + "".join(
        m["content"] for m in res.messages[1:] if "[Retrieved memory]" in m["content"]
    )
    for block_text in re.split(r"^\[turns? ", memory, flags=re.M)[1:]:
        lines = [line for line in block_text.split("\n")[1:] if line.startswith(("user", "assistant", "tool"))]
        calls_seen = [i for i, line in enumerate(lines) if "[calls tool" in line]
        tools_seen = [i for i, line in enumerate(lines) if line.startswith("tool")]
        assert lines and not lines[0].startswith("tool")  # no result whose call is in another block
        assert not calls_seen or calls_seen[-1] < len(lines) - 1  # no call whose result is in another block
        assert all(any(c < t for c in calls_seen) for t in tools_seen)


def test_passthrough_sends_the_tool_messages_untouched():
    msgs = messages_with_tools(1)
    turns = to_turns(msgs)
    res = run(build_context(conv_with(turns), "SYS", turns, mk_config(total_window=100000), count, None))
    assert res.passthrough
    assert res.messages == [{"role": "system", "content": "SYS"}] + [dict(m, content=m["content"] or "") for m in msgs]
