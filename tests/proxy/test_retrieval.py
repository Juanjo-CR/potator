import asyncio
import json

import httpx
import pytest

from potator.proxy.retrieval import EMBEDDING_CHUNK, RetrievalError, get_embeddings


def run(coro):
    return asyncio.run(coro)


def test_embeddings_are_chunked_and_returned_in_order():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        texts = json.loads(request.content)["input"]
        seen.append(len(texts))
        return httpx.Response(200, json={"data": [{"index": i, "embedding": [float(t)]} for i, t in enumerate(texts)]})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await get_embeddings(c, "http://e/v1/embeddings", [str(i) for i in range(2 * EMBEDDING_CHUNK + 5)])

    out = run(go())
    assert seen == [EMBEDDING_CHUNK, EMBEDDING_CHUNK, 5]
    assert [v[0] for v in out] == list(range(2 * EMBEDDING_CHUNK + 5))


def test_failure_in_any_chunk_raises_retrieval_error():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return (
            httpx.Response(500)
            if calls["n"] == 2
            else httpx.Response(200, json={"data": [{"embedding": [0.0]}] * EMBEDDING_CHUNK})
        )

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            await get_embeddings(c, "http://e", ["x"] * (EMBEDDING_CHUNK + 1))

    with pytest.raises(RetrievalError, match="embeddings"):
        run(go())


def test_empty_input_makes_no_request():
    def handler(request):
        raise AssertionError("no request expected")

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await get_embeddings(c, "http://e", [])

    assert run(go()) == []
