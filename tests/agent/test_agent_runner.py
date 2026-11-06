"""run_agent over fake OpenAI-compatible servers: with and without a planner, loops, fat steps, blocked commands,
rumination and an end-to-end run with a fake shell."""

import json

import pytest
from fakeapi import FakeAPI

from potator.agent.runner import run_agent
from potator.models import ConfigError

pytestmark = pytest.mark.filterwarnings("ignore:potator.agent is EXPERIMENTAL")


def call(cmd, i=0):
    args = json.dumps({"command": cmd})
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [{"id": f"c{i}", "type": "function", "function": {"name": "bash", "arguments": args}}],
    }


def done(i=0):
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [{"id": f"d{i}", "type": "function", "function": {"name": "step_done", "arguments": "{}"}}],
    }


def plan_reply(*goals, **step):
    return {"role": "assistant", "content": json.dumps({"steps": [{"goal": g, **step} for g in goals]})}


def shell(log, answers=None):
    def run(cmd):
        log.append(cmd)
        return (answers or {}).get(cmd, (f"output of {cmd}", 0))

    return run


def config(tmp_path, executor, planner=None, extra=""):
    text = f'[models.executor]\nbase_url = "{executor.base}"\nmodel = "small"\ncontext = 32000\nmax_tokens = 800\n'
    if planner:
        text += f'[models.planner]\nbase_url = "{planner.base}"\nmodel = "big"\napi_key_env = "PLANNER_KEY"\n'
    p = tmp_path / "c.toml"
    p.write_text(text + extra)
    return p


def chats(api):
    return [r["body"] for r in api.paths("/v1/chat/completions")]


def test_with_a_planner_on_another_server(tmp_path, monkeypatch):
    planner = FakeAPI(chat_replies=[plan_reply("make the file", "check the file", "report")], require_key="pk")
    executor = FakeAPI(chat_replies=[call("touch a", 1), done(1), call("ls", 2), done(2), call("echo end", 3), done(3)])
    monkeypatch.setenv("PLANNER_KEY", "pk")
    cmds = []
    try:
        res = run_agent("Make a file and check it", config(tmp_path, executor, planner), shell(cmds))
    finally:
        planner.close(), executor.close()
    assert res["ended"] == "done" and cmds == ["touch a", "ls", "echo end"] and len(res["plan"]) == 3
    assert res["prunes"] == 2
    assert planner.paths("/v1/chat/completions")[0]["headers"]["Authorization"] == "Bearer pk"
    assert "Authorization" not in executor.requests[0]["headers"]
    bodies = chats(executor)
    assert "CURRENT STEP (1 of 3): make the file" in bodies[0]["messages"][1]["content"]
    second = bodies[2]["messages"][1]["content"]
    assert "CURRENT STEP (2 of 3): check the file" in second and "REPORT OF THE PREVIOUS STEP" in second
    assert "$ touch a" in second and len(bodies[2]["messages"]) == 3  # system, opening, checklist: history pruned
    assert bodies[0]["messages"][-1]["content"].startswith("PROGRESS CHECKLIST")
    assert bodies[0]["model"] == "small" and bodies[0]["max_tokens"] == 800


def test_without_a_planner_steps_are_automatic(tmp_path):
    executor = FakeAPI(
        chat_replies=[*(call(f"echo {i}", i) for i in range(5)), {"role": "assistant", "content": "fin"}]
    )
    cmds = []
    try:
        res = run_agent(
            "Echo numbers", config(tmp_path, executor, extra="[agent.steps]\nauto_calls = 2\n"), shell(cmds)
        )
    finally:
        executor.close()
    assert res["ended"] == "done" and res["final"] == "fin" and len(cmds) == 5 and res["plan"] == []
    assert res["prunes"] == 2
    assert [t["function"]["name"] for t in chats(executor)[0]["tools"]] == ["bash"]
    assert "AUTOMATIC STRETCH 3" in chats(executor)[-1]["messages"][1]["content"]


def test_cap_on_calls_ends_the_run(tmp_path):
    executor = FakeAPI(chat_replies=[call(f"echo {i}", i) for i in range(10)])
    extra = "[agent.executor]\nmax_calls = 3\n[agent.steps]\nauto_calls = 50\n"
    cmds = []
    try:
        res = run_agent("loop", config(tmp_path, executor, extra=extra), shell(cmds))
    finally:
        executor.close()
    assert res["ended"] == "cap" and len(cmds) == 3


def test_a_loop_is_replanned_by_the_planner_then_the_step_is_abandoned(tmp_path, monkeypatch):
    monkeypatch.setenv("PLANNER_KEY", "pk")
    planner = FakeAPI(chat_replies=[plan_reply("fix it", "report"), plan_reply("fix it again", "report")])
    loop = [call("ls", i) for i in range(6)]
    executor = FakeAPI(chat_replies=[*loop, call("echo report", 9), done(9)])
    extra = "[agent.loop]\nno_new_calls = 2\nmax_replans = 1\n[agent.planner]\nmin_steps = 2\n"
    try:
        res = run_agent("Fix it", config(tmp_path, executor, planner, extra), shell([]))
    finally:
        planner.close(), executor.close()
    kinds = [e["kind"] for e in res["events"]]
    assert kinds[:2] == ["replan", "abandon"] and res["abandoned"] == [0] and res["ended"] == "done"
    replan_request = chats(planner)[1]["messages"][1]["content"]
    assert "stuck at step 1" in replan_request and "[STUCK] fix it" in replan_request
    assert "1. [abandoned] fix it again" in chats(executor)[-1]["messages"][1]["content"]


def test_a_fat_step_is_replaced_by_its_report(tmp_path):
    big = "\n".join(f"line {i} " + "y" * 60 for i in range(150))  # ~3.3k estimated tokens per output
    executor = FakeAPI(chat_replies=[*(call(f"cat f{i}", i) for i in range(4)), {"role": "assistant", "content": "ok"}])
    extra = "[agent.window]\ntokens = 12000\nfat_margin = 4000\n[agent.steps]\nauto_calls = 50\n"
    try:
        res = run_agent(
            "Read files", config(tmp_path, executor, extra=extra), shell([], {f"cat f{i}": (big, 0) for i in range(4)})
        )
    finally:
        executor.close()
    assert res["prunes"] >= 1 and res["ended"] == "done"
    pruned = [b for b in chats(executor) if "REPORT OF THIS STEP SO FAR" in b["messages"][1]["content"]]
    assert pruned and "AUTOMATIC STRETCH 1" in pruned[0]["messages"][1]["content"]


def test_a_failed_command_is_not_run_twice(tmp_path):
    executor = FakeAPI(
        chat_replies=[
            call("systemctl start app", 1),
            call("systemctl start app", 2),
            {"role": "assistant", "content": "gave up"},
        ]
    )
    cmds = []
    answers = {"systemctl start app": ("Job for app.service failed.", 1)}
    try:
        res = run_agent("Start app", config(tmp_path, executor), shell(cmds, answers))
    finally:
        executor.close()
    assert cmds == ["systemctl start app"] and any(e["kind"] == "blocked" for e in res["events"])
    tool_msgs = [m["content"] for m in chats(executor)[-1]["messages"] if m["role"] == "tool"]
    assert tool_msgs[-1].startswith("Not run: this exact command already failed")
    assert "⛔ DO NOT REPEAT (failed):\n❌ systemctl start app" in chats(executor)[-1]["messages"][-1]["content"]


def test_rumination_is_rescued_once_with_low_effort(tmp_path):
    rumination = {"role": "assistant", "content": "", "finish_reason": "length", "usage": {"completion_tokens": 800}}
    executor = FakeAPI(chat_replies=[rumination, call("echo go", 1), {"role": "assistant", "content": "done"}])
    try:
        res = run_agent("Go", config(tmp_path, executor), shell([]))
    finally:
        executor.close()
    second = chats(executor)[1]
    assert second["reasoning_effort"] == "low" and "Act now: call a tool" in second["messages"][-1]["content"]
    assert any(e["kind"] == "rescue" for e in res["events"]) and res["final"] == "done"
    assert "reasoning_effort" not in chats(executor)[2]


CUT_ARGS = '{"command": "cat > game.html << \'EOF\'\\n<html>\\n<body>\\n<canvas'  # cut mid-string: not JSON


def bad_call(args, i=0, finish="length"):
    return {
        "role": "assistant",
        "content": "",
        "finish_reason": finish,
        "tool_calls": [{"id": f"x{i}", "type": "function", "function": {"name": "bash", "arguments": args}}],
    }


def run_strict(tmp_path, replies):
    """A run against a fake server that, like llama.cpp, answers HTTP 500 to any request whose history holds a tool
    call with arguments that are not JSON."""
    executor, cmds = FakeAPI(chat_replies=replies, strict_tool_args=True), []
    try:
        res = run_agent("Go", config(tmp_path, executor), shell(cmds))
    finally:
        executor.close()
    return res, cmds, chats(executor)


def notice_and_valid_history(body):
    for m in body["messages"]:
        for tc in m.get("tool_calls") or []:
            json.loads(tc["function"]["arguments"])  # raises on a broken call left in the history
    return any(m["role"] == "user" and "was NOT run" in m["content"] for m in body["messages"])


def test_a_tool_call_cut_at_the_length_limit_stays_out_of_the_history(tmp_path):
    reply_after = [call("echo go", 1), {"role": "assistant", "content": "done"}]
    res, cmds, bodies = run_strict(tmp_path, [bad_call(CUT_ARGS), *reply_after])
    assert res["ended"] == "done" and res["final"] == "done" and cmds == ["echo go"] and len(bodies) == 3
    assert notice_and_valid_history(bodies[1]) and not any(m["role"] == "assistant" for m in bodies[1]["messages"])
    assert "chunks of at most 150 lines" in bodies[1]["messages"][2]["content"]
    assert notice_and_valid_history(bodies[2]) and res["truncated_calls"] == 1


def test_tool_call_arguments_that_are_not_json_stay_out_of_the_history(tmp_path):
    reply_after = [call("echo go", 1), {"role": "assistant", "content": "done"}]
    res, cmds, bodies = run_strict(tmp_path, [bad_call("not json", finish="tool_calls"), *reply_after])
    assert res["ended"] == "done" and cmds == ["echo go"] and res["truncated_calls"] == 1
    assert notice_and_valid_history(bodies[1]) and not any(m["role"] == "assistant" for m in bodies[1]["messages"])


def test_truncated_calls_are_counted_and_a_run_of_them_ends_it(tmp_path):
    res, cmds, _ = run_strict(tmp_path, [bad_call(CUT_ARGS, 1), call("echo a", 2), bad_call(CUT_ARGS, 3)])
    assert res["truncated_calls"] == 2 and cmds == ["echo a"] and res["ended"] == "done"
    res, cmds, bodies = run_strict(tmp_path, [bad_call(CUT_ARGS, i) for i in range(10)])
    assert res["ended"] == "abandoned" and res["truncated_calls"] == 4 and cmds == [] and len(bodies) == 4
    res, _, _ = run_strict(tmp_path, [call("echo a", 1), {"role": "assistant", "content": "done"}])
    assert res["truncated_calls"] == 0


def test_run_agent_refuses_without_run_command_or_executor(tmp_path):
    with pytest.raises(ConfigError, match="run_command"):
        run_agent("x", tmp_path / "missing.toml")
    p = tmp_path / "c.toml"
    p.write_text('[models.reader]\nbase_url = "http://x/v1"\ncontext = 1000\n')
    with pytest.raises(ConfigError, match="executor"):
        run_agent("x", p, run_command=lambda c: ("", 0))


class FakeHost:
    """A machine where nginx can be installed, configured on port 8080 and started."""

    def __init__(self):
        self.installed = self.configured = self.running = False
        self.log = []

    def __call__(self, cmd):
        self.log.append(cmd)
        if cmd == "apt-get install -y nginx":
            self.installed = True
            return "Setting up nginx (1.24.0) ...", 0
        if cmd.startswith("echo 'listen 8080;' >") and self.installed:
            self.configured = True
            return "", 0
        if cmd == "systemctl start nginx":
            if not self.configured:
                return "Job for nginx.service failed (port 80 already in use).", 1
            self.running = True
            return "", 0
        if cmd.startswith("curl"):
            return ("HTTP/1.1 200 OK", 0) if self.running else ("curl: (7) Failed to connect to localhost port 8080", 7)
        return f"bash: {cmd.split()[0]}: command not found", 127


def test_end_to_end_install_configure_start_and_check_a_service(tmp_path, monkeypatch):
    monkeypatch.setenv("PLANNER_KEY", "pk")
    steps = [
        {"goal": "Install nginx"},
        {"goal": "Listen on 8080", "requires": ["nginx installed"]},
        {"goal": "Start nginx", "guidelines": ["port 80 is taken"]},
        {"goal": "Check it answers", "expected": ["200 OK"]},
    ]
    planner = FakeAPI(chat_replies=[{"role": "assistant", "content": json.dumps({"steps": steps})}])
    executor = FakeAPI(
        chat_replies=[
            call("apt-get install -y nginx", 1),
            done(1),
            call("echo 'listen 8080;' > /etc/nginx/conf.d/app.conf", 2),
            done(2),
            call("systemctl start nginx", 3),
            done(3),
            call("curl -sI http://localhost:8080/", 4),
            done(4),
        ]
    )
    host = FakeHost()
    try:
        res = run_agent("Serve a site with nginx on port 8080", config(tmp_path, executor, planner), host)
    finally:
        planner.close(), executor.close()
    assert res["ended"] == "done" and host.running and res["calls"] == 4 and res["prunes"] == 3
    last = chats(executor)[-1]["messages"]
    assert "CURRENT STEP (4 of 4): Check it answers" in last[1]["content"]
    assert "Expected in the outputs: 200 OK" in last[1]["content"]
    checklist = last[-1]["content"]
    assert "✅ install package nginx (Install nginx) — step 1" in checklist
    assert "✅ write file /etc/nginx/conf.d/app.conf (Listen on 8080) — step 2" in checklist
    assert "✅ start service nginx (Start nginx) — step 3" in checklist
