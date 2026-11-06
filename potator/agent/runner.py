"""EXPERIMENTAL and unevaluated: the agent loop over the executor (and optional planner) named in config.toml.

    from potator.agent.runner import run_agent
    result = run_agent("Install and start nginx", "config.toml", run_command=my_sandboxed_shell)

`run_command(cmd) -> (output, exit_code)` is yours: Potator never executes a command. The model can write any
command, so run them in a sandbox (a container without network access, a throwaway VM).
"""

from __future__ import annotations

import json
import math
import warnings
from collections.abc import Callable

import httpx

from ..config import agent_settings, default_path, read_config
from ..models import ConfigError, ModelError, Role, complete, load_roles
from ..proxy.tokenizer import DEFAULT_MARGIN, FALLBACK_CHARS_PER_TOKEN
from .plan import Plan, PlanError, parse_plan
from .state import AgentState
from .texts import EXECUTOR_SYSTEM, PLANNER_SYSTEM, t

BASH = {
    "type": "function",
    "function": {
        "name": "bash",
        "description": "Run one shell command and get its output.",
        "parameters": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]},
    },
}
STEP_DONE = {
    "type": "function",
    "function": {
        "name": "step_done",
        "description": "Call this, with no arguments, when the goal of the current step is met.",
        "parameters": {"type": "object", "properties": {}},
    },
}
MAX_NUDGES = 3


def estimate(text: str) -> int:
    """The proxy's token estimate for servers without /tokenize (4.5 characters per token + 30 %)."""
    return math.ceil(len(text) / FALLBACK_CHARS_PER_TOKEN * (1 + DEFAULT_MARGIN))


def make_plan(task: str, planner: Role, settings: dict, client: httpx.Client) -> Plan:
    """The planner's plan, with one retry that shows it its parse error."""
    lo, hi = settings["planner"]["min_steps"], settings["planner"]["max_steps"]
    msgs = [{"role": "system", "content": PLANNER_SYSTEM.format(lo=lo, hi=hi)}, {"role": "user", "content": task}]
    err = ""
    for _ in range(2):
        text = complete(planner, msgs, client=client)["choices"][0]["message"].get("content") or ""
        try:
            return parse_plan(text, lo, hi)
        except PlanError as e:
            err = str(e)
            msgs += [{"role": "assistant", "content": text}, {"role": "user", "content": t("invalid_plan", err=err)}]
    raise ModelError(
        f"models.planner did not return a valid plan twice ({err}). "
        "Try a stronger planner model or set enabled = false."
    )


def _ruminated(answer: dict, settings: dict) -> bool:
    """A reply with no tool call that hit the length cap or spent at least rescue.min_tokens."""
    msg, used = answer["choices"][0]["message"], (answer.get("usage") or {}).get("completion_tokens") or 0
    cut = answer["choices"][0].get("finish_reason") == "length"
    return not msg.get("tool_calls") and (cut or used >= settings["rescue"]["min_tokens"])


def _parses(tc: dict) -> bool:
    """Whether a tool call's arguments are JSON. llama.cpp parses the arguments of every tool call in the history and
    answers HTTP 500 to the whole request if one does not parse, so such a call must never enter the history."""
    try:
        json.loads(tc["function"].get("arguments") or "{}")
    except (ValueError, TypeError):
        return False
    return True


class Run:
    """One run of the loop; run_agent() is the public entry point."""

    def __init__(self, task: str, settings: dict, executor: Role, planner: Role | None, run_command, client, log):
        self.s, self.executor, self.planner, self.run_command, self.client, self.log = (
            settings,
            executor,
            planner,
            run_command,
            client,
            log,
        )
        plan = make_plan(task, planner, settings, client) if planner else None
        self.state = AgentState(task, plan, settings, estimate)
        self.tools = [BASH, STEP_DONE] if plan else [BASH]
        self.opening, self.history = self.state.opening(), []
        self.calls = self.prunes = self.nudges = self.truncated = self.cut_streak = 0

    def messages(self) -> list[dict]:
        msgs = [
            {"role": "system", "content": EXECUTOR_SYSTEM},
            {"role": "user", "content": self.opening},
            *self.history,
        ]
        if self.s["checklist"]["enabled"]:  # last, so pruning never removes it and the cached prefix is not broken
            msgs.append({"role": "user", "content": self.state.checklist()})
        return msgs

    def ask(self) -> tuple[dict, str | None]:
        msgs = self.messages()
        answer = complete(self.executor, msgs, self.tools, self.client)
        if self.s["rescue"]["enabled"] and _ruminated(answer, self.s):
            msgs[-1] = dict(msgs[-1], content=f"{msgs[-1]['content']}\n\n{t('rescue')}")
            effort = self.s["rescue"]["reasoning_effort"] or None
            answer = complete(self.executor, msgs, self.tools, self.client, reasoning_effort=effort)
            self.state.events.append(dict(kind="rescue", call=len(self.state.calls)))
        return answer["choices"][0]["message"], answer["choices"][0].get("finish_reason")

    def reopen(self, report: str, label: str) -> None:
        self.prunes += 1
        self.opening, self.history = self.state.opening(report, t(label)), []

    def tool_call(self, tc: dict) -> tuple[str, bool]:
        """(tool message content, whether it was step_done)."""
        if tc["function"]["name"] == "step_done":
            return "ok", True
        try:
            cmd = json.loads(tc["function"].get("arguments") or "{}")["command"]
        except (ValueError, KeyError, TypeError):
            return t("invalid_call"), False
        self.calls += 1
        if (err := self.state.blocked(cmd)) is not None:
            self.state.events.append(dict(kind="blocked", cmd=cmd))
            return t("blocked", err=err), False
        out, rc = self.run_command(cmd)
        self.log(f"$ {cmd}  [exit {rc}]")
        return self.state.observe(cmd, out, rc), False

    def after_reply(self, step_done: bool) -> str | None:
        """Prunes when a step ends, loops or grows fat; returns "done" or "abandoned" when the run is over."""
        st = self.state
        if step_done:
            report = st.report()
            if not st.finish_step():
                return "done"
            self.reopen(report, "previous_report")
        elif not st.plan and len(st.step_calls) >= self.s["steps"]["auto_calls"]:
            report = st.report()
            st.finish_step()
            self.reopen(report, "previous_report")
        elif st.trigger:
            report = st.report()
            if st.can_replan():
                st.replanned(self.replan(st.trigger, report) if st.plan else None)
                self.reopen(report, "step_so_far")
            elif st.abandon():
                self.reopen(report, "previous_report")
            else:
                return "abandoned"
        elif (
            estimate(json.dumps(self.messages(), ensure_ascii=False))
            > self.s["window"]["tokens"] - self.s["window"]["fat_margin"]
        ):
            self.reopen(st.report(), "step_so_far")
        return None

    def replan(self, reason: str, report: str) -> Plan | None:
        msgs = [
            {"role": "system", "content": PLANNER_SYSTEM.format(lo=1, hi=self.s["planner"]["max_steps"])},
            {"role": "user", "content": self.state.replan_request(reason, report)},
        ]
        text = complete(self.planner, msgs, client=self.client)["choices"][0]["message"].get("content") or ""
        try:
            return parse_plan(text, 1, self.s["planner"]["max_steps"])
        except PlanError as e:  # the step goes on with its report only; the run does not stop for a bad replan
            self.state.events.append(dict(kind="replan_invalid", step=self.state.cur, error=str(e)))
            return None

    def loop(self) -> dict:
        ended, final = "cap", ""
        while self.calls < self.s["executor"]["max_calls"]:
            reply, finish = self.ask()
            tcs = reply.get("tool_calls") or []
            if tcs and (finish == "length" or not all(_parses(tc) for tc in tcs)):
                self.truncated += 1  # the reply is dropped: nothing of it is run or kept
                self.cut_streak += 1
                if self.cut_streak > MAX_NUDGES:
                    ended = "abandoned"
                    break
                self.history.append({"role": "user", "content": t("truncated")})
                continue
            self.cut_streak = 0
            if not tcs:
                if not self.state.plan:
                    ended, final = "done", reply.get("content") or ""
                    break
                self.nudges += 1  # a planned step ends with step_done, not with text
                if self.nudges > MAX_NUDGES:
                    ended = "abandoned"
                    break
                self.history += [
                    {"role": "assistant", "content": reply.get("content") or ""},
                    {"role": "user", "content": t("nudge")},
                ]
                continue
            self.history.append({"role": "assistant", "content": reply.get("content"), "tool_calls": tcs})
            done = False
            for tc in tcs:
                content, is_done = self.tool_call(tc)
                done = done or is_done
                self.history.append({"role": "tool", "tool_call_id": tc["id"], "content": content})
            if done:
                self.nudges = 0
            if (end := self.after_reply(done)) is not None:
                ended, final = end, "all steps done" if end == "done" else ""
                break
        st = self.state
        return {
            "final": final,
            "ended": ended,
            "calls": self.calls,
            "prunes": self.prunes,
            "plan": [vars(s) for s in st.plan or []],
            "abandoned": st.abandoned,
            "events": st.events,
            "truncated_calls": self.truncated,
        }


def run_agent(
    task: str,
    config_path=None,
    run_command: Callable[[str], tuple[str, int]] | None = None,
    *,
    client: httpx.Client | None = None,
    log: Callable[[str], None] = lambda _: None,
) -> dict:
    """Runs `task`; returns {"final", "ended": "done"|"cap"|"abandoned", "calls", "prunes", "plan", "abandoned",
    "events", "truncated_calls"}. `truncated_calls` counts replies whose tool calls were cut at the length limit or
    were not JSON: they are not run and not kept in the history (more than 3 in a row end the run as "abandoned")."""
    warnings.warn(
        "potator.agent is EXPERIMENTAL and unevaluated; the published agent results came from another "
        "harness (see the README).",
        stacklevel=2,
    )
    if run_command is None:
        raise ConfigError(
            "run_agent needs run_command(cmd) -> (output, exit_code): Potator never runs commands itself."
        )
    data = read_config(config_path or default_path())
    roles = load_roles(data, require_reader=False)
    executor, planner = roles.get("executor"), roles.get("planner")
    if executor is None or not executor.enabled:
        raise ConfigError("The agent gear needs a [models.executor] table (the model that runs the commands).")
    settings = agent_settings(data, executor.context)
    own = client or httpx.Client()
    try:
        return Run(
            task, settings, executor, planner if planner and planner.enabled else None, run_command, own, log
        ).loop()
    finally:
        if client is None:
            own.close()
