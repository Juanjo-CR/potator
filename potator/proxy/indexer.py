"""Incremental indexing. The raw text is always saved; if embedding fails, `indexed_up_to` stays put and the same turns
are retried on the next request."""

from __future__ import annotations

import logging

import httpx

from .pieces import piece_id, pieces_of_turn
from .retrieval import RetrievalError, get_embeddings
from .store import Conversation, Store, StoredPiece, Turn

logger = logging.getLogger("potator")


async def index_new_turns(
    store: Store,
    conversation: Conversation,
    new_turns: list[Turn],
    embeddings_url: str,
    char_threshold: int,
    client: httpx.AsyncClient,
    headers: dict | None = None,
    model: str = "",
) -> None:
    conversation.turns.extend(new_turns)
    store.save(conversation)

    to_index = [t for t in conversation.turns if t.idx >= conversation.indexed_up_to]
    if not to_index:
        return

    pieces = [p for t in to_index for p in pieces_of_turn(t.idx, t.content, char_threshold)]
    if not pieces:
        conversation.indexed_up_to = len(conversation.turns)
        store.save(conversation)
        return

    try:
        # embeddings_url "" = embeddings off: pieces are stored without vectors, for BM25
        embeddings = (
            await get_embeddings(client, embeddings_url, [p.text for p in pieces], headers, model)
            if embeddings_url
            else [[] for _ in pieces]
        )
    except RetrievalError as e:
        logger.warning(
            "indexing failed for conversation %s, will retry next request: %s", conversation.conversation_id, e
        )
        return

    for p, emb in zip(pieces, embeddings, strict=False):
        conversation.pieces.append(
            StoredPiece(
                piece_id=piece_id(p),
                turn_idx=p.turn_idx,
                part_idx=p.part_idx,
                text=p.text,
                embedding=emb,
            )
        )
    conversation.indexed_up_to = len(conversation.turns)
    store.save(conversation)
