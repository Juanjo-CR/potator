"""The agent gear's state: every call, the current step, the loop detector, error folders and the checklist.

It builds the texts that replace a finished step (a report assembled by this script, never a model's summary), the
message that opens each step and the checklist that closes every request. It talks to no model.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field

from .entities import actions, entities, error_signature, error_text, first_error_line, is_log_read, notice_lines
from .plan import Plan, Step
from .texts import t

CMD_KEEP = 25  # a command over 2 * CMD_KEEP lines (a heredoc writing a file) is shown cut; the measured arm used 25


@dataclass
class Call:
    idx: int
    step: int
    cmd: str
    out: str
    rc: int
    ents: set = field(default_factory=set)


@dataclass
class ErrorRecord:
    call: int
    cmd: str
    text: str
    ents: set


@dataclass
class Row:
    step: int
    verb: str
    entity: str
    call: int
    ok: bool
    attempts: int = 1
    verified: bool = False


def show_cmd(cmd: str) -> str:
    lines = cmd.split("\n")
    if len(lines) <= 2 * CMD_KEEP:
        return cmd
    return "\n".join([*lines[:CMD_KEEP], t("lines_in_store", n=len(lines) - 2 * CMD_KEEP), *lines[-CMD_KEEP:]])


def trim_output(out: str, keep: int) -> str:
    """First and last `keep` lines of an output, with a mark saying how many stay in the store."""
    lines = out.split("\n")
    if len(lines) <= 2 * keep:
        return out
    return "\n".join([*lines[:keep], t("lines_in_store", n=len(lines) - 2 * keep), *(lines[-keep:] if keep else [])])


def _norm(cmd: str) -> str:
    return re.sub(r"\s+", " ", cmd.strip())


class AgentState:
    def __init__(self, task: str, plan: Plan | None, settings: dict, count: Callable[[str], int]):
        """`plan` None = no planner: the run is cut into automatic stretches. `settings` = config.agent_settings()."""
        self.task, self.plan, self.s, self.count = task, plan, settings, count
        self.cur = 0
        self.calls: list[Call] = []
        self.step_calls: list[int] = []
        self.seen: set[str] = set()
        self.streak, self.sigs, self.trigger = 0, Counter(), None
        self.replans: dict[int, int] = {}
        self.abandoned: list[int] = []
        self.errors: dict[int, list[ErrorRecord]] = {}
        self.injected: dict[int, set[int]] = {}
        self.rows: dict[tuple[str, str], Row] = {}
        self.fails: list[dict] = []
        self.notices: list[dict] = []
        self.events: list[dict] = []

    def goal(self, i: int) -> str:
        return self.plan[i].goal if self.plan else f"automatic stretch {i + 1}"

    def observe(self, cmd: str, out: str, rc: int) -> str:
        """Records a finished call; returns what the executor sees: the output, maybe cut, and related error folders."""
        c = Call(len(self.calls), self.cur, cmd, out, rc, entities(cmd, out))
        self.calls.append(c)
        self.step_calls.append(c.idx)
        new = c.ents - self.seen
        self.seen |= c.ents
        err = error_text(cmd, out, rc)
        self._watch_loop(bool(new), cmd, err, rc)
        if self.s["checklist"]["enabled"]:
            self._check(c)
        shown = self._cut_big(out)
        if err is None:
            return shown
        rec = ErrorRecord(c.idx, cmd, err, {e for e in entities(cmd, err) if not e.startswith("http ")})
        done = self.injected.setdefault(self.cur, set())
        related = [
            j
            for j, recs in sorted(self.errors.items())
            if j < self.cur and j not in done and any(r.ents & rec.ents for r in recs)
        ]
        self.errors.setdefault(self.cur, []).append(rec)
        if not (related and self.s["error_folders"]["enabled"]):
            return shown
        done.update(related)
        self.events.append(dict(kind="error_folders", call=c.idx, steps=related))
        folders = [
            t("folder", n=j + 1, goal=self.goal(j))
            + "\n"
            + "\n".join(f"$ {show_cmd(r.cmd)}\n{r.text}" for r in self.errors[j])
            for j in related
        ]
        return shown + "\n\n" + t("folders_head") + "\n" + "\n\n".join(folders)

    def _watch_loop(self, progress: bool, cmd: str, err: str | None, rc: int) -> None:
        loop = self.s["loop"]
        self.streak = 0 if progress else self.streak + 1
        sig = error_signature(cmd, err, rc) if err is not None else None
        if sig:
            self.sigs[sig] += 1
        if self.streak >= loop["no_new_calls"]:
            self.trigger = self.trigger or t("loop_no_progress", n=self.streak)
        elif sig and self.sigs[sig] >= loop["same_error_repeats"]:
            self.trigger = self.trigger or t("loop_same_error", n=self.sigs[sig], sig=sig)

    def reset_loop(self) -> None:
        self.streak, self.sigs, self.trigger = 0, Counter(), None

    def _cut_big(self, out: str) -> str:
        """An output over big_output.tokens enters the history cut by lines; the original stays in the store."""
        limit = self.s["big_output"]["tokens"]
        text = out
        for keep in (40, 20, 10, 5, 2, 1, 0):
            if self.count(text) <= limit:
                break
            text = trim_output(out, keep)
        return text

    def _check(self, c: Call) -> None:
        acts = actions(c.cmd)
        for verb, ent in acts:
            prev = self.rows.get((verb, ent))
            self.rows[(verb, ent)] = Row(c.step, verb, ent, c.idx, c.rc == 0, (prev.attempts if prev else 0) + 1)
        if acts and c.rc == 0:
            self.fails.clear()  # the world changed: a command that failed before may work now
        if c.rc != 0:
            key = _norm(c.cmd)
            self.fails = [f for f in self.fails if f["key"] != key]
            self.fails.append(dict(key=key, cmd=c.cmd.strip(), err=first_error_line(c.out), step=c.step))
        budget = self.s["checklist"]["pinned_tokens"]
        if budget > 0:
            for line in notice_lines(c.cmd, c.out):
                if all(n["line"] != line for n in self.notices):
                    self.notices.append(dict(line=line, call=c.idx))
            while self.notices and self.count(self._pinned_text()) > budget:
                self.notices.pop(0)

    def _pinned_text(self) -> str:
        return "\n".join(f"- {n['line']} (call {n['call'] + 1})" for n in self.notices)

    def blocked(self, cmd: str) -> str | None:
        """The error of an identical earlier command that failed and is still blocked, else None."""
        if not self.s["checklist"]["enabled"]:
            return None
        return next((f["err"] for f in self.fails if f["key"] == _norm(cmd)), None)

    def missing_expected(self) -> list[str]:
        """The current step's `expected` marks that no output of the step contains (case-insensitive)."""
        if not self.plan:
            return []
        text = "\n".join(self.calls[i].out for i in self.step_calls).lower()
        return [m for m in self.plan[self.cur].expected if m.lower() not in text]

    def checklist(self) -> str:
        cfg, missing = self.s["checklist"], self.missing_expected()
        lines = []
        for r in sorted(self.rows.values(), key=lambda r: r.call):
            if not r.ok:
                continue  # failures are listed under ⛔
            tag = f" ×{r.attempts}" if r.attempts > 1 else ""
            where = f"{r.verb} {r.entity}{tag} ({self.goal(r.step)[:60]}) — {t('step')} {r.step + 1}"
            if r.verified or (r.step == self.cur and not missing):
                lines.append(f"✅ {where}")
            else:
                why = t("checklist_missing", marks=missing) if r.step == self.cur else t("checklist_unchecked")
                lines.append(f"⬜ {where}: {why}")
        omitted = max(0, len(lines) - cfg["max_rows"])
        lines = ([t("checklist_omitted", n=omitted)] if omitted else []) + lines[omitted:]
        for i in range(self.cur, len(self.plan or [])):
            lines.append(f"⬜ {t('step')} {i + 1}{t('in_progress') if i == self.cur else ''}: {self.goal(i)[:120]}")
        fails = [f"❌ {show_cmd(f['cmd'])} — {f['err']} — {t('step')} {f['step'] + 1}" for f in self.fails]
        text = "\n".join(
            [
                t("checklist_head"),
                *(lines or [t("checklist_empty")]),
                t("do_not_repeat"),
                *(fails[-cfg["max_failed"] :] or [t("none")]),
            ]
        )
        if cfg["pinned_tokens"] > 0:
            text += "\n" + t("pinned") + "\n" + (self._pinned_text() or t("none"))
        return text

    def report(self) -> str:
        """The script-built report that replaces the history of the current step."""
        rep = self.s["report"]
        calls = [self.calls[i] for i in self.step_calls]
        errors = "\n".join(f"$ {show_cmd(r.cmd)}\n{r.text}" for r in self.errors.get(self.cur, [])) or t("none")
        last = [c for c in calls if not is_log_read(c.cmd)][-rep["last_calls"] :]
        guidelines = "\n".join(f"- {g}" for g in (self.plan[self.cur].guidelines if self.plan else [])) or t("none")
        touched = sorted(set().union(*(c.ents for c in calls))) if calls else []
        touched_text = "\n".join(f"- {e}" for e in touched[:40]) or t("none")
        text = ""
        for keep in (rep["keep_lines"], 20, 10, 5, 2, 1, 0):
            body = "\n\n".join(f"$ {show_cmd(c.cmd)}\n{trim_output(c.out, keep)}" for c in last) or t("none")
            text = "\n\n".join(
                [
                    f"{t('report_errors')}\n{errors}",
                    f"{t('report_calls', n=len(last), k=keep)}\n{body}",
                    f"{t('report_guidelines')}\n{guidelines}",
                    f"{t('report_entities')}\n{touched_text}",
                ]
            )
            if self.count(text) <= rep["max_tokens"]:
                break
        return text

    def _mark(self, i: int) -> str:
        if i in self.abandoned:
            return t("mark_abandoned")
        return t("mark_done") if i < self.cur else t("mark_current") if i == self.cur else t("mark_pending")

    def opening(self, report: str = "", label: str = "") -> str:
        """The user message that opens the current step: task, plan, the report it replaces, then the step."""
        lines = [t("header"), self.task.strip(), ""]
        if self.plan:
            lines += [t("plan"), *(f"{i + 1}. [{self._mark(i)}] {s.goal}" for i, s in enumerate(self.plan)), ""]
        if report:
            lines += [label, report, ""]
        if not self.plan:
            return "\n".join([*lines, t("auto_stretch", n=self.cur + 1)])
        s: Step = self.plan[self.cur]
        lines += [
            t("current_step", n=self.cur + 1, m=len(self.plan), goal=s.goal),
            t("requires", items="; ".join(s.requires) or t("nothing")),
            t("guidelines", items="; ".join(s.guidelines) or t("nothing")),
        ]
        if s.expected:
            lines.append(t("expected", items="; ".join(s.expected)))
        return "\n".join([*lines, "", t("work_only")])

    def finish_step(self) -> bool:
        """The executor closed the step: its rows are verified if every expected mark was seen; False after the last."""
        missing = self.missing_expected()
        for r in self.rows.values():
            if r.step == self.cur and r.ok:
                r.verified = not missing
        return self._next()

    def abandon(self) -> bool:
        self.abandoned.append(self.cur)
        self.events.append(dict(kind="abandon", step=self.cur))
        return self._next()

    def _next(self) -> bool:
        if self.plan and self.cur + 1 >= len(self.plan):
            return False
        self.cur += 1
        self.step_calls = []
        self.reset_loop()
        return True

    def can_replan(self) -> bool:
        return self.replans.get(self.cur, 0) < self.s["loop"]["max_replans"]

    def replanned(self, steps: Plan | None) -> None:
        """One retry of the stuck step: with new steps from the planner, or (None) with its report only."""
        self.replans[self.cur] = self.replans.get(self.cur, 0) + 1
        if steps:
            self.plan[self.cur :] = steps
        self.events.append(dict(kind="replan", step=self.cur, new_steps=len(steps) if steps else 0))
        self.reset_loop()

    def replan_request(self, reason: str, report: str) -> str:
        marks = [t("mark_stuck") if i == self.cur else self._mark(i) for i in range(len(self.plan))]
        plan = "\n".join(f"{i + 1}. [{m}] {s.goal}" for i, (m, s) in enumerate(zip(marks, self.plan, strict=True)))
        return t("replan", task=self.task.strip(), plan=plan, n=self.cur + 1, reason=reason, report=report)
