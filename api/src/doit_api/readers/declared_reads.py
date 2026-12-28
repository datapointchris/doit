"""The reads the documents declare, made over HTTP: each source's answer, and each pursuit's `resolve` and `evidence`.

A source names an adapter, and its name selects an HTTP read here and the builder
that draws the lane from what the read returns. A source declaring a bare
`command` names a program, and is answered with a refusal that says so.

A pursuit's `resolve` and `evidence` declare an app, a path under its API and a
query, which this module asks:

    resolve:
      app: life
      path: /tasks
      query: {limit: 3}

The register's validator refuses any other shape, so a read reaching here is one
the service can make.

A pile names an adapter, and its name selects a read in `pile_reads`, which
answers when each waiting row began to wait.

Every failed read is logged at error as `source_failed`, naming the source and
the reason, and the reason is what the lane or the row shows.
"""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import httpx2

from doit import evidence as evidence_reads
from doit import measures
from doit import piles
from doit import pursuits
from doit.sources import Failure
from doit.sources import Result
from doit.sources import Source
from doit.window import Bounds

from ..settings import ClickHouseSettings
from . import clickhouse
from . import content_library
from . import fleet
from . import ingestion
from . import learning
from . import life
from . import meso
from . import nomad
from . import producer
from . import projects
from . import slate
from .apps import App
from .apps import ReadFailed
from .github import GitHub

log = logging.getLogger(__name__)


def source_failed(source: str, adapter: str | None, reason: str, *, exc_info: bool = False) -> None:
    """The one line an alert is filed on: a read the service could not make, with the source's name."""
    log.error('source_failed', extra={'source': source, 'adapter': adapter, 'reason': reason}, exc_info=exc_info)


class Gone(ReadFailed):
    """The app answered that it holds nothing the read names, so the same read finds nothing later either."""


class Readers:
    """Every app the service reads, and the read each declared source and pursuit selects."""

    def __init__(
        self,
        apps: dict[str, App],
        github: GitHub,
        clickhouse_settings: ClickHouseSettings,
        clickhouse_client: httpx2.Client | None = None,
    ) -> None:
        self.apps = apps
        self.github = github
        self.clickhouse_settings = clickhouse_settings
        self.clickhouse_client = clickhouse_client
        self.adapter_reads: dict[str, Callable[[Bounds, dt.datetime], tuple[object, str]]] = {
            'life': lambda bounds, now: (life.overview(self.app('life')), ''),
            'learning': lambda bounds, now: (learning.overview(self.app('learning')), ''),
            'meso': lambda bounds, now: (meso.cycles(self.app('meso')), ''),
            'meso-feedback': lambda bounds, now: (meso.open_feedback(self.app('meso')), ''),
            'nomad': lambda bounds, now: (nomad.overview(self.app('nomad')), ''),
            'projects': lambda bounds, now: (projects.focus(self.app('projects')), ''),
            'ingestion-review': lambda bounds, now: (ingestion.review(self.app('ingestion')), ''),
            'content-library-articles': lambda bounds, now: (content_library.articles(self.app('content-library'), now), ''),
            'content-library-articles-read': lambda bounds, now: (content_library.read_in(self.app('content-library'), bounds), ''),
            'prs': lambda bounds, now: self.github.open_pull_requests(now),
            'dotfiles': lambda bounds, now: (clickhouse.desk_checks_document(self.clickhouse_settings, now, self.clickhouse_client), ''),
            'learning-completed': lambda bounds, now: learning.completed(self.app('learning'), bounds),
            'meso-review': lambda bounds, now: (meso.review(self.app('meso'), bounds), ''),
            **{adapter: self.completions('life', read) for adapter, read in life.COMPLETIONS.items()},
            **{adapter: self.completions('projects', read) for adapter, read in projects.COMPLETIONS.items()},
            **{adapter: self.completions('slate', read) for adapter, read in slate.COMPLETIONS.items()},
        }
        # The read a goal's count makes, for each adapter whose lane read stops at what its lane shows.
        self.counted_reads: dict[str, Callable[[Bounds, dt.datetime], tuple[object, str]]] = {
            'learning-completed': lambda bounds, now: learning.completed(self.app('learning'), bounds, learning.COUNTED_LIMIT),
        }
        # One read per adapter in `piles.ADAPTERS`, each answering when every waiting row began to wait.
        self.pile_reads: dict[str, Callable[[], list[object]]] = {
            piles.FLEET_INBOX: lambda: fleet.inbox_pile(self.app('fleet')),
            piles.INGESTION_REVIEW: lambda: ingestion.review_pile(self.app('ingestion')),
        }
        # One read per whole set that `measures.MEASURES` declares, keyed by its read's name, each answering everything its app holds of it.
        self.whole_set_reads: dict[str, Callable[[str | None], object]] = {
            'life-owned-books': lambda measure_of: life.owned_books(self.app('life')),
            'learning-tracks': lambda measure_of: learning.overview(self.app('learning')),
            'producer-plan': lambda measure_of: producer.plan_steps(self.app('producer')),
            'slate-pursuit-records': lambda measure_of: slate.pursuit_records(self.app('slate'), str(measure_of)),
        }
        # One read per measure in `measures.MEASURES` that names a read of its own, each answering one row per day.
        self.measure_reads: dict[str, Callable[[str | None, Bounds, dt.datetime], object]] = {
            'hours-with-claude-in-repos': lambda measure_of, bounds, now: clickhouse.hours_with_claude_in_repos(
                self.clickhouse_settings,
                measures.repos_of(measures.HOURS_IN_REPOS, str(measure_of)),
                bounds,
                now,
                self.clickhouse_client,
            ),
        }

    def whole_set(self, read: str, measure_of: str | None) -> object:
        """Everything the whole set's app holds of it, done or not, as `doit.long_run.held` reads it."""
        return self.whole_set_reads[read](measure_of)

    def hours_with_claude(self, now: dt.datetime) -> dict:
        """The hours spent building with Claude, as the warehouse's last hourly build counted them."""
        return clickhouse.hours_with_claude(self.clickhouse_settings, now, self.clickhouse_client)

    def hours_with_claude_by_week(self, now: dt.datetime, weeks: int) -> dict:
        """The hours with Claude in each of the whole Monday weeks before this one, as the warehouse's last hourly build counted them."""
        return clickhouse.hours_with_claude_by_week(self.clickhouse_settings, now, weeks, self.clickhouse_client)

    def habits(self) -> object:
        """Every current habit in life, each with its minutes a day where life holds them."""
        return life.habits(self.app('life'))

    def completions_rows(self, adapter: str, bounds: Bounds, now: dt.datetime) -> object:
        """The rows a completions adapter answers over ``bounds``, refused where the app says it cut the list short.

        A goal counts every row, so a list cut short would count less than was
        done. An adapter in ``counted_reads`` asks for more rows than its lane shows.
        """
        payload, said = (self.counted_reads.get(adapter) or self.adapter_reads[adapter])(bounds, now)
        if said:
            raise ReadFailed(f'{adapter} cut its list short, so it cannot be counted: {said}')
        return payload

    def habit(self, habit_id: str) -> object:
        """One habit in life, refused with `Gone` naming it where life holds no such habit."""
        try:
            return life.habit(self.app('life'), habit_id)
        except ReadFailed as error:
            if error.status == 404:
                raise Gone(f'habit {habit_id} is gone from life, so its completions cannot be counted') from error
            raise

    def completions(self, app: str, read: Callable[[App, Bounds], object]) -> Callable[[Bounds, dt.datetime], tuple[object, str]]:
        return lambda bounds, now: (read(self.app(app), bounds), '')

    def app(self, name: str) -> App:
        if name not in self.apps:
            raise ReadFailed(f'the service reads no app named {name}; it reads {", ".join(sorted(self.apps))}')
        return self.apps[name]

    def result(self, source: Source, bounds: Bounds, now: dt.datetime) -> Result:
        """One source's answer, as the adapter that draws its lanes reads it."""
        try:
            if not source.adapter:
                raise ReadFailed(f'{source.id} runs `{" ".join(source.command)}`, and the service reads apps over HTTP only')
            read = self.adapter_reads.get(source.adapter)
            if read is None:
                raise ReadFailed(f'the service has no HTTP read for the {source.adapter} adapter')
            payload, said = read(bounds, now)
        except ReadFailed as error:
            source_failed(source.id, source.adapter, error.reason)
            return Result(source=source.id, stderr=error.reason, failure=Failure.FAILED, bounds=bounds)
        except Exception as error:
            # A reader's own fault costs its lane, never the view the other lanes are in.
            reason = f'the {source.adapter} read failed: {type(error).__name__}: {error}'
            source_failed(source.id, source.adapter, reason, exc_info=True)
            return Result(source=source.id, stderr=reason, failure=Failure.FAILED, bounds=bounds)
        return Result(source=source.id, payload=payload, exit_code=0, stderr=said, bounds=bounds)

    def results(self, sources: list[Source], bounds: Bounds, now: dt.datetime) -> dict[str, Result]:
        """Every source asked at once, keyed by id."""
        if not sources:
            return {}
        with ThreadPoolExecutor(max_workers=len(sources)) as pool:
            return {result.source: result for result in pool.map(lambda source: self.result(source, bounds, now), sources)}

    def declared(self, declaration: dict) -> object:
        return self.app(str(declaration['app'])).get(str(declaration['path']), declaration.get('query') or {})

    def resolve(self, name: str, config: dict) -> dict | None:
        """What a pursuit means right now, read from its app."""
        if not config.get('resolve'):
            return None
        backend = str(config['resolve']['app'])
        try:
            if not config.get('label'):
                raise ReadFailed('resolve over HTTP reads JSON, so it needs a label field')
            document = self.declared(config['resolve'])
        except ReadFailed as error:
            log.error('source_failed', extra={'source': f'{name}.resolve', 'reason': error.reason})
            return {'pursuit': name, 'error': error.reason, 'backend': backend}
        return pursuits.choices_from(name, config, document, backend)

    def resolve_all(self, names: list[str], register: dict) -> dict[str, dict]:
        wanted = [name for name in names if register.get(name, {}).get('resolve')]
        if not wanted:
            return {}
        with ThreadPoolExecutor(max_workers=len(wanted)) as pool:
            found = pool.map(lambda name: self.resolve(name, register[name]), wanted)
        return {name: entry for name, entry in zip(wanted, found, strict=True) if entry}

    def pile(self, name: str, config: dict, now: dt.datetime) -> tuple[str, dict]:
        """A pile's newest reading, as the entry `evidence.refreshed` caches, or why it could not be read."""
        adapter = str(config['adapter'])
        try:
            read = self.pile_reads.get(adapter)
            if read is None:
                raise ReadFailed(f'the service has no read for the {adapter} pile adapter')
            try:
                waiting = piles.parsed(read())
            except ValueError as error:
                raise ReadFailed(str(error)) from error
        except ReadFailed as error:
            source_failed(f'pile:{name}', adapter, error.reason)
            return name, {'checked_at': now.isoformat(), 'error': error.reason}
        except Exception as error:
            # A reader's own fault costs its pile's reading, never the view it is in.
            reason = f'the {adapter} read failed: {type(error).__name__}: {error}'
            source_failed(f'pile:{name}', adapter, reason, exc_info=True)
            return name, {'checked_at': now.isoformat(), 'error': reason}
        return name, piles.reading(waiting, now)

    def evidence(self, name: str, config: dict, now: dt.datetime) -> tuple[str, dict]:
        """When a pursuit or a heading's item last happened, by its app, as the entry `evidence.refreshed` caches.

        A fleet read is checked for the fields that say whose it is and when each
        row happened, so an answer that ignored the query fails the read.
        """
        read = config['evidence']
        try:
            document = self.declared(read)
            check = fleet.EVIDENCE_CHECKS.get(str(read['path'])) if read['app'] == 'fleet' else None
            if check is not None:
                check(read.get('query') or {}, document)
        except ReadFailed as error:
            log.error('source_failed', extra={'source': f'{name}.evidence', 'reason': error.reason})
            return name, {'checked_at': now.isoformat(), 'error': error.reason}
        return name, evidence_reads.answer_from(document, config, now)
