"""Reads llama.cpp's `timings` object out of a streamed SSE response without altering the stream."""

from __future__ import annotations

import codecs
import json

KEYS = ("prompt_n", "cache_n", "prompt_ms", "predicted_n", "predicted_ms")


def pick_timings(d: dict | None) -> dict | None:
    if not d:
        return None
    return {k: d[k] for k in KEYS if k in d}


class TimingsTap:
    def __init__(self) -> None:
        self.timings: dict | None = None
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self._carry = ""

    def feed(self, chunk: bytes) -> None:
        self._carry += self._decoder.decode(chunk)
        *lines, self._carry = self._carry.split("\n")
        for line in lines:
            if line.startswith("data: ") and '"timings"' in line:
                try:
                    found = pick_timings(json.loads(line[6:]).get("timings"))
                except (ValueError, AttributeError):
                    continue
                if found:
                    self.timings = found
