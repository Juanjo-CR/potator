"""The original text of every turn (never a summary) and its pieces and embeddings, one JSON file per conversation.

The chat completions API has no conversation id (every request carries the whole history), so a conversation is
identified by a hash of what does not change as it grows: the system prompt's first line and the first user message."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class Turn:
    idx: int
    role: str
    content: str
    # Every other field of the client's message, kept as it came and sent on as it came: an assistant's
    # `tool_calls`, a tool message's `tool_call_id` / `name`. None when the message has only role and content.
    extra: dict | None = None

    def message(self) -> dict:
        """The turn as the chat message the client sent."""
        return {"role": self.role, "content": self.content, **(self.extra or {})}

    def size_text(self) -> str:
        """What the turn costs in the prompt: its content plus the JSON of its tool calls."""
        calls = (self.extra or {}).get("tool_calls")
        return self.content + (json.dumps(calls, ensure_ascii=False) if calls else "")


def message_extra(message: dict) -> dict | None:
    extra = {k: v for k, v in message.items() if k not in ("role", "content")}
    return extra or None


@dataclass
class StoredPiece:
    piece_id: str
    turn_idx: int
    part_idx: int | None
    text: str
    embedding: list[float]


@dataclass
class Conversation:
    conversation_id: str
    turns: list[Turn] = field(default_factory=list)
    pieces: list[StoredPiece] = field(default_factory=list)
    # separate from len(turns): turns whose embedding failed stay un-indexed and are retried on the next request
    indexed_up_to: int = 0
    # first turn of the verbatim window; the "batch" recent_policy needs it between requests
    recent_start: int = 0


def _truncate(conversation: Conversation, n: int) -> None:
    """Drops every turn from index n on, with its pieces."""
    del conversation.turns[n:]
    conversation.pieces = [p for p in conversation.pieces if p.turn_idx < n]
    conversation.indexed_up_to = min(conversation.indexed_up_to, n)
    conversation.recent_start = min(conversation.recent_start, n)


ID_SYSTEM_CHARS = 200


def _as_text(content) -> str:
    return content if isinstance(content, str) else json.dumps(content, ensure_ascii=False) if content else ""


def compute_conversation_id(messages: list[dict]) -> str:
    """Hash of the system prompt's first line and the first user message.

    Only the first line: role-play clients put the main prompt there and append lorebook entries that change from turn
    to turn. The first *user* message: an assistant greeting is often shared by every chat of a character card."""
    system = _as_text(next((m.get("content") for m in messages if m["role"] == "system"), ""))
    head = next((line.strip() for line in system.splitlines() if line.strip()), "")[:ID_SYSTEM_CHARS]
    first = _as_text(next((m.get("content") for m in messages if m["role"] == "user"), ""))
    return hashlib.sha256(f"{head}\x00{first}".encode()).hexdigest()[:24]


class Store:
    def __init__(self, directory: str):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    def _path(self, conversation_id: str) -> Path:
        return self.directory / f"{conversation_id}.json"

    def load(self, conversation_id: str) -> Conversation | None:
        path = self._path(conversation_id)
        if not path.exists():
            return None
        d = json.loads(path.read_text(encoding="utf-8"))
        return Conversation(
            conversation_id=d["conversation_id"],
            turns=[Turn(**t) for t in d["turns"]],
            pieces=[StoredPiece(**p) for p in d["pieces"]],
            indexed_up_to=d.get("indexed_up_to", 0),
            recent_start=d.get("recent_start", 0),
        )

    def save(self, conversation: Conversation) -> None:
        path = self._path(conversation.conversation_id)
        tmp = path.with_suffix(".tmp")
        d = dict(
            conversation_id=conversation.conversation_id,
            turns=[asdict(t) for t in conversation.turns],
            pieces=[asdict(p) for p in conversation.pieces],
            indexed_up_to=conversation.indexed_up_to,
            recent_start=conversation.recent_start,
        )
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)

    def reconcile(self, conversation: Conversation, messages: list[dict]) -> tuple[list[Turn], bool]:
        """(new turns to append, whether stored turns were discarded).

        The shared prefix is kept; from the first difference on (a regenerated or edited message) stored turns are
        discarded and re-indexed."""
        non_system = [m for m in messages if m["role"] != "system"]
        common = 0
        for stored, m in zip(conversation.turns, non_system, strict=False):
            if (
                stored.role != m["role"]
                or stored.content != (m.get("content") or "")
                or stored.extra != message_extra(m)
            ):
                break
            common += 1
        truncated = common < len(conversation.turns)
        if truncated:
            _truncate(conversation, common)
        new = non_system[common:]
        # an assistant message that only calls tools has a null content: stored as ""
        return [
            Turn(idx=common + i, role=m["role"], content=m.get("content") or "", extra=message_extra(m))
            for i, m in enumerate(new)
        ], truncated
