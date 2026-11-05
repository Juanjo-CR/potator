"""On-demand reranker process (`reranker.manage = true`, Linux only).

Started the first time a request needs it and stopped after `idle_seconds` without use, which frees its GPU memory.
The llama.cpp router cannot do this: its idle timeout and --models-max are global, so a reranker entry there would
evict the chat model on every turn. A server already answering on the URL is used as is ("external") and never stopped.
"""

from __future__ import annotations

import asyncio
import ctypes
import logging
import os
import re
import signal
import time
from collections.abc import Awaitable, Callable
from urllib.parse import urlparse

import httpx

from ..config import Config
from .retrieval import RetrievalError

logger = logging.getLogger("potator")

PR_SET_PDEATHSIG = 1


def _die_with_parent() -> None:
    """Child hook: the kernel sends SIGTERM to the reranker if the proxy dies (prctl, Linux only)."""
    ctypes.CDLL("libc.so.6", use_errno=True).prctl(PR_SET_PDEATHSIG, signal.SIGTERM)


def build_launch(c: Config, host: str, port: int) -> tuple[list[str], dict[str, str]]:
    """Command line and environment of the reranker server.

    A "CUDA<N>" device goes through CUDA_VISIBLE_DEVICES: `--device CUDA1` alone was measured to still leave a
    ~220 MiB CUDA context on GPU 0."""
    b = str(c.reranker_batch_tokens)
    cmd = [
        c.reranker_binary,
        "--model",
        c.reranker_model_path,
        "--host",
        host,
        "--port",
        str(port),
        "--reranking",
        "--pooling",
        "rank",
        "--embedding",
        "--ctx-size",
        str(c.reranker_ctx_size),
        "--parallel",
        "1",
        "--batch-size",
        b,
        "--ubatch-size",
        b,
        "--n-gpu-layers",
        str(c.reranker_n_gpu_layers),
    ]
    env = dict(os.environ)
    cuda = re.fullmatch(r"CUDA(\d+)", c.reranker_device)
    if cuda:
        env["CUDA_VISIBLE_DEVICES"] = cuda.group(1)
    elif c.reranker_device:
        cmd += ["--device", c.reranker_device]
    return cmd, env


class Lease:
    """One in-flight use of the reranker; the process is not stopped while a lease is open."""

    def __init__(self, manager: RerankerManager, state: str, load_s: float):
        self._manager = manager
        self.state = state  # "cold" (had to start it) | "warm" | "external"
        self.load_s = load_s  # seconds spent starting the process (0 unless cold)
        self._released = False

    async def release(self) -> None:
        if self._released:
            return
        self._released = True
        await self._manager._release()


class RerankerManager:
    def __init__(
        self,
        config: Config,
        *,
        clock: Callable[[], float] = time.monotonic,
        spawn: Callable[[], Awaitable] | None = None,
        probe: Callable[[], Awaitable[bool]] | None = None,
    ):
        self._cfg = config
        self._clock = clock
        self._url = urlparse(config.reranker_url)
        self._health_url = f"{self._url.scheme}://{self._url.netloc}/health"
        self._spawn = spawn or self._spawn_process
        self._probe = probe or self._http_probe
        self._proc = None
        self._lock = asyncio.Lock()
        self._inflight = 0
        self._last_used = clock()
        self._http: httpx.AsyncClient | None = None

    async def _http_probe(self) -> bool:
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=2.0)
        try:
            return (await self._http.get(self._health_url)).status_code == 200
        except httpx.HTTPError:
            return False

    async def _spawn_process(self):
        cmd, env = build_launch(self._cfg, self._url.hostname or "127.0.0.1", self._url.port or 8090)
        with open(self._cfg.reranker_log_path, "ab") as log:
            return await asyncio.create_subprocess_exec(
                *cmd,
                stdout=log,
                stderr=asyncio.subprocess.STDOUT,
                env=env,
                preexec_fn=_die_with_parent,
            )

    async def acquire(self) -> Lease:
        t0 = time.monotonic()
        async with self._lock:
            if self._proc is not None and self._proc.returncode is not None:
                logger.warning("reranker process exited unexpectedly (code %s)", self._proc.returncode)
                self._proc = None
            if self._proc is not None:
                if await self._probe():
                    state = "warm"
                else:
                    logger.warning("managed reranker does not answer /health, restarting it")
                    await self._stop_locked()
                    await self._start()
                    state = "cold"
            elif await self._probe():
                state = "external"
            else:
                await self._start()
                state = "cold"
            self._inflight += 1
        return Lease(self, state, time.monotonic() - t0 if state == "cold" else 0.0)

    async def _release(self) -> None:
        async with self._lock:
            self._inflight -= 1
            self._last_used = self._clock()
            if self._cfg.reranker_idle_seconds == 0 and self._inflight == 0:
                await self._stop_locked()

    async def _start(self) -> None:
        logger.info("starting reranker (%s)", self._cfg.reranker_model_path)
        try:
            self._proc = await self._spawn()
        except OSError as e:
            raise RetrievalError(f"reranker: cannot launch {self._cfg.reranker_binary}: {e}") from e
        deadline = time.monotonic() + self._cfg.reranker_startup_timeout_s
        while True:
            if self._proc.returncode is not None:
                code = self._proc.returncode
                self._proc = None
                raise RetrievalError(f"reranker: process exited with code {code} during startup")
            if await self._probe():
                return
            if time.monotonic() > deadline:
                await self._stop_locked()
                raise RetrievalError(f"reranker: not ready after {self._cfg.reranker_startup_timeout_s:.0f}s")
            await asyncio.sleep(0.1)

    async def _stop_locked(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None or proc.returncode is not None:
            return
        proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), timeout=10)
        except TimeoutError:
            proc.kill()
            await proc.wait()
        logger.info("reranker stopped")

    async def reap_if_idle(self) -> bool:
        """Stops the managed process after idle_seconds without use; True if it was stopped."""
        async with self._lock:
            if self._proc is None or self._inflight > 0:
                return False
            if self._clock() - self._last_used < self._cfg.reranker_idle_seconds:
                return False
            logger.info("reranker idle for %.0fs, unloading", self._clock() - self._last_used)
            await self._stop_locked()
            return True

    async def run_watcher(self) -> None:
        while True:
            await asyncio.sleep(1.0)
            try:
                await self.reap_if_idle()
            except Exception:  # the watcher must outlive one failed reap; logger.exception records it
                logger.exception("reranker idle watcher failed")

    async def shutdown(self) -> None:
        async with self._lock:
            await self._stop_locked()
        if self._http is not None:
            await self._http.aclose()
