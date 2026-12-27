"""What the service reads from producer: the steps of its plan, each with the time it was checked.

producer answers `GET /plan` as `{version, lines}`. Each line is `{id, horizon,
heading, text, is_step, done_at, created_at}`. A line with `is_step` false is a
horizon's own sentence and has no box. `done_at` is set when a step was checked
and left out while it is not.
"""

from __future__ import annotations

from .apps import App
from .apps import ReadFailed


def plan_steps(producer: App) -> list[dict]:
    """Every step of producer's plan, checked or not, in the plan's order."""
    answer = producer.get('/plan')
    lines = answer.get('lines') if isinstance(answer, dict) else None
    if not isinstance(lines, list):
        raise ReadFailed(f'producer answered GET /plan with {type(answer).__name__} where a plan with its `lines` was expected')
    return [line for line in lines if isinstance(line, dict) and line.get('is_step') is True]
