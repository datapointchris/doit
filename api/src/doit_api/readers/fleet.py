"""What the service reads from fleet: inbox rows waiting on the person, quiz answers and skill runs.

The service's client holds `fleet.inbox.counts.read`, which reaches fleet's
status counts alone. Every inbox row that waits on a person counts, which is
fleet's `waits_on_person`. fleet decides that set, so doit never lists the
statuses that wait on a person.

It also holds `fleet.quiz-answers.read` and `fleet.warehouse.skill-runs.read`,
which a heading's items read as evidence. Each reaches one route alone. Each
answer is refused where it lacks the fields that say whose it is or when each
row happened. So a fleet that ignored the query reads as a failed read rather
than as nothing done.
"""

from __future__ import annotations

from collections.abc import Callable

from .apps import App
from .apps import ReadFailed

# The filter that asks fleet to summarize the rows waiting on a person.
ROWS_WAITING_ON_PERSON = 'waits-on-person'


def inbox_pile(fleet: App) -> list[object]:
    """`GET /inbox/status-counts?rows=waits-on-person`: when each row waiting on the person began to wait.

    fleet's query decoder skips a key it does not know. So a fleet released
    before the filter answers `rows: []`, which would read as a pile under its
    limit. The answer is refused where its rows do not number `waits_on_person`,
    and where a row carries no `waiting_since`.
    """
    counts = fleet.get('/inbox/status-counts', {'rows': ROWS_WAITING_ON_PERSON})
    if not isinstance(counts, dict) or not isinstance(counts.get('rows'), list) or not isinstance(counts.get('waits_on_person'), int):
        raise ReadFailed('fleet answered its status counts with no rows list or no waits_on_person count')
    rows = counts['rows']
    if len(rows) != counts['waits_on_person']:
        raise ReadFailed(
            f'fleet answered {len(rows)} rows for {counts["waits_on_person"]} waiting on the person, so it ignored rows=waits-on-person'
        )
    waiting = [row.get('waiting_since') for row in rows if isinstance(row, dict)]
    if len(waiting) != len(rows) or not all(waiting):
        raise ReadFailed('fleet answered a row waiting on the person with no waiting_since')
    return waiting


def quiz_answers_checked(query: dict, answer: object) -> None:
    """`GET /quiz/answers/`: refused where it names no person, or an answer carries no `answered_at`.

    fleet answers a service holding `fleet.quiz-answers.read` for its declared
    person, and the query names none.
    """
    if not isinstance(answer, dict) or not answer.get('person') or not isinstance(answer.get('answers'), list):
        raise ReadFailed('fleet answered the quiz answers with no person or no answers list')
    if not all(isinstance(row, dict) and row.get('answered_at') for row in answer['answers']):
        raise ReadFailed('fleet answered a quiz answer with no answered_at')


def skill_runs_checked(query: dict, answer: object) -> None:
    """`GET /warehouse/skill-runs?every_run=true`: refused where it holds no `runs` list, or a run is not one the query asked.

    A fleet released before `every_run` answers only its rows by starter, so a
    missing `runs` says the query was ignored rather than that nothing ran.
    """
    if not isinstance(answer, dict) or not isinstance(answer.get('runs'), list):
        raise ReadFailed('fleet answered the skill runs with no runs list, so it ignored every_run')
    for run in answer['runs']:
        if not isinstance(run, dict) or not run.get('started_at') or not run.get('line_uuid'):
            raise ReadFailed('fleet answered a skill run with no started_at or line_uuid')
        for field in ('skill', 'started_by'):
            if query.get(field) and run.get(field) != query[field]:
                raise ReadFailed(f'fleet answered a run of {field} {run.get(field)} to a read of {query[field]}, so it ignored {field}')


# The check of each fleet read a pursuit's or a heading item's evidence may declare, by its path.
EVIDENCE_CHECKS: dict[str, Callable[[dict, object], None]] = {
    '/quiz/answers/': quiz_answers_checked,
    '/warehouse/skill-runs': skill_runs_checked,
}
