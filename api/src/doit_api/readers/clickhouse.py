"""Which machines' checks are failing, read from the copy table of desk reports in ClickHouse.

Each desk's upkeep runs its checks on a timer and ships each result as a log
record: the check's key, `pass` or `fail`, a one-line summary, and the machine as
the resource's `host.name`. A materialized view copies those records into
`otel.desk_reports`, and the service's account is granted `SELECT` on that table
alone.

The lane is each machine's newest result for each check, over everything the
table keeps. A failure therefore stays on the lane until a later pass on the same
machine and check, however long the machine is silent in between. A machine
with a failing check is a row naming the check and its summary. A machine whose checks all pass is counted and not listed, so the
lane names only what needs a look.

The answer is a lane document, so the dashboard draws it before the dotfiles
adapter's builder is reached.

`doit next` reads the hours spent building with Claude from
`gold.hours_with_claude_by_day`, which the warehouse rewrites each hour. The
account is granted `SELECT` on that table alone, so no reader here reaches the
prompts' text the table was computed from. `doit fit` reads the same table's
`mean_hours` summed over each whole Monday week, through
`hours_with_claude_by_week`, so `doit next`'s field keeps its shape.

A goal on the hours with Claude in named repos reads
`gold.hours_with_claude_by_day_and_repo` through `hours_with_claude_in_repos`.
Those hours are the typed-session reading alone, split by repo, so they are no
share of `mean_hours`. The account is granted `SELECT` on that table too.
"""

from __future__ import annotations

import datetime as dt
import json
from zoneinfo import ZoneInfo

import httpx2

from doit import lanes
from doit.lanes import Lane
from doit.lanes import Row
from doit.lanes import Urgency
from doit.window import Bounds

from ..settings import USER_AGENT
from ..settings import ClickHouseSettings
from .apps import ReadFailed

TIMEOUT_SECONDS = 10.0

# The newest outcome and summary per machine and check. Times cross as integer
# milliseconds cast to text, because a DateTime64 in JSON carries no zone.
QUERY = """
SELECT
    ResourceAttributes['host.name'] AS machine,
    LogAttributes['fleet.check.key'] AS check_key,
    argMax(LogAttributes['fleet.check.outcome'], Timestamp) AS outcome,
    argMax(LogAttributes['fleet.check.summary'], Timestamp) AS summary,
    toString(toUnixTimestamp64Milli(max(Timestamp))) AS reported_ms
FROM otel.desk_reports
WHERE Kind = 'desk.check'
GROUP BY machine, check_key
ORDER BY machine, check_key
FORMAT JSONEachRow
"""


# The warehouse counts the table's days in this zone, so today is read in it too.
HOURS_ZONE = ZoneInfo('America/New_York')
HOURS_OVER_DAYS = 7

# Each day from `since`, with its three readings and their mean. A Date crosses
# as YYYY-MM-DD text. as_of crosses as integer milliseconds cast to text, as
# reported_ms does.
HOURS_QUERY = """
SELECT
    day,
    prompts_joined_60m_hours,
    desk_present_hours,
    typed_session_active_hours,
    mean_hours,
    toString(toUnixTimestamp64Milli(as_of)) AS as_of_ms
FROM gold.hours_with_claude_by_day
WHERE day >= {since:Date}
ORDER BY day
FORMAT JSONEachRow
"""
HOURS_READINGS = ('prompts_joined_60m_hours', 'desk_present_hours', 'typed_session_active_hours', 'mean_hours')


def rows_of(
    settings: ClickHouseSettings, query: str, read: str, client: httpx2.Client | None = None, params: dict[str, str] | None = None
) -> list[dict]:
    """The rows one query answers, each a dict, where `read` names the read in every refusal."""
    if settings.missing:
        raise ReadFailed(f'ClickHouse is not configured on the service: {settings.missing} unset')
    http = client or httpx2.Client(timeout=TIMEOUT_SECONDS)
    try:
        response = http.post(
            settings.url + '/',
            content=query.encode(),
            params=params or {},
            headers={'X-ClickHouse-User': settings.user, 'X-ClickHouse-Key': settings.password, 'User-Agent': USER_AGENT},
            timeout=TIMEOUT_SECONDS,
        )
    except httpx2.TimeoutException as error:
        raise ReadFailed(f'ClickHouse did not answer the {read} within {TIMEOUT_SECONDS:g}s', transient=True) from error
    except httpx2.HTTPError as error:
        raise ReadFailed(f'ClickHouse could not be reached for the {read}: {error}') from error
    if response.status_code >= 400:
        said = response.text.strip().splitlines()[0] if response.text.strip() else 'no message'
        raise ReadFailed(f'ClickHouse answered {response.status_code} to the {read}: {said}')
    try:
        return [json.loads(line) for line in response.text.splitlines() if line.strip()]
    except ValueError as error:
        raise ReadFailed(f'ClickHouse answered the {read} with lines that are not JSON') from error


def checks(settings: ClickHouseSettings, client: httpx2.Client | None = None) -> list[dict]:
    """Each machine's newest result per check, one dict per machine and check."""
    return rows_of(settings, QUERY, 'desk check read', client)


def hours_with_claude(settings: ClickHouseSettings, now: dt.datetime, client: httpx2.Client | None = None) -> dict:
    """The mean daily hours with Claude over the 7 days before today, and today's so far, with the days they came from.

    A day with no row had no hours, so it counts as 0 in the mean.
    schemas/hours-with-claude.schema.json describes the answer.
    """
    today = now.astimezone(HOURS_ZONE).date()
    since = today - dt.timedelta(days=HOURS_OVER_DAYS)
    rows = rows_of(settings, HOURS_QUERY, 'hours with Claude read', client, {'param_since': since.isoformat()})
    try:
        readings_of = {str(row['day']): {reading: float(row[reading]) for reading in HOURS_READINGS} for row in rows}
        built = max((int(row['as_of_ms']) for row in rows), default=None)
    except (KeyError, TypeError, ValueError) as error:
        raise ReadFailed(f'ClickHouse answered the hours with Claude read with a row that does not parse: {error!r}') from error
    before = [(today - dt.timedelta(days=back)).isoformat() for back in range(HOURS_OVER_DAYS, 0, -1)]
    shown = [*before, today.isoformat()]
    return {
        'today': today.isoformat(),
        'mean_hours_per_day_over_last_7_days': sum(readings_of[day]['mean_hours'] for day in before if day in readings_of)
        / HOURS_OVER_DAYS,
        'today_hours': readings_of[today.isoformat()]['mean_hours'] if today.isoformat() in readings_of else 0.0,
        'as_of': None if built is None else dt.datetime.fromtimestamp(built / 1000, dt.UTC).isoformat(),
        'days': [{'day': day, **readings_of[day]} for day in shown if day in readings_of],
    }


# Each day from `since` and before `until`, with its mean of the three readings.
WEEKS_QUERY = """
SELECT
    day,
    mean_hours,
    toString(toUnixTimestamp64Milli(as_of)) AS as_of_ms
FROM gold.hours_with_claude_by_day
WHERE day >= {since:Date} AND day < {until:Date}
ORDER BY day
FORMAT JSONEachRow
"""


def hours_with_claude_by_week(settings: ClickHouseSettings, now: dt.datetime, weeks: int, client: httpx2.Client | None = None) -> dict:
    """The hours with Claude in each of the ``weeks`` whole Monday weeks before this one, oldest first.

    A week's hours are the sum of its days' `mean_hours`.

    A day with no row inside a build that ran after the weeks ended had no hours,
    as `hours_with_claude` reads one, so it counts 0. The week holding today is
    left out, because it has not ended.

    Each build rewrites the whole table and stamps every row with its `as_of`.
    So a window with no row, or one last built before the window ended, is
    refused with `ReadFailed`, rather than read as weeks of 0 hours.
    """
    today = now.astimezone(HOURS_ZONE).date()
    until = today - dt.timedelta(days=today.weekday())
    since = until - dt.timedelta(weeks=weeks)
    params = {'param_since': since.isoformat(), 'param_until': until.isoformat()}
    rows = rows_of(settings, WEEKS_QUERY, 'hours with Claude by week read', client, params)
    try:
        days = {dt.date.fromisoformat(str(row['day'])): float(row['mean_hours']) for row in rows}
        built = max((int(row['as_of_ms']) for row in rows), default=None)
    except (KeyError, TypeError, ValueError) as error:
        raise ReadFailed(f'ClickHouse answered the hours with Claude by week read with a row that does not parse: {error!r}') from error
    table = 'gold.hours_with_claude_by_day'
    if built is None:
        raise ReadFailed(f'{table} holds no row from {since:%a %d %b} to {until:%a %d %b}, so it was never built over those weeks')
    built_at = dt.datetime.fromtimestamp(built / 1000, dt.UTC)
    if built_at < dt.datetime.combine(until, dt.time(), HOURS_ZONE):
        shown = built_at.astimezone(HOURS_ZONE)
        raise ReadFailed(
            f'{table} was last built {shown:%a %d %b %H:%M %Z}, before its weeks ended on {until:%a %d %b}, so they would read short'
        )
    starts = [since + dt.timedelta(weeks=index) for index in range(weeks)]
    return {
        'weeks': [
            {
                'starts_on': start.isoformat(),
                'hours': sum(hours for day, hours in days.items() if start <= day < start + dt.timedelta(weeks=1)),
                'days': sum(1 for day in days if start <= day < start + dt.timedelta(weeks=1)),
            }
            for start in starts
        ],
        'as_of': None if built is None else dt.datetime.fromtimestamp(built / 1000, dt.UTC).isoformat(),
    }


# Each named repo's hours on each day from `since` and before `until`, beside the
# table's newest build and its row count, which an empty answer cannot carry.
# Each row is one day and repo, so the day's hours over several repos are summed here.
REPOS_QUERY = """
SELECT
    count() AS table_rows,
    toString(toUnixTimestamp64Milli(max(as_of))) AS as_of_ms,
    arraySort(groupArrayIf(
        (toString(day), typed_session_active_hours),
        has({repos:Array(String)}, repo) AND day >= {since:Date} AND day < {until:Date}
    )) AS days
FROM gold.hours_with_claude_by_day_and_repo
FORMAT JSONEachRow
"""
REPOS_TABLE = 'gold.hours_with_claude_by_day_and_repo'
# The warehouse rebuilds the table each hour, so a build further behind than this has stopped,
# and the hours since it would read as none.
REPOS_BUILD_STALE_AFTER = dt.timedelta(hours=3)


def hours_with_claude_in_repos(
    settings: ClickHouseSettings, repos: list[str], bounds: Bounds, now: dt.datetime, client: httpx2.Client | None = None
) -> list[dict]:
    """The typed-session hours with Claude in ``repos`` on each day that ``bounds`` touches, as `{'day', 'hours'}` rows.

    A day with no row had no hours in those repos. The table's days are New
    York's, and each is read as the service's own day, as `measures.counted`
    dates a plain day. The deployment runs the service in the person's zone.
    Each build rewrites the whole table, so a table with no row, or one last
    built further behind the read than a stopped build, is refused with
    `ReadFailed`, rather than read as hours that were never counted.
    """
    since = bounds.start.astimezone().date()
    until = (bounds.stop - dt.timedelta(microseconds=1)).astimezone().date() + dt.timedelta(days=1)
    params = {
        'param_repos': '[' + ','.join(f"'{repo}'" for repo in repos) + ']',
        'param_since': since.isoformat(),
        'param_until': until.isoformat(),
    }
    rows = rows_of(settings, REPOS_QUERY, 'hours with Claude by repo read', client, params)
    try:
        (answer,) = rows
        built = int(answer['as_of_ms']) if int(answer['table_rows']) > 0 else None
        hours: dict[str, float] = {}
        for day, each in answer['days']:
            key = dt.date.fromisoformat(str(day)).isoformat()
            hours[key] = hours.get(key, 0.0) + float(each)
    except (KeyError, TypeError, ValueError) as error:
        raise ReadFailed(f'ClickHouse answered the hours with Claude by repo read with a row that does not parse: {error!r}') from error
    if built is None:
        raise ReadFailed(f'{REPOS_TABLE} holds no row, so it was never built')
    built_at = dt.datetime.fromtimestamp(built / 1000, dt.UTC)
    if built_at < min(bounds.stop, now - REPOS_BUILD_STALE_AFTER):
        shown = built_at.astimezone(HOURS_ZONE)
        raise ReadFailed(f'{REPOS_TABLE} was last built {shown:%a %d %b %H:%M %Z}, so the hours since would read short')
    return [{'day': day, 'hours': hours[day]} for day in sorted(hours)]


def reported_ago(reported_ms: str, now: dt.datetime) -> str:
    try:
        reported = dt.datetime.fromtimestamp(int(reported_ms) / 1000, dt.UTC)
    except (TypeError, ValueError):
        return ''
    hours = max(int((now - reported).total_seconds() // 3600), 0)
    return f'{hours}h ago' if hours < 48 else f'{hours // 24}d ago'


def desk_checks_lane(rows: list[dict], now: dt.datetime) -> Lane:
    """The lane: one row per failing check, grouped by machine."""
    machines = sorted({row.get('machine', '') for row in rows if row.get('machine')})
    failing = [row for row in rows if row.get('machine') and row.get('outcome') != 'pass']
    broken = sorted({row['machine'] for row in failing})
    return Lane(
        name='dotfiles',
        title='DOTFILES',
        meta=f'{len(machines)} machine(s) reporting' if not broken else f'{len(broken)} of {len(machines)} need a look',
        rows=[
            Row(
                row['machine'],
                f'{row.get("check_key", "")}: {row.get("summary") or row.get("outcome", "")}',
                reported_ago(row.get('reported_ms', ''), now),
                Urgency.DUE,
            )
            for row in failing
        ],
        total=len(failing),
        hints=['dotfiles check'] if broken else [f'{len(machines)} machine(s) clean'],
    )


def desk_checks_document(settings: ClickHouseSettings, now: dt.datetime, client: httpx2.Client | None = None) -> dict:
    return lanes.to_document([desk_checks_lane(checks(settings, client), now)], now)
