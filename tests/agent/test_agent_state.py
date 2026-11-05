"""AgentState: openings, script-built reports, the loop detector, error folders and the checklist (no models)."""

import json

import pytest

from potator.agent.plan import PlanError, Step, parse_plan
from potator.agent.state import AgentState, trim_output
from potator.config import AGENT_DEFAULTS, agent_settings
from potator.models import ConfigError

REFUSED = "nginx: [emerg] bind() to 0.0.0.0:80 failed (98: Address already in use)\n"


def half(text: str) -> int:
    return len(text) // 2


def settings(**over) -> dict:
    s = {k: dict(v) for k, v in AGENT_DEFAULTS.items()}
    for sec, vals in over.items():
        s[sec].update(vals)
    return s


def plan(*goals, **step) -> list[Step]:
    return [Step(g, **step) for g in goals]


def test_parse_plan_shapes():
    text = "intro\n```json\n" + json.dumps({"steps": [{"goal": "a", "expected": ["Running"]}, {"goal": "b"}]}) + "\n```"
    p = parse_plan(text, 2)
    assert [s.goal for s in p] == ["a", "b"] and p[0].expected == ["Running"] and p[1].requires == []
    bad = [
        "no json",
        '{"steps": []}',
        json.dumps({"steps": [{"goal": ""}, {"goal": "x"}]}),
        json.dumps({"steps": [{"goal": "a", "requires": "x"}, {"goal": "b"}]}),
        json.dumps({"steps": [{"goal": "a", "expected": "x"}]}),
    ]
    for text in bad:
        with pytest.raises(PlanError):
            parse_plan(text, 1)


def test_opening_shows_task_plan_and_current_step_and_finished_steps_leave():
    st = AgentState(
        "TASK. DO NOT TOUCH /srv/data.", plan("Install nginx", "Start nginx", requires=["port"]), settings(), half
    )
    first = st.opening()
    assert "TASK HEADER" in first and "DO NOT TOUCH /srv/data" in first and "1. [CURRENT] Install nginx" in first
    assert "CURRENT STEP (1 of 2): Install nginx" in first and "Requires: port" in first and "step_done" in first
    st.observe("apt-get install -y nginx", "Setting up nginx (1.24.0) ...", 0)
    assert st.finish_step() and st.step_calls == []
    second = st.opening(st.report(), "REPORT OF THE PREVIOUS STEP")
    assert "1. [done] Install nginx" in second and "CURRENT STEP (2 of 2): Start nginx" in second
    assert not st.finish_step()  # the last step


def test_automatic_stretches_have_no_plan_and_never_run_out():
    st = AgentState("T", None, settings(), half)
    first = st.opening()
    assert "AUTOMATIC STRETCH 1" in first and "PLAN" not in first and "step_done" not in first
    for _ in range(5):
        assert st.finish_step()
    assert st.cur == 5 and "AUTOMATIC STRETCH 6" in st.opening()


def test_report_is_built_by_script_skips_log_reads_and_keeps_errors():
    st = AgentState("T", plan("a", "b", guidelines=["use --now"]), settings(report={"last_calls": 5}), half)
    for i in range(7):
        st.observe(f"echo {i}", str(i), 0)
        st.observe("tail -n 80 /var/log/nginx/error.log", "LOGLINE", 0)
    st.observe("apt-get install -y nginx", "E: Unable to locate package nginx", 100)
    r = st.report()
    assert "LOGLINE" not in r and "E: Unable to locate package nginx" in r and "- use --now" in r
    assert r.count("$ echo") == 4 and "- package nginx" in r


def test_report_trims_outputs_and_caps_its_tokens():
    big = "\n".join(f"line {i}" for i in range(200))
    out = trim_output(big, 40)
    assert out.split("\n")[0] == "line 0" and out.split("\n")[-1] == "line 199" and "[… 120 lines in the store]" in out
    assert trim_output("a\nb", 40) == "a\nb"
    st = AgentState("T", plan("a"), settings(big_output={"tokens": 10**6}), half)
    for i in range(5):
        st.observe(f"cat /etc/f{i}", big.replace("line", f"f{i}"), 0)
    full = st.report()
    small = AgentState("T", plan("a"), settings(report={"max_tokens": 300}, big_output={"tokens": 10**6}), half)
    small.calls, small.step_calls = st.calls, st.step_calls
    assert full.count("lines in the store") == 5 and half(small.report()) <= 300 < half(full)


def test_big_outputs_enter_the_history_cut():
    st = AgentState("T", plan("a"), settings(big_output={"tokens": 4000}), half)
    big = "\n".join(f"row {i:05d} " + "x" * 40 for i in range(1000))
    shown = st.observe("cat huge.csv", big, 0)
    assert "[… 920 lines in the store]" in shown and half(shown) <= 4000 and st.calls[0].out == big
    assert st.observe("echo hi", "hi", 0) == "hi"


def test_loop_detector_no_progress_and_same_error():
    st = AgentState("T", plan("a"), settings(loop={"no_new_calls": 3, "same_error_repeats": 3}), half)
    st.observe("systemctl start nginx", "", 0)
    for _ in range(2):
        st.observe("ls", "x", 0)
    assert st.trigger is None
    st.observe("ls", "x", 0)
    assert "3 calls in a row without anything new" in st.trigger
    st.reset_loop()
    for port in (5432, 5433, 5434):
        st.observe(f"psql -p {port}", f"psql: connection refused on 127.0.0.1:{port}", 2)
    assert st.trigger.startswith("the same error 3 times")


def test_replan_then_abandon():
    st = AgentState("T", plan("one", "two", "three"), settings(loop={"max_replans": 2}), half)
    assert st.can_replan()
    st.replanned(plan("one bis"))
    assert [s.goal for s in st.plan] == ["one bis"] and st.replans == {0: 1}
    st.plan += plan("two")
    st.replanned(None)  # a failed replan still counts
    assert not st.can_replan() and st.abandon() and st.cur == 1 and st.abandoned == [0]
    assert "1. [abandoned] one bis" in st.opening() and "[STUCK] two" in st.replan_request("loop", "R")


def test_error_folders_are_injected_once_per_step_when_entities_match():
    st = AgentState("T", plan("Configure", "Start"), settings(), half)
    assert "Earlier errors" not in st.observe("systemctl start nginx", REFUSED, 1)  # first error: no earlier folder
    st.finish_step()
    shown = st.observe("systemctl restart nginx", REFUSED, 1)
    assert "Earlier errors that touch the same things" in shown and '[errors of step 1: "Configure"]' in shown
    assert shown.count("Address already in use") == 2
    assert "Earlier errors" not in st.observe("systemctl restart nginx", REFUSED, 1)
    off = AgentState("T", plan("a", "b"), settings(error_folders={"enabled": False}), half)
    off.observe("systemctl start nginx", REFUSED, 1)
    off.finish_step()
    assert "Earlier errors" not in off.observe("systemctl restart nginx", REFUSED, 1)


def test_unrelated_errors_are_not_injected():
    st = AgentState("T", plan("a", "b"), settings(), half)
    st.observe("systemctl start nginx", REFUSED, 1)
    st.finish_step()
    assert "Earlier errors" not in st.observe("apt-get install -y redis", "E: Unable to locate package redis", 100)


def test_checklist_rows_verification_expected_marks_and_pending_steps():
    st = AgentState("T", plan("Start nginx", "Check", "Review", expected=["active (running)"]), settings(), half)
    st.observe("systemctl start nginx", "", 0)
    st.observe("systemctl status nginx", "inactive (dead)", 3)
    txt = st.checklist()
    assert "⬜ start service nginx (Start nginx) — step 1: still to see ['active (running)']" in txt
    assert (
        "⬜ step 1 (in progress): Start nginx" in txt
        and "⬜ step 3: Review" in txt
        and "status" not in txt.split("⛔")[0]
    )
    st.observe("systemctl status nginx", "active (running)", 0)
    assert "✅ start service nginx (Start nginx) — step 1" in st.checklist()
    st.finish_step()
    assert "✅ start service nginx" in st.checklist() and "⬜ step 1" not in st.checklist()


def test_failed_commands_are_blocked_until_the_world_changes():
    st = AgentState("T", plan("a", "b"), settings(checklist={"max_failed": 10}), half)
    st.observe("systemctl start app", "Job for app.service failed because the control process exited", 1)
    assert st.blocked("systemctl   start app").startswith("Job for app.service failed")
    assert "⛔ DO NOT REPEAT (failed):\n❌ systemctl start app — Job for app.service failed" in st.checklist()
    assert st.blocked("systemctl status app") is None
    st.observe("apt-get install -y libfoo", "", 0)  # a state-changing action succeeded
    assert st.blocked("systemctl start app") is None
    for i in range(12):
        st.observe(f"ls /nope{i}", "ls: cannot access: No such file", 2)
    assert st.checklist().count("❌ ls /nope") == 10
    assert AgentState("T", plan("a"), settings(checklist={"enabled": False}), half).blocked("x") is None


def test_pinned_notices_are_deduplicated_and_bounded():
    st = AgentState("T", plan("a"), settings(checklist={"pinned_tokens": 1500}), half)
    st.observe("apt-get install x", "W: x is deprecated: use y", 0)
    st.observe("apt-get install x", "W: x is deprecated: use y", 0)
    st.observe("journalctl -u x", "warning: noise in a log", 0)
    txt = st.checklist()
    assert "📌 PINNED NOTICES" in txt and txt.count("deprecated: use y") == 1 and "noise" not in txt
    small = AgentState("T", plan("a"), settings(checklist={"pinned_tokens": 40}), half)
    for i in range(8):
        small.observe("make", f"note: restriction number {i} must be respected", 0)
    assert half(small._pinned_text()) <= 40 and small.notices[-1]["call"] == 7
    assert "📌" not in AgentState("T", plan("a"), settings(checklist={"pinned_tokens": 0}), half).checklist()


def test_agent_settings_defaults_types_and_validation():
    assert agent_settings({}) == AGENT_DEFAULTS
    s = agent_settings({"agent": {"steps": {"auto_calls": 5}, "loop": {"no_new_calls": 9}}}, executor_context=20000)
    assert s["steps"]["auto_calls"] == 5 and s["loop"]["no_new_calls"] == 9 and s["window"]["tokens"] == 20000
    bad = [
        {"nope": {"x": 1}},
        {"planner": {"bogus": 1}},
        {"steps": {"auto_calls": "8"}},
        {"steps": {"auto_calls": True}},
        {"window": {"fat_margin": 40000}},
        {"planner": {"min_steps": 5, "max_steps": 2}},
        {"steps": {"auto_calls": 0}},
    ]
    for agent in bad:
        with pytest.raises(ConfigError):
            agent_settings({"agent": agent})
