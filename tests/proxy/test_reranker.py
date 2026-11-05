import asyncio

import pytest
from test_budget import count, mk_config, mk_turns

from potator.proxy import budget
from potator.proxy.budget import build_context
from potator.proxy.reranker import RerankerManager, build_launch
from potator.proxy.retrieval import RetrievalError
from potator.proxy.store import Conversation, StoredPiece


def run(coro):
    return asyncio.run(coro)


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class FakeProc:
    def __init__(self, returncode=None):
        self.returncode = returncode
        self.terminated = False

    def terminate(self):
        self.terminated = True
        self.returncode = -15

    def kill(self):
        self.returncode = -9

    async def wait(self):
        return self.returncode


class Harness:
    """A RerankerManager wired to a fake process table."""

    def __init__(self, idle=120, external=False, startup_returncode=None, never_ready=False, **cfg):
        self.clock = FakeClock()
        self.procs: list[FakeProc] = []
        self.external = external
        self.startup_returncode = startup_returncode
        self.never_ready = never_ready
        self.manager = RerankerManager(
            mk_config(reranker_idle_seconds=idle, **cfg), clock=self.clock, spawn=self._spawn, probe=self._probe
        )

    async def _spawn(self):
        proc = FakeProc(self.startup_returncode)
        self.procs.append(proc)
        return proc

    async def _probe(self):
        if self.external:
            return True
        if self.never_ready:
            return False
        return bool(self.procs) and self.procs[-1].returncode is None


def test_cold_then_warm():
    async def go():
        h = Harness()
        a = await h.manager.acquire()
        await a.release()
        b = await h.manager.acquire()
        await b.release()
        return h, a, b

    h, a, b = run(go())
    assert (a.state, b.state) == ("cold", "warm")
    assert a.load_s >= 0.0 and b.load_s == 0.0
    assert len(h.procs) == 1


def test_unloads_exactly_after_idle_seconds_then_reloads_cold():
    async def go():
        h = Harness(idle=120)
        lease = await h.manager.acquire()
        h.clock.t += 5
        await lease.release()  # last use at t0+5
        h.clock.t += 119
        before = await h.manager.reap_if_idle()
        h.clock.t += 1  # now exactly 120 s idle
        after = await h.manager.reap_if_idle()
        again = await h.manager.acquire()
        await again.release()
        return h, before, after, again

    h, before, after, again = run(go())
    assert before is False and after is True
    assert h.procs[0].terminated
    assert again.state == "cold" and len(h.procs) == 2


def test_never_reaped_while_a_request_is_in_flight():
    async def go():
        h = Harness(idle=120)
        lease = await h.manager.acquire()
        h.clock.t += 10_000
        reaped = await h.manager.reap_if_idle()
        await lease.release()
        return h, reaped

    h, reaped = run(go())
    assert reaped is False and not h.procs[0].terminated


def test_idle_zero_unloads_after_every_request():
    async def go():
        h = Harness(idle=0)
        a = await h.manager.acquire()
        await a.release()
        b = await h.manager.acquire()
        await b.release()
        return h, a, b

    h, a, b = run(go())
    assert (a.state, b.state) == ("cold", "cold")
    assert len(h.procs) == 2 and all(p.terminated for p in h.procs)


def test_external_server_is_used_and_never_started_or_killed():
    async def go():
        h = Harness(external=True)
        lease = await h.manager.acquire()
        await lease.release()
        h.clock.t += 10_000
        reaped = await h.manager.reap_if_idle()
        await h.manager.shutdown()
        return h, lease, reaped

    h, lease, reaped = run(go())
    assert lease.state == "external" and lease.load_s == 0.0
    assert h.procs == [] and reaped is False


def test_crashed_process_is_restarted_on_next_request():
    async def go():
        h = Harness()
        a = await h.manager.acquire()
        await a.release()
        h.procs[0].returncode = 139  # crashed
        b = await h.manager.acquire()
        await b.release()
        return h, b

    h, b = run(go())
    assert b.state == "cold" and len(h.procs) == 2


def test_startup_failures_raise_retrieval_error():
    with pytest.raises(RetrievalError, match="exited with code 1"):
        run(Harness(startup_returncode=1).manager.acquire())

    h = Harness(never_ready=True, reranker_startup_timeout_s=0.3)
    with pytest.raises(RetrievalError, match="not ready"):
        run(h.manager.acquire())
    assert h.procs[0].terminated

    async def boom():
        raise FileNotFoundError("llama-server")

    m = RerankerManager(mk_config(), spawn=boom, probe=lambda: asyncio.sleep(0, result=False))
    with pytest.raises(RetrievalError, match="cannot launch"):
        run(m.acquire())


# ---------- integration with build_context ----------


def conv_with(turns):
    pieces = [StoredPiece(f"t{t.idx}", t.idx, None, t.content, [1.0, 0.0]) for t in turns]
    return Conversation("c", turns=turns, pieces=pieces, indexed_up_to=len(turns))


def patch_retrieval(monkeypatch, embed_fails=False):
    async def embed(client, url, texts, headers=None, model=""):
        if embed_fails:
            raise RetrievalError("embeddings down")
        return [[1.0, 0.0] for _ in texts]

    async def rr(client, url, query, docs, batch_tokens=2048, headers=None, model=""):
        return [0.5 for _ in docs]

    monkeypatch.setattr(budget, "get_embeddings", embed)
    monkeypatch.setattr(budget, "rerank", rr)


def test_build_context_reports_cold_then_warm_and_releases_the_lease(monkeypatch):
    patch_retrieval(monkeypatch)
    turns = mk_turns(30)
    cfg = mk_config(total_window=200, block_tokens=30, n_blocks=2)

    async def go():
        h = Harness()
        first = await build_context(conv_with(turns), "SYS", turns, cfg, count, None, h.manager)
        second = await build_context(conv_with(turns), "SYS", turns, cfg, count, None, h.manager)
        return h, first, second

    h, first, second = run(go())
    assert (first.reranker_state, second.reranker_state) == ("cold", "warm")
    assert first.timings["reranker_load_s"] >= 0 and second.timings["reranker_load_s"] == 0.0
    assert h.manager._inflight == 0


def test_passthrough_never_starts_the_reranker(monkeypatch):
    patch_retrieval(monkeypatch)
    turns = mk_turns(5)

    async def go():
        h = Harness()
        res = await build_context(conv_with(turns), "SYS", turns, mk_config(total_window=1000), count, None, h.manager)
        return h, res

    h, res = run(go())
    assert res.passthrough and res.reranker_state == "unused" and h.procs == []


def test_embedding_failure_still_releases_the_lease_and_falls_back(monkeypatch):
    patch_retrieval(monkeypatch, embed_fails=True)
    turns = mk_turns(30)
    cfg = mk_config(total_window=200, block_tokens=30, n_blocks=2)

    async def go():
        h = Harness()
        res = await build_context(conv_with(turns), "SYS", turns, cfg, count, None, h.manager)
        await asyncio.sleep(0.05)  # let the late-release callback run
        return h, res

    h, res = run(go())
    assert "embeddings down" in res.fallback_reason
    assert h.manager._inflight == 0


def test_reranker_startup_failure_falls_back_to_truncation(monkeypatch):
    patch_retrieval(monkeypatch)
    turns = mk_turns(30)
    cfg = mk_config(total_window=200, block_tokens=30, n_blocks=2)

    async def go():
        h = Harness(startup_returncode=1)
        return await build_context(conv_with(turns), "SYS", turns, cfg, count, None, h.manager)

    res = run(go())
    assert "exited with code 1" in res.fallback_reason
    assert res.retrieved_blocks == [] and res.messages[0]["content"] == "SYS"


# ---------- launch command ----------


def test_cuda_device_is_pinned_through_the_environment_not_a_flag():
    cmd, env = build_launch(mk_config(reranker_device="CUDA1", reranker_model_path="r.gguf"), "127.0.0.1", 8090)
    assert env["CUDA_VISIBLE_DEVICES"] == "1" and "--device" not in cmd
    assert cmd[cmd.index("--batch-size") + 1] == "2048" and cmd[cmd.index("--ubatch-size") + 1] == "2048"
    assert cmd[cmd.index("--port") + 1] == "8090" and "--reranking" in cmd
    assert cmd[cmd.index("--model") + 1] == "r.gguf"


def test_other_device_values_use_the_flag_and_empty_means_unpinned():
    cmd, env = build_launch(mk_config(reranker_device="none"), "127.0.0.1", 8090)
    assert cmd[cmd.index("--device") + 1] == "none"
    cmd, env = build_launch(mk_config(reranker_device=""), "127.0.0.1", 8090)
    assert "--device" not in cmd
