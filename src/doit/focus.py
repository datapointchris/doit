"""The focus: where attention should go for a while, in the person's words, until a last day.

A focus follows slate's. It is a statement, the last day it holds, and an
emphasis on some pursuits. One is in force at a time, and setting one ends the
one before it. Every focus stays in the store, so the list and the forecast can
read past ones.

**An emphasis is a multiplier on a row's score, 1 where the focus names
nothing.** It orders the owed rows and moves no pace and no balance. A pursuit
wanted out of the order is paused, so an emphasis is above zero.

A focus holds through its `until` day in the service's zone, and lapses the day
after with nothing written. Ending one early writes when and why.

Nothing here reads a store or a clock. The service hands each function the
focus it read and the day it means.
"""

import datetime as dt
import math
from collections.abc import Collection
from collections.abc import Mapping
from dataclasses import dataclass
from dataclasses import field

# How a focus stands on a day.
IN_FORCE = 'in force'
LAPSED = 'lapsed'
ENDED = 'ended'

# Written as the end reason when a set ends the focus in force.
REPLACED = 'replaced'

SET_USAGE = 'doit focus set --statement <text> --until <YYYY-MM-DD> [--emphasis <pursuit>=<factor>]...'

# The shape of `GET /focus`, which schemas/focus-standing.schema.json describes.
STANDING_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class Focus:
    """One focus as the store keeps it."""

    focus_id: str
    statement: str
    until: dt.date
    emphasis: dict[str, float] = field(default_factory=dict)
    set_by: str = ''
    set_at: str = ''
    ended_at: str | None = None
    end_reason: str | None = None


def standing(focus: Focus, day: dt.date) -> str:
    """Whether ``focus`` is in force on ``day``, lapsed past its last day, or ended by a person or a later set."""
    if focus.ended_at is not None:
        return ENDED
    if day > focus.until:
        return LAPSED
    return IN_FORCE


def holds_on(focus: Focus | None, day: dt.date) -> bool:
    """Whether ``focus`` is in force on ``day``."""
    return focus is not None and standing(focus, day) == IN_FORCE


def emphasis_on(focus: Focus | None, day: dt.date) -> dict[str, float]:
    """Each pursuit's emphasis on ``day``, for the pursuits the focus names. Empty where none holds, so every emphasis is 1."""
    return dict(focus.emphasis) if focus is not None and holds_on(focus, day) else {}


def checked_until(text: str, today: dt.date) -> dt.date:
    """The last day a new focus holds, refused where it is not a date or has already passed."""
    try:
        until = dt.date.fromisoformat(text)
    except ValueError:
        raise ValueError(f'until={text!r} is not a date (YYYY-MM-DD), the last day the focus holds') from None
    if until < today:
        raise ValueError(f'until={text} has passed, so the focus would hold on no day')
    return until


def checked_emphasis(emphasis: Mapping[str, object], pursuits: Collection[str]) -> dict[str, float]:
    """Each named pursuit's emphasis, refused where a name is no pursuit in the register or a factor is not above 0."""
    checked = {}
    for name, factor in emphasis.items():
        if name not in pursuits:
            raise ValueError(f'emphasis {name}: not a pursuit in the register; `doit pursuits list` names them')
        if not isinstance(factor, int | float) or isinstance(factor, bool) or not math.isfinite(factor) or factor <= 0:
            raise ValueError(f'emphasis {name}={factor}: a factor is a number above 0; a pursuit wanted out of the order is paused')
        checked[name] = float(factor)
    return checked


def to_dict(focus: Focus, day: dt.date) -> dict:
    """A focus as the service answers it, with how it stands on ``day``."""
    return {
        'focus_id': focus.focus_id,
        'statement': focus.statement,
        'until': focus.until.isoformat(),
        'emphasis': focus.emphasis,
        'set_by': focus.set_by,
        'set_at': focus.set_at,
        'ended_at': focus.ended_at,
        'end_reason': focus.end_reason,
        'standing': standing(focus, day),
    }
