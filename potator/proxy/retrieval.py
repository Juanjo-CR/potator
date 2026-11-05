"""Embeddings and reranker clients. Any failure becomes RetrievalError: budget.py then falls back to plain truncation
for that request, so a broken embeddings or reranker server never breaks the chat."""

from __future__ import annotations

import math

import httpx


class RetrievalError(Exception):
    pass


EMBEDDING_CHUNK = 32


async def get_embeddings(
    client: httpx.AsyncClient, url: str, texts: list[str], headers: dict | None = None, model: str = ""
) -> list[list[float]]:
    """Sent in chunks of EMBEDDING_CHUNK: indexing a 120k-token history in one call took ~51 s against a 60 s limit."""
    if not texts:
        return []
    out: list[list[float]] = []
    try:
        for i in range(0, len(texts), EMBEDDING_CHUNK):
            chunk = texts[i : i + EMBEDDING_CHUNK]
            body = {
                "input": chunk,
                **({"model": model} if model else {}),
            }  # llama.cpp ignores "model"; OpenAI-style APIs require it
            r = await client.post(url, json=body, headers=headers, timeout=60.0)
            r.raise_for_status()
            d = r.json()
            out.extend(d["data"][j]["embedding"] for j in range(len(chunk)))
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as e:
        raise RetrievalError(f"embeddings: {e}") from e
    return out


def cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


async def rerank(
    client: httpx.AsyncClient,
    url: str,
    query: str,
    documents: list[str],
    batch_tokens: int = 2048,
    headers: dict | None = None,
    model: str = "",
) -> list[float]:
    """Scores of one batch of documents, in their order; the caller sizes the batch to the server's batch size."""
    if not documents:
        return []
    try:
        body = {"query": query, "documents": documents, **({"model": model} if model else {})}
        r = await client.post(url, json=body, headers=headers, timeout=60.0)
        r.raise_for_status()
        d = r.json()
        results = sorted(d["results"], key=lambda x: x["index"])
        return [x["relevance_score"] for x in results]
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as e:
        raise RetrievalError(f"reranker: {e}") from e
