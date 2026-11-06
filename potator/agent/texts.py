"""Every sentence the agent gear puts in front of the executor or the planner (the task text itself is the user's)."""

from __future__ import annotations

EXECUTOR_SYSTEM = (
    "You are an engineer working in a terminal through the `bash` tool. "
    "Do the task step by step, one command at a time, and read the outputs."
)
PLANNER_SYSTEM = (
    'You plan terminal work. Reply with ONLY a JSON object {{"steps": [{{"goal": str, "requires": [str], '
    '"guidelines": [str], "expected": [str]}}]}} with {lo}-{hi} steps. `goal`: what the step achieves. '
    "`requires`: facts from earlier steps it needs (file names, ports, services). `guidelines`: likely errors to "
    "avoid. `expected`: short literal strings the output of the step's check should contain (may be empty)."
)

TEXTS = {
    "header": "TASK HEADER (fixed, never changes)",
    "plan": "PLAN",
    "current_step": "CURRENT STEP ({n} of {m}): {goal}",
    "requires": "Requires: {items}",
    "guidelines": "Guidelines for likely errors: {items}",
    "expected": "Expected in the outputs: {items}",
    "nothing": "nothing",
    "work_only": (
        "Work only on this step. When it is done, call step_done (no arguments). Finished steps leave the context."
    ),
    "auto_stretch": (
        "AUTOMATIC STRETCH {n}: carry on with the task from the current state (the header is the whole task; what is "
        "already done is in the report and the checklist). When everything is checked, finish with a short summary, "
        "without calling any tool."
    ),
    "mark_done": "done",
    "mark_current": "CURRENT",
    "mark_pending": "pending",
    "mark_abandoned": "abandoned",
    "mark_stuck": "STUCK",
    "previous_report": "REPORT OF THE PREVIOUS STEP (built by a script, verbatim; full outputs stay in the store)",
    "step_so_far": "REPORT OF THIS STEP SO FAR (replaces its history; built by a script, verbatim)",
    "report_errors": "a) Errors of this step, verbatim:",
    "report_calls": (
        "b) Last {n} calls of the step (log reads not counted; long outputs cut to their first and last {k} lines):"
    ),
    "report_guidelines": "c) Planner guidelines for this step:",
    "report_entities": "d) What the step touched (services, packages, files, ports, HTTP answers):",
    "none": "(none)",
    "lines_in_store": "[… {n} lines in the store]",
    "folders_head": "[Earlier errors that touch the same things]",
    "folder": '[errors of step {n}: "{goal}"]',
    "loop_no_progress": "{n} calls in a row without anything new (service, package, file, port or HTTP answer)",
    "loop_same_error": "the same error {n} times ({sig})",
    "checklist_head": (
        "PROGRESS CHECKLIST (written by a script, not by the model; ✅ = the command exited 0 and the step's expected "
        "output was seen; ⬜ = pending or unchecked)"
    ),
    "checklist_omitted": "(… {n} earlier actions omitted)",
    "checklist_empty": "(no actions yet)",
    "checklist_unchecked": "unchecked",
    "checklist_missing": "still to see {marks}",
    "step": "step",
    "in_progress": " (in progress)",
    "do_not_repeat": "⛔ DO NOT REPEAT (failed):",
    "pinned": "📌 PINNED NOTICES (tool-output lines with warnings or restrictions; never pruned):",
    "blocked": "Not run: this exact command already failed with: {err}. Try a different approach.",
    "invalid_call": 'Invalid arguments: send {{"command": "..."}}.',
    "nudge": "If this step's goal is already met, call step_done. If not, run the next action.",
    "rescue": (
        "Your reasoning used the output budget without acting. Act now: call a tool (write long files in pieces; "
        "do not draft them in your reasoning)."
    ),
    "truncated": (
        "Your last command was cut at the length limit and was NOT run. Write files in chunks of at most 150 lines "
        "(several `cat >>` calls) and think less before writing."
    ),
    "invalid_plan": "That was not a valid plan ({err}). Reply with only the JSON object.",
    "replan": (
        "TASK:\n{task}\n\nCURRENT PLAN:\n{plan}\n\nThe executor is stuck at step {n}: {reason}.\n\n"
        "STEP REPORT (built by a script, verbatim):\n{report}\n\nReplan from step {n}: return only the steps that "
        "remain from that one on (the stuck one, rephrased, and the following ones), in the same JSON format."
    ),
}


def t(key: str, **kw) -> str:
    return TEXTS[key].format(**kw) if kw else TEXTS[key]
