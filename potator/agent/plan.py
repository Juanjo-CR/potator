"""The planner's plan: a list of steps, parsed and validated from its JSON reply."""

from __future__ import annotations

import json
from dataclasses import dataclass, field


class PlanError(ValueError):
    """The planner's reply is not a valid plan; the message says what is wrong."""


@dataclass
class Step:
    goal: str
    requires: list[str] = field(default_factory=list)  # facts from earlier steps it needs, shown to the executor
    guidelines: list[str] = field(default_factory=list)  # likely errors to avoid
    expected: list[str] = field(default_factory=list)  # literal marks its verification output should contain


Plan = list[Step]


def _strings(step: dict, key: str, i: int) -> list[str]:
    value = step.get(key, [])
    if not (isinstance(value, list) and all(isinstance(x, str) for x in value)):
        raise PlanError(f"step {i}: '{key}' must be a list of strings")
    return [x.strip() for x in value if x.strip()]


def parse_plan(text: str, min_steps: int = 1, max_steps: int = 14) -> Plan:
    """The outermost JSON object of `text` as a plan: {"steps": [{goal, requires?, guidelines?, expected?}, ...]}."""
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b <= a:
        raise PlanError("no JSON object in the planner reply")
    try:
        data = json.loads(text[a : b + 1])
    except ValueError as e:
        raise PlanError(f"invalid JSON: {e}") from e
    steps = data.get("steps") if isinstance(data, dict) else None
    if not isinstance(steps, list) or not min_steps <= len(steps) <= max_steps:
        raise PlanError(f"'steps' must be a list of {min_steps}-{max_steps} steps")
    plan = []
    for i, s in enumerate(steps, 1):
        if not isinstance(s, dict) or not isinstance(s.get("goal"), str) or not s["goal"].strip():
            raise PlanError(f"step {i}: missing 'goal'")
        plan.append(Step(s["goal"].strip(), *(_strings(s, k, i) for k in ("requires", "guidelines", "expected"))))
    return plan
