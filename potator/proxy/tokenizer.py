"""Token counting for the budget: exact through llama.cpp's POST /tokenize, else an estimate.

The estimate is 4.5 characters per token (a chosen value, not measured) raised by `token_margin` (30 % by default): an
over-estimate wastes a little context, an under-estimate overshoots the window. It ignores message-format overhead.

mode "llamacpp": always ask the server (estimate on a failed call); "estimate": never ask;
"auto": ask, and switch to the estimate for good if the server answers 4xx (no such endpoint)."""

from __future__ import annotations

import logging
import math

import httpx

logger = logging.getLogger("potator")

FALLBACK_CHARS_PER_TOKEN = 4.5
DEFAULT_MARGIN = 0.30


class Tokenizer:
    def __init__(
        self,
        model_url: str,
        client: httpx.Client | None = None,
        model: str | None = None,
        mode: str = "llamacpp",
        headers: dict | None = None,
        margin: float = DEFAULT_MARGIN,
    ):
        self.model_url = model_url.rstrip("/")  # the server root: /tokenize lives here, not under /v1
        self.model = model  # the llama.cpp router requires the model name in the body
        self.mode = mode
        self.margin = margin  # estimates only, never an exact /tokenize count
        self.headers = headers or {}
        self._client = client or httpx.Client(timeout=30.0)
        self._cache: dict[str, int] = {}

    def _payload(self, text: str) -> dict:
        return {"content": text} if self.model is None else {"model": self.model, "content": text}

    def _estimate(self, text: str) -> int:
        return max(1, math.ceil(len(text) / FALLBACK_CHARS_PER_TOKEN * (1 + self.margin)))

    def _failed(self, e: Exception) -> None:
        if self.mode == "auto" and isinstance(e, httpx.HTTPStatusError) and 400 <= e.response.status_code < 500:
            self.mode = "estimate"
            logger.warning(
                "this server has no /tokenize endpoint (HTTP %s): estimating tokens (~%s characters each) from now on",
                e.response.status_code,
                FALLBACK_CHARS_PER_TOKEN,
            )
        else:
            logger.warning("tokenize failed (%s), falling back to character approximation", e)

    def count(self, text: str) -> int:
        if not text:
            return 0
        if self.mode == "estimate":
            return self._estimate(text)
        cached = self._cache.get(text)
        if cached is not None:
            return cached
        try:
            r = self._client.post(f"{self.model_url}/tokenize", json=self._payload(text), headers=self.headers)
            r.raise_for_status()
            n = len(r.json()["tokens"])
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            self._failed(e)
            return self._estimate(text)
        self._cache[text] = n
        return n

    async def count_async(self, text: str, client: httpx.AsyncClient) -> int:
        if not text:
            return 0
        if self.mode == "estimate":
            return self._estimate(text)
        try:
            r = await client.post(f"{self.model_url}/tokenize", json=self._payload(text), headers=self.headers)
            r.raise_for_status()
            return len(r.json()["tokens"])
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            self._failed(e)
            return self._estimate(text)
