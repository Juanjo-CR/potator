"""One JSON line per request: tokens, retrieved blocks and timings; optionally the full outgoing messages."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from .budget import AssemblyResult

logger = logging.getLogger("potator")


class RequestLogger:
    def __init__(
        self,
        path: str,
        recent_policy: str = "turn_by_turn",
        context_limit: int | None = None,
        search_method: str = "embeddings",
        prompts_path: str = "",
    ):
        self.recent_policy = recent_policy
        self.search_method = search_method
        self.context_limit = context_limit
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.prompts_path = Path(prompts_path) if prompts_path else None
        if self.prompts_path:
            self.prompts_path.parent.mkdir(parents=True, exist_ok=True)

    def log_prompt(self, conversation_id: str, messages: list[dict]) -> None:
        """Appends the outgoing messages when `logs.prompts_path` is set, before the upstream call."""
        if self.prompts_path is None:
            return
        entry = dict(ts=time.time(), conversation_id=conversation_id, messages=messages)
        with open(self.prompts_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def log(
        self,
        conversation_id: str,
        prompt_tokens: int,
        assembly: AssemblyResult,
        indexing_s: float,
        generation_s: float,
        upstream_timings: dict | None = None,
    ) -> None:
        entry = dict(
            ts=time.time(),
            conversation_id=conversation_id,
            passthrough=assembly.passthrough,
            prompt_tokens=prompt_tokens,
            retrieved_blocks=[
                {"start": b.start_turn, "end": b.end_turn, "score": b.score} for b in assembly.retrieved_blocks
            ],
            recent_range=assembly.recent_range,
            fallback_reason=assembly.fallback_reason,
            reranker_state=assembly.reranker_state,
            search_method=self.search_method,
            recent_policy=self.recent_policy,
            recent_trimmed=assembly.recent_trimmed,
            pruned_range=assembly.pruned_range,
            recent_start=assembly.recent_start,
            context_limit=self.context_limit,
            warning=assembly.warning,
            # llama.cpp: prompt_n = tokens reprocessed this request, cache_n = tokens reused from its prompt cache
            upstream_timings=upstream_timings,
            timings=dict(
                indexing_s=round(indexing_s, 3),
                preprocess_s=round(assembly.timings.get("preprocess_s", 0.0), 3),
                assembly_s=round(assembly.timings.get("assembly_s", 0.0), 3),
                embeddings_s=round(assembly.timings.get("embeddings_s", 0.0), 3),
                rerank_s=round(assembly.timings.get("rerank_s", 0.0), 3),
                reranker_load_s=round(assembly.timings.get("reranker_load_s", 0.0), 3),
                generation_s=round(generation_s, 3),
            ),
        )
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        logger.info(
            "request conv=%s passthrough=%s prompt_tokens=%d reprocessed=%s blocks=%d reranker=%s gen=%.1fs",
            conversation_id,
            assembly.passthrough,
            prompt_tokens,
            (upstream_timings or {}).get("prompt_n", "?"),
            len(assembly.retrieved_blocks),
            assembly.reranker_state,
            generation_s,
        )
