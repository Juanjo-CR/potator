"""Splits a turn longer than a character threshold into paragraphs, then lines, then words."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Piece:
    turn_idx: int
    part_idx: int | None  # None if the turn wasn't split
    text: str  # without header: the header is added when the memory is rendered, not embedded


def split_into_paragraphs(text: str, char_limit: int) -> list[str]:
    if len(text) <= char_limit:
        return [text]
    parts = [p for p in text.split("\n\n") if p.strip()]
    if len(parts) <= 1:
        parts = [p for p in text.split("\n") if p.strip()]
    result: list[str] = []
    for p in parts:
        if len(p) <= char_limit:
            result.append(p)
            continue
        words = p.split(" ")
        current = ""
        for w in words:
            if len(current) + len(w) + 1 > char_limit and current:
                result.append(current)
                current = w
            else:
                current = f"{current} {w}".strip()
        if current:
            result.append(current)
    return result if result else [text]


def pieces_of_turn(turn_idx: int, content: str, char_limit: int) -> list[Piece]:
    if not content.strip():
        return []
    chunks = split_into_paragraphs(content, char_limit)
    if len(chunks) == 1:
        return [Piece(turn_idx=turn_idx, part_idx=None, text=chunks[0])]
    return [Piece(turn_idx=turn_idx, part_idx=i, text=t) for i, t in enumerate(chunks)]


def piece_id(piece: Piece) -> str:
    if piece.part_idx is None:
        return f"t{piece.turn_idx}"
    return f"t{piece.turn_idx}.{piece.part_idx}"
