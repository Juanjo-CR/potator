from potator.proxy.store import Conversation, Store, StoredPiece, Turn


def msgs(*pairs, system="SYS"):
    out = [{"role": "system", "content": system}] if system else []
    return out + [{"role": r, "content": c} for r, c in pairs]


def stored(n, indexed=None):
    turns = [Turn(i, "user" if i % 2 == 0 else "assistant", f"t{i}") for i in range(n)]
    pieces = [StoredPiece(f"t{i}", i, None, f"t{i}", [1.0]) for i in range(n)]
    return Conversation(
        "c", turns=turns, pieces=pieces, indexed_up_to=n if indexed is None else indexed, recent_start=n - 1
    )


def history(n):
    return [("user" if i % 2 == 0 else "assistant", f"t{i}") for i in range(n)]


def test_append_only_history_yields_only_the_new_turns(tmp_path):
    conv = stored(4)
    new, truncated = Store(str(tmp_path)).reconcile(conv, msgs(*history(6)))
    assert [(t.idx, t.content) for t in new] == [(4, "t4"), (5, "t5")] and not truncated
    assert len(conv.turns) == 4 and len(conv.pieces) == 4  # untouched until indexing


def test_identical_resend_changes_nothing(tmp_path):
    conv = stored(4)
    new, truncated = Store(str(tmp_path)).reconcile(conv, msgs(*history(4)))
    assert new == [] and not truncated and len(conv.turns) == 4


def test_same_base_with_a_different_last_message_replaces_it(tmp_path):
    conv = stored(5)  # ... t3, t4(question 1)
    incoming = msgs(*history(4), ("user", "question 2"))
    new, truncated = Store(str(tmp_path)).reconcile(conv, incoming)
    assert truncated
    assert [(t.idx, t.content) for t in new] == [(4, "question 2")]
    assert [t.idx for t in conv.turns] == [0, 1, 2, 3]
    assert [p.turn_idx for p in conv.pieces] == [0, 1, 2, 3]  # question 1's embedding dropped
    assert conv.indexed_up_to == 4 and conv.recent_start == 4


def test_edit_in_the_middle_discards_everything_after_it(tmp_path):
    conv = stored(6)
    hist = history(6)
    hist[2] = ("user", "edited")
    new, truncated = Store(str(tmp_path)).reconcile(conv, msgs(*hist))
    assert truncated and [t.idx for t in new] == [2, 3, 4, 5]
    assert len(conv.turns) == 2 and conv.indexed_up_to == 2 and conv.recent_start == 2


def test_shorter_history_truncates_without_new_turns(tmp_path):
    conv = stored(6)
    new, truncated = Store(str(tmp_path)).reconcile(conv, msgs(*history(3)))
    assert new == [] and truncated and len(conv.turns) == 3 and len(conv.pieces) == 3


def test_unindexed_turns_keep_their_pending_state_after_truncation(tmp_path):
    conv = stored(6, indexed=3)  # turns 3..5 never got embedded
    Store(str(tmp_path)).reconcile(conv, msgs(*history(5)))
    assert conv.indexed_up_to == 3


def test_empty_store_returns_every_turn(tmp_path):
    conv = Conversation("c")
    new, truncated = Store(str(tmp_path)).reconcile(conv, msgs(*history(3)))
    assert [t.idx for t in new] == [0, 1, 2] and not truncated
