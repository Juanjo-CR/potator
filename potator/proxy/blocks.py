"""Consecutive turns grouped into blocks of ~block_tokens, cut at turn boundaries and scored by their best piece."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .store import Turn

BLOCK_HEADERS = {"conversation": "[{span}]", "story": "[Earlier in the story, {span}]"}


@dataclass
class Block:
    start_turn: int
    end_turn: int  # inclusive
    turns: list[Turn]
    score: float = 0.0

    def render(self, style: str = "conversation") -> str:
        """The block as memory text under a header that marks it as the past; "" if nothing is left.

        Trailing user turns are dropped: a dangling user line right before the current message gets answered instead
        of it."""
        turns = list(self.turns)
        while turns and (turns[0].role == "tool" or turns[-1].role == "user" or _calls(turns[-1])):
            # a tool result whose call is in the previous block, or a call whose result is in the next, would be a
            # half-pair in the text of the memory
            turns.pop(0) if turns[0].role == "tool" else turns.pop()
        if not turns:
            return ""
        names = {c.get("id"): (c.get("function") or {}).get("name") for t in turns for c in _calls(t)}
        body = "\n".join(_line(t, names) for t in turns)
        span = f"turn {turns[0].idx}" if len(turns) == 1 else f"turns {turns[0].idx}-{turns[-1].idx}"
        return BLOCK_HEADERS[style].format(span=span) + "\n" + body


def _calls(turn: Turn) -> list[dict]:
    return (turn.extra or {}).get("tool_calls") or []


def _line(turn: Turn, names: dict) -> str:
    """One turn as text. The tool calls of an assistant turn and the name of a tool result are written out."""
    if turn.role == "tool":
        name = (turn.extra or {}).get("name") or names.get((turn.extra or {}).get("tool_call_id"))
        return f"tool{f' ({name})' if name else ''}: {turn.content}"
    calls = " ".join(
        f"[calls tool {(c.get('function') or {}).get('name')}({(c.get('function') or {}).get('arguments')})]"
        for c in _calls(turn)
    )
    return f"{turn.role}: {' '.join(x for x in (turn.content, calls) if x)}"


def build_blocks(turns: list[Turn], token_counter: Callable[[str], int], block_tokens: int) -> list[Block]:
    """`turns` chronological and without the verbatim recent window (a block never overlaps it)."""
    blocks: list[Block] = []
    current: list[Turn] = []
    current_tokens = 0
    for t in turns:
        t_tokens = token_counter(t.size_text())
        if current and current_tokens + t_tokens > block_tokens:
            blocks.append(Block(start_turn=current[0].idx, end_turn=current[-1].idx, turns=list(current)))
            current = []
            current_tokens = 0
        current.append(t)
        current_tokens += t_tokens
    if current:
        blocks.append(Block(start_turn=current[0].idx, end_turn=current[-1].idx, turns=list(current)))
    return blocks


def score_blocks(blocks: list[Block], piece_scores: dict[int, float]) -> None:
    """Sets each block's score to the best score of its turns (`piece_scores`: turn index -> best piece score)."""
    for b in blocks:
        b.score = max((piece_scores.get(t.idx, 0.0) for t in b.turns), default=0.0)


def select_top_blocks(blocks: list[Block], n_blocks: int) -> list[Block]:
    """Top N by score, re-sorted chronologically for presentation."""
    top = sorted(blocks, key=lambda b: -b.score)[:n_blocks]
    return sorted(top, key=lambda b: b.start_turn)
