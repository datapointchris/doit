"""The HTTP surface: routes, and which caller each one admits.

Every route parses its request, calls a view or a write, and returns what that
returned. Nothing here computes a view, reads an app or opens the store itself.

`/health`, `/ready` and the RFC 9728 metadata answer anyone. Everything under
`/api/v1` answers a person's login. Its routes read or write one person's
register and journal, and its OpenAPI document describes them. A write records
the caller as `recorded_by`, beside the machine and actor the client names.

A login is a desk's bearer token, or the page's browser session. Where the
service is handed a `Connecting`, pybrowserlogin's login, callback and logout
routes answer anyone under `/api/auth`, and `/api/v1` takes either. A request
carrying a bearer token is judged on the token alone, so a bad token beside a
good cookie is refused. A session names its person by `preferred_username`, as
a token does, so a write records the same login from either.

`create_app` takes every collaborator as an argument. Production passes the ones
`main` builds from the environment. A test passes a temporary store, stand-in
apps and a verifier that knows one token, and exercises the whole surface with
no network.
"""

import json
import logging
import threading
import uuid
from contextlib import asynccontextmanager
from importlib.metadata import version
from typing import Annotated
from typing import Any
from typing import Literal

from fastapi import APIRouter
from fastapi import Depends
from fastapi import FastAPI
from fastapi import Query
from fastapi import Response
from fastapi.routing import APIRoute
from pyapiauth import PERSON
from pyapiauth import Caller
from pyapiauth.fastapi_dependencies import person_dependency
from pyapiauth.fastapi_token_or_session import token_or_session
from pybrowserlogin import Connecting
from pybrowserlogin.fastapi_routes import router as browser_login_routes
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from doit import desk_panel
from doit import forecast
from doit import journal
from doit import sources
from doit import tracked_week
from doit.desk_nudge import Answer

from . import documents
from .computed_views import KINDS
from .computed_views import Views
from .computed_views import instant
from .errors import NotFound
from .errors import PreconditionRequired
from .errors import install_error_handlers
from .forecasting import ForecastLoop
from .settings import Settings
from .store import RECORD_TABLES
from .store import VERSIONED
from .store import Store
from .warehouse_relay import WarehouseRelay

log = logging.getLogger(__name__)

# Where RFC 9728 puts the metadata of an API served at the root of its host.
PROTECTED_RESOURCE_PATH = '/.well-known/oauth-protected-resource'


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', populate_by_name=True)


class Written(Strict):
    """Who a journal write is from: the machine and the actor the client names."""

    machine: str | None = Field(None, description='The machine the write was made on. The service names itself when omitted.')
    actor: str | None = Field(None, description='Who or what made the write. The caller when omitted.')


class DocumentBody(Strict):
    text: str = Field(description='The whole document as YAML, comments included.')
    version: str | None = Field(
        None,
        description=(
            'The version the edit loaded: the `version` that GET of the document answered, or that its template '
            'answered where none is saved yet. A save on a version another save has moved past is refused with 409, '
            'and one naming none with 428.'
        ),
    )


class RecordSettings(Strict):
    settings: dict[str, Any] = Field(
        description=(
            "The record's fields, each as schemas/pursuit-records.schema.json, pile-records.schema.json or "
            'cycle-records.schema.json describes it. The record holds exactly these, so a field left out is cleared.'
        )
    )


class RecordCreate(RecordSettings):
    """A pursuit, pile or cycle to add at the end of its block."""

    name: str = Field(min_length=1, description='The name it is kept by, which a log, a skip and a focus name it by.')


class RecordSet(RecordSettings):
    """A record's settings, replaced whole."""

    version: str | None = Field(
        None,
        description=(
            "The version the write loaded: the record's `version` in the read of its kind. A set on a version another "
            'write has moved past is refused with 409, and one naming none with 428.'
        ),
    )


class Keyed(Written):
    """A journal write the client can send again: one id names it however many times it arrives."""

    id: uuid.UUID | None = Field(None, description='A UUIDv7 the client makes once per write. A write sent again with it is stored once.')


class DoneBody(Keyed):
    pursuit: str = Field(description='A pursuit name, or a prefix only one name starts with.')
    note: str | None = None
    duration_minutes: int | None = Field(
        None, gt=0, description='Required for a pursuit measured in minutes, refused for one counted in completions.'
    )
    occurred_at: str | None = Field(None, description='When it happened, ISO 8601 with an offset. Now when omitted.')
    ago: str | None = Field(None, description='When it happened, as a span back from now such as 90m or 2d. Refused beside occurred_at.')
    item: dict[str, Any] | None = Field(None, description='The resolved choice the entry is about, where the entry names one.')
    downstream: dict[str, Any] | None = Field(None, description="What the pursuit's on_log command did on the desk.")
    check: bool = Field(
        False,
        description=(
            'Write nothing: match the pursuit, refuse minutes that do not fit it, and answer the instant the log '
            'records, the choice it is about and its on_log, which a desk runs before it sends the log.'
        ),
    )
    item_id: str | None = Field(
        None, description='With check, the id of the choice the log names. Refused where no current choice carries it.'
    )


class SkipBody(Keyed):
    pursuit: str
    span: str | None = Field(
        None, alias='for', description='How long to pass, in days or weeks such as 3d or 2w. One interval when omitted.'
    )


class ResumeBody(Written):
    pursuit: str | None = Field(None, description='The pursuit to bring back. Every skipped one when omitted.')


class ResetBody(Written):
    pursuits: list[str] | None = Field(None, description='The pursuits to reset. Every one when omitted.')


class CompletionBody(Strict):
    day: str | None = Field(None, description='The day it was done, YYYY-MM-DD. Today when omitted.')


class DeskNudgeAnswerBody(Strict):
    """One answer to one desk nudge. Sent again with the same nudge and answer, it is stored once.

    A nudge holds one timing answer: good_timing, too_soon or too_late. Another
    one replaces it, and the reply's `replaced` names what it replaced, which the
    store keeps in history. bothered replaces nothing.
    """

    nudge_id: uuid.UUID = Field(
        description="The firing's UUIDv7, minted by the desk when the nudge fired, or when a person called it early."
    )
    answer: Answer
    fired_at: str = Field(description='When the nudge fired, ISO 8601 with an offset.')
    answered_at: str | None = Field(None, description='When the answer was picked, ISO 8601 with an offset. Now when omitted.')
    machine: str | None = Field(None, description='The desk that showed the nudge. The service names itself when omitted.')


class IngestionDecisionBody(Strict):
    """A person's decision on an item in ingestion, which the service passes on as theirs."""

    key: str = Field(
        min_length=1, description="The item's key, as the ingestion-review lane prints it. It is passed to ingestion unchanged."
    )
    cause: str | None = Field(None, description='What decided it, such as the subreddit or the title, in the words ingestion reads.')
    note: str | None = Field(None, description='A note ingestion records with the decision.')


class IngestionPlacementBody(IngestionDecisionBody):
    destination: str = Field(min_length=1, description='A destination that the set in force in ingestion declares.')


class FocusBody(Strict):
    """A focus to set from now. It ends the one in force, and a set naming what that one already holds writes nothing."""

    statement: str = Field(min_length=1, description='Where attention should go for a while, in your words.')
    until: str = Field(description="The last day the focus holds, YYYY-MM-DD, in the service's zone.")
    emphasis: dict[str, float] = Field(
        default_factory=dict,
        description='Each pursuit the focus names, and the multiplier on its score, above 0. Every emphasis it does not name is 1.',
    )


class FocusEndBody(Strict):
    reason: str = Field(min_length=1, description='Why the focus ends before its last day.')


class ForecastBody(Strict):
    budget_minutes: int | None = Field(None, gt=0, description="Minutes a day to spend. The tracked week's budget when omitted.")


class TrackedWeekBody(Strict):
    """The whole tracked week, as a set replaces it. A field left out states nothing."""

    hours: float | None = Field(
        None, description=f'Every hour a week you track, above 0 and at most {tracked_week.HOURS_IN_A_WEEK}. Null states none.'
    )
    taken: dict[str, float] = Field(
        default_factory=dict, description='The hours a week that carry no goal, by a name of your own, such as {"job": 10}.'
    )
    habits_inside: dict[str, str] = Field(
        default_factory=dict,
        description='Each life habit, by its id, whose time a pursuit\'s own logs already hold, such as {"7": "exercise"}.',
    )
    budget_minutes: int | None = Field(
        None,
        description=(
            f'The minutes a day the forecast takes as free, from 1 to {tracked_week.MINUTES_IN_A_DAY}. '
            f'Null takes the default of {forecast.DEFAULT_BUDGET_MINUTES}.'
        ),
    )
    version: str | None = Field(
        None,
        description=(
            'The version the set loaded: the `version` that GET of the tracked week answered. A set on a version another '
            'set has moved past is refused with 409, and one naming none with 428.'
        ),
    )


class GoalSet(Strict):
    """A goal's settings, replaced whole, or set for the first time."""

    settings: dict[str, Any] = Field(
        description=(
            "The goal's settings, each as schemas/goal-records.schema.json describes it. "
            'The goal holds exactly these, so a setting left out is cleared, and an amount left out is derived.'
        )
    )
    version: str | None = Field(
        None,
        description=(
            "The version the set loaded: the goal's `version` in its read, or an empty string for a goal not yet set. "
            'A set on a version another write moved past is refused with 409, and one naming none with 428.'
        ),
    )


class GoalEnd(Strict):
    reason: str = Field(min_length=1, description='Why the goal ends.')
    version: str | None = Field(None, description="The version the end loaded: the goal's `version` in its read.")


class PeriodAnswer(Strict):
    """The answer to a closed period's review, which freezes what it did."""

    answer: Literal['renew', 'recalculate', 'change', 'end'] = Field(
        description=(
            'renew keeps the amount, recalculate sets the amount the target and the end derive, change sets `amount`, '
            'and end ends the goal.'
        )
    )
    amount: float | None = Field(None, gt=0, description="The amount change sets, in the goal's unit. Refused beside any other answer.")
    note: str | None = Field(None, description='Words kept with the answer.')
    version: str | None = Field(None, description="The version the answer loaded: the goal's `version` in its read.")


class ScenarioSave(Strict):
    """A scenario's whole text, saved for the first time or replacing the text held."""

    text: str = Field(
        description=(
            'The scenario as YAML, comments included: its note, week_hours, taken, and each goal by its name with the settings '
            'schemas/goal-records.schema.json describes.'
        )
    )
    version: str | None = Field(
        None,
        description=(
            "The version the save loaded: the scenario's `version` in its read, or an empty string for one not saved or deleted. "
            'A save on a version another write moved past is refused with 409, and one naming none with 428.'
        ),
    )


class ScenarioAdopt(Strict):
    """Which reading of a scenario an adoption puts in force."""

    version: str | None = Field(None, description="The scenario's `version` in the read the adoption was shown.")
    plan_version: str | None = Field(
        None,
        description=(
            'The `adoption.plan_version` of that read. What the adoption writes is refused with 409 where it moved since, '
            'so what is written is what was shown.'
        ),
    )


def create_app(
    *,
    settings: Settings,
    store: Store,
    views: Views,
    verifier,
    forecast_loop: ForecastLoop | None = None,
    warehouse_relay: WarehouseRelay | None = None,
    browser_login: Connecting | None = None,
) -> FastAPI:
    """The ASGI app, wired to the collaborators it is handed. With no `browser_login`, only a token is admitted."""
    loops = [loop for loop in (forecast_loop, warehouse_relay) if loop is not None]

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        for loop in loops:
            loop.start()
        # The login reads the provider in the background, so the service starts
        # while the provider is down, and only the login and its callback wait.
        stop_connecting = threading.Event()
        if browser_login is not None:
            threading.Thread(target=browser_login.run, args=(stop_connecting,), daemon=True, name='browser-login').start()
        yield
        stop_connecting.set()
        for loop in loops:
            loop.stop()

    app = FastAPI(
        title='doit-api',
        summary="doit's register, review register, sources and journal with their history, and every view computed from them.",
        # The release stamps its version on the root package alone, and doit-api's stays 0.1.0.
        version=version('doit'),
        lifespan=lifespan,
        # The document is served under /api/v1, behind a person's login, by the
        # route below.
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
    )
    install_error_handlers(app)

    @app.get('/health', include_in_schema=False)
    def health():
        """Liveness. Answers while the process runs, with no auth and no dependency."""
        return {'status': 'ok'}

    @app.get(PROTECTED_RESOURCE_PATH, include_in_schema=False)
    def protected_resource():
        """RFC 9728 metadata: this API's public URL and the issuer whose tokens it takes.

        Unauthenticated, because a CLI logging in reads it before it holds a
        token, to learn which identity provider to log in through.
        """
        return {'resource': settings.public_url, 'authorization_servers': [settings.issuer]}

    @app.get('/ready', include_in_schema=False)
    def ready(response: Response):
        """Readiness: the store answers a query.

        The apps are not asked, because one being down costs its lanes and not the
        service. The browser login is reported and never waited on, because a
        provider outage costs a new login and not the desks' tokens or a page
        already logged in.
        """
        login = 'off' if browser_login is None else 'ready' if browser_login.is_ready else 'connecting'
        try:
            store.ping()
        except Exception as error:
            log.error('unready', extra={'dependency': 'store', 'error': str(error)})
            response.status_code = 503
            return {'status': 'unready', 'failing': ['store'], 'browser_login': login}
        return {'status': 'ready', 'browser_login': login}

    if browser_login is not None:
        app.include_router(browser_login_routes(browser_login))
        admits = token_or_session(verifier, browser_login, settings.browser_login.client_id, admit=PERSON)
    else:
        admits = person_dependency(verifier)

    api = APIRouter(prefix='/api/v1')
    Person = Annotated[Caller, Depends(admits)]

    @api.get('/openapi.json', include_in_schema=False)
    def openapi_document(caller: Person) -> dict:
        """The OpenAPI document. A client names its info.version when an answer lacks a field it needs."""
        return app.openapi()

    def held_document(name: str) -> dict | None:
        """A document as a read answers it, the pursuits rendered from their records, or None where none is held."""
        if name == 'pursuits':
            rendered = documents.rendered_pursuits(store)
            if rendered is None:
                return None
            return {
                'name': name,
                'text': rendered.text,
                'edited_by': rendered.edited_by,
                'valid_from': rendered.valid_from,
                'version': rendered.version,
            }
        found = store.document(name)
        if found is None:
            return None
        return {
            'name': found.name,
            'text': found.text,
            'edited_by': found.edited_by,
            'valid_from': found.valid_from,
            'version': documents.version_of(found.text),
        }

    @api.get('/documents')
    def document_list(caller: Person) -> list[dict]:
        """Every document a person can edit, with who last edited it and since when, both null where nobody has.

        The pursuits document's are the newest write's to its records.
        """
        held = {name: held_document(name) for name in documents.NAMES}
        return [
            {'name': name, 'edited_by': found['edited_by'] if found else None, 'valid_from': found['valid_from'] if found else None}
            for name, found in held.items()
        ]

    @api.get('/documents/{name}')
    def document_read(name: str, caller: Person) -> dict:
        """A document's whole text and the version a save of it names. The pursuits text is rendered from their records."""
        found = held_document(name) if name in documents.NAMES else None
        if found is None:
            raise NotFound(f'no document named {name}' if name not in documents.NAMES else f'{name} has not been written yet')
        return found

    @api.put('/documents/{name}')
    def document_write(name: str, body: DocumentBody, caller: Person) -> dict:
        """Replace a document. It is validated whole first, and a refusal names the first fault and writes nothing.

        The save names the version it loaded. One that another save has moved past is refused with 409, naming the
        version held, and one naming none with 428. The answer names the version the document now stands at.

        A pursuits save creates, sets and deletes the pursuits, piles and cycles its text declares, in one transaction,
        each comment kept in the notes of the entry it belongs to. Its version is the whole set's, which a change to
        any of them or to the tracked week moves. It retires the standing draw, because a pace or a delay cost it
        changes reorders `next`.
        """
        if body.version is None:
            raise PreconditionRequired(
                f'a save of {name} names the version of it the edit loaded, and this one names none. '
                'Run `doit update` for a doit that sends it.'
            )
        now = views.now()
        saved = documents.save(store, name, body.text, caller.who, now, body.version)
        if name == 'pursuits':
            views.retire_draw(now)
        return saved

    @api.get('/documents/{name}/template')
    def document_template(name: str, caller: Person) -> dict:
        """The annotated starting text that an edit opens where the document has not been written yet.

        Its `version` is the one a save of text built on nothing saved names, so a save from it is refused once the
        document is saved.
        """
        if name not in documents.NAMES:
            raise NotFound(f'no document named {name}')
        return {'name': name, 'text': documents.TEMPLATES[name], 'version': documents.NOTHING_SAVED}

    @api.get('/documents/{name}/versions')
    def document_versions(name: str, caller: Person) -> list[dict]:
        """Every version of a document, oldest first, the current one last with no `valid_to`.

        The pursuits document's are each text saved before its records held it,
        then each text its records rendered after a write, with that write's login.
        """
        if name not in documents.NAMES:
            raise NotFound(f'no document named {name}')
        versions = store.document_versions(name)
        if name == 'pursuits':
            versions += store.pursuits_text_versions()
        return versions

    @api.get('/history/{table}')
    def history(
        table: str, caller: Person, key: Annotated[str | None, Query(description='One row by its key. Every row when omitted.')] = None
    ) -> list[dict]:
        """Every version of a versioned table's rows, oldest first, the current ones with no `valid_to`."""
        if table not in VERSIONED:
            raise NotFound(f'no versioned table named {table}; they are {", ".join(VERSIONED)}')
        return store.history(table, key)

    @api.get('/history')
    def change_history(caller: Person) -> dict:
        """How the goals and their periods, the pursuits, the tracked week and the scenarios moved, each named as a person knows it.

        Oldest first. schemas/change-history.schema.json describes it.
        """
        return views.change_history()

    @api.get('/pursuits')
    def pursuit_list(caller: Person) -> dict:
        """Every pursuit and the state behind it, each row `doit pursuits list` prints, and each pursuit's record.

        `records` holds each pursuit in the register's order, as schemas/pursuit-records.schema.json describes, with
        the version a set or a delete of it names.
        """
        return views.pursuit_list()

    @api.get('/piles')
    def pile_records(caller: Person) -> dict:
        """Every pile's record in the register's order, as schemas/pile-records.schema.json describes each."""
        return views.records('piles')

    @api.get('/cycles')
    def cycle_records(caller: Person) -> dict:
        """Every cycle's record in the register's order, as schemas/cycle-records.schema.json describes each."""
        return views.records('cycles')

    def record_routes(block: str, path: str) -> None:
        """POST, PUT and DELETE of one record of ``block`` at ``path``, and a GET of its versions.

        Each write is checked against the whole register it would leave.
        """
        kind = KINDS[block]

        def create(body: RecordCreate, caller: Person, response: Response) -> dict:
            written = views.create_record(block, body.name, body.settings, caller.who)
            if not written['changed']:
                response.status_code = 200
            return written

        def replace(name: str, body: RecordSet, caller: Person) -> dict:
            if body.version is None:
                raise PreconditionRequired(
                    f'a set of {kind} {name} names the version of it the set loaded, and this one names none. '
                    'Run `doit update` for a doit that sends it.'
                )
            return views.set_record(block, name, body.settings, body.version, caller.who)

        def remove(
            name: str,
            caller: Person,
            version: Annotated[str | None, Query(description=f"The version the delete loaded: the {kind}'s `version` in its read.")] = None,
        ) -> dict:
            if version is None:
                raise PreconditionRequired(
                    f'a delete of {kind} {name} names the version of it the delete loaded, and this one names none. '
                    'Run `doit update` for a doit that sends it.'
                )
            return views.delete_record(block, name, version, caller.who)

        def versions(name: str, caller: Person) -> list[dict]:
            return [{**row, 'settings': json.loads(row['settings'])} for row in store.history(RECORD_TABLES[block], name)]

        api.add_api_route(
            f'{path}/{{name}}/versions',
            versions,
            methods=['GET'],
            name=f'{kind}_versions',
            description=(
                f'Every saved version of one {kind}, oldest first, each with its settings, the login that wrote it and when. '
                'The current one has no `valid_to`, and a deleted one has none current.'
            ),
        )
        api.add_api_route(
            path,
            create,
            methods=['POST'],
            status_code=201,
            name=f'{kind}_create',
            description=(
                f'Add a {kind} at the end of its block, answered 201 with its record. One already holding these settings '
                'is answered 200 with `changed: false`, and one holding others is refused with 409.'
            ),
        )
        api.add_api_route(
            f'{path}/{{name}}',
            replace,
            methods=['PUT'],
            name=f'{kind}_set',
            description=(
                f"Replace a {kind}'s settings whole, built on the version it loaded. A version another write moved past is "
                'refused with 409, and none with 428. A set of what it already holds answers `changed: false`.'
            ),
        )
        api.add_api_route(
            f'{path}/{{name}}',
            remove,
            methods=['DELETE'],
            name=f'{kind}_delete',
            description=(
                f'Delete a {kind}, built on the version it loaded. Its history keeps it, and a pursuit keeps its journal. '
                'One already gone answers `changed: false`.'
            ),
        )

    for block, path in (('pursuits', '/pursuits'), ('piles', '/piles'), ('cycles', '/cycles')):
        record_routes(block, path)

    @api.get('/pursuits/drift')
    def pursuit_drift(
        caller: Person,
        since: Annotated[
            str | None, Query(description='Start of the window: a span such as 30d, or a date. 90d where neither end is given.')
        ] = None,
        until: Annotated[str | None, Query(description='End of the window, in the same forms. Now when omitted.')] = None,
    ) -> dict:
        return views.drift(since, until)

    @api.get('/pursuits/dormant')
    def pursuit_dormant(caller: Person) -> dict:
        return views.dormant()

    @api.get('/pursuits/evidence')
    def pursuit_evidence(caller: Person) -> dict:
        return views.evidence()

    @api.get('/pursuits/offers')
    def pursuit_offers(caller: Person) -> dict:
        return views.offer_counts()

    @api.get('/pursuits/register')
    def pursuit_register(caller: Person) -> dict:
        """The pursuits as declared and what the standing draw offers. Asks no app, so a prompt can read it."""
        return views.register()

    @api.get('/pursuits/{name}/item')
    def pursuit_item(name: str, caller: Person) -> dict:
        return views.item(name)

    @api.get('/next')
    def next_draw(
        caller: Person,
        machine: Annotated[
            str | None,
            Query(description='The machine asking, whose offered counts a new draw adds to. The service names itself when omitted.'),
        ] = None,
        reroll: Annotated[bool, Query(description='Draw again even while the last draw stands.')] = False,
    ) -> dict:
        return views.next(machine, reroll)

    @api.get('/journal')
    def journal_list(
        caller: Person,
        pursuit: Annotated[str | None, Query(description='One pursuit by its exact name.')] = None,
        since: Annotated[str | None, Query(description='The earliest occurred_at, ISO 8601 with an offset.')] = None,
    ) -> list[dict]:
        """Every journal entry, ordered by when it says the thing happened."""
        start = instant(since, 'since')
        found = []
        for record in store.journal():
            when = journal.occurred(record)
            if pursuit is not None and record.get('pursuit') != pursuit:
                continue
            if start is not None and (when is None or when < start):
                continue
            found.append(record)
        return found

    @api.post('/journal/done', status_code=201)
    def journal_done(body: DoneBody, caller: Person) -> dict:
        return views.log(body.model_dump(), caller.who)

    @api.post('/journal/skip', status_code=201)
    def journal_skip(body: SkipBody, caller: Person) -> dict:
        return views.skip({**body.model_dump(exclude={'span'}), 'for': body.span}, caller.who)

    @api.post('/journal/resume', status_code=201)
    def journal_resume(body: ResumeBody, caller: Person) -> dict:
        return views.resume(body.model_dump(), caller.who)

    @api.post('/journal/reset', status_code=201)
    def journal_reset(body: ResetBody, caller: Person) -> dict:
        return views.reset(body.model_dump(), caller.who)

    @api.get('/review')
    def review_list(
        caller: Person, block: Annotated[str | None, Query(description='items or practice. Both when omitted.')] = None
    ) -> dict:
        return views.review(block)

    @api.post('/review/{entry}/completions', status_code=201)
    def review_complete(entry: str, body: CompletionBody, caller: Person) -> dict:
        return views.complete_review(entry, body.day, caller.who)

    @api.get('/review/{entry}/completions')
    def review_completions(entry: str, caller: Person) -> list[dict]:
        """Every completion the entry holds, oldest day first."""
        return views.review_completions(entry)

    @api.delete('/review/{entry}/completions/{day}')
    def review_take_back(entry: str, day: str, caller: Person) -> dict:
        """Take back one day's completion. Its row stays at `/history/review_completions`, and sent again this removes nothing more."""
        return views.take_back_completion(entry, day, caller.who)

    @api.get('/desk-nudge')
    def desk_nudge_interval(caller: Person) -> dict:
        return views.desk_nudge_interval()

    @api.post('/desk-nudge/answers', status_code=201)
    def desk_nudge_answer(body: DeskNudgeAnswerBody, caller: Person) -> dict:
        return views.answer_desk_nudge(body.model_dump(), caller.who)

    @api.get('/desk-panel-view')
    def desk_panel_view(
        caller: Person,
        machine: Annotated[
            str | None,
            Query(description='The desk asking, whose offered counts a new draw adds to. The service names itself when omitted.'),
        ] = None,
        draw: Annotated[
            bool,
            Query(
                description=(
                    'Draw as /next does, replacing a draw that aged out. '
                    'Without it the standing draw is read, and no draw is saved and no offer counted.'
                )
            ),
        ] = False,
        piles: Annotated[
            bool,
            Query(
                description=(
                    'Suggest a pile where the draw puts one first. '
                    'Without it the first pursuit is suggested, as a watch released before piles reads the view.'
                )
            ),
        ] = False,
        schema_version: Annotated[
            int,
            Query(
                description=(
                    'The version of the view to answer. 2 is the condensed parts, as schemas/desk-panel-view.schema.json describes. '
                    'Without it the view is version 1, as schemas/desk-panel-view-v1.schema.json describes, '
                    'which a watch released before version 2 reads.'
                )
            ),
        ] = desk_panel.WHOLE_VERSION,
    ) -> dict:
        """The desk nudge panel's parts, each computed by doit's rules, at the version the watch reads."""
        return views.desk_panel_view(machine, draw, piles, schema_version)

    @api.get('/dashboard')
    def dashboard(caller: Person, lane: Annotated[list[str] | None, Query(description='Only these lanes.')] = None) -> dict:
        return views.dashboard(lane)

    @api.get('/today')
    def today(caller: Person) -> dict:
        return views.today()

    @api.get('/happened')
    def happened(
        caller: Person,
        since: Annotated[
            str | None, Query(description='Start of the window: a span such as 7d, or a date. 7d where neither end is given.')
        ] = None,
        until: Annotated[str | None, Query(description='End of the window, in the same forms. Now when omitted.')] = None,
    ) -> dict:
        return views.happened(since, until)

    @api.get('/sources')
    def source_list(caller: Person) -> dict:
        return views.sources()

    @api.get('/sources/contract')
    def source_contract(caller: Person) -> dict:
        """An annotated example of the lane document that each source becomes, for a source being written."""
        return sources.contract_example()

    @api.post('/ingestion/items/place')
    def ingestion_place(body: IngestionPlacementBody, caller: Person) -> Any:
        """Place an item on a destination in ingestion, as the caller's decision.

        The key travels in the body, because a key holds `/`. ingestion's answer
        is passed on whole.
        """
        return views.decide_ingestion_item('place', body.key, body.model_dump(exclude={'key'}), caller.who)

    @api.post('/ingestion/items/drop')
    def ingestion_drop(body: IngestionDecisionBody, caller: Person) -> Any:
        """Drop an item in ingestion, as the caller's decision."""
        return views.decide_ingestion_item('drop', body.key, body.model_dump(exclude={'key'}), caller.who)

    @api.get('/focus')
    def focus_show(caller: Person) -> dict:
        """The focus in force, or null, and the latest focus set, with how each stands today."""
        return views.focus_show()

    @api.get('/focus/history')
    def focus_history(caller: Person) -> list[dict]:
        """Every focus, the latest set first."""
        return views.focus_history()

    @api.put('/focus')
    def focus_set(body: FocusBody, caller: Person) -> dict:
        """Set a focus from now, ending the one in force as replaced, in one transaction."""
        return views.set_focus(body.model_dump(), caller.who)

    @api.post('/focus/end')
    def focus_end(body: FocusEndBody, caller: Person) -> dict:
        """End the focus in force now. Refused with 409 where none is in force."""
        return views.end_focus(body.reason, caller.who)

    @api.get('/tracked-week')
    def tracked_week_show(caller: Person) -> dict:
        """The tracked week, and the version a set of it names. With none set, each field states nothing."""
        return views.tracked_week()

    @api.put('/tracked-week')
    def tracked_week_set(body: TrackedWeekBody, caller: Person) -> dict:
        """Replace the tracked week whole. It is validated first, and a refusal names the first fault and writes nothing.

        The set names the version it loaded. One that another set has moved past is refused with 409, naming the
        version held, and one naming none with 428. A set of what the week already holds answers `changed: false`.
        """
        if body.version is None:
            raise PreconditionRequired(
                'a set of the tracked week names the version of it the set loaded, and this one names none. '
                'Run `doit update` for a doit that sends it.'
            )
        return views.set_tracked_week(body.model_dump(exclude={'version'}), body.version, caller.who)

    @api.get('/fit')
    def week_fit(
        caller: Person,
        amount: Annotated[
            list[str] | None,
            Query(description="A goal's amount to price in place of its own, as <goal>=<n>, writing nothing. Repeats."),
        ] = None,
        scenario: Annotated[
            str | None,
            Query(description='A saved scenario to price as adopting it would put its goals and week in force, writing nothing.'),
        ] = None,
    ) -> dict:
        """Every row that takes time in this Monday week, priced in hours against the tracked week's hours.

        A failed read of the warehouse or of life shows its row with no figure, naming the source.
        schemas/week-fit.schema.json describes it.
        """
        return views.week_fit(amount or [], scenario)

    @api.get('/week')
    def week(caller: Person) -> dict:
        """What each goal's period and each uncovered pursuit's week has left, with the days that carried it.

        This read first closes each goal period that has ended. schemas/week.schema.json describes it.
        """
        return views.week()

    def fixed_goal_routes() -> tuple[str, ...]:
        """Each word a fixed route under /goals takes, such as `history`, which `/goals/{name}` would never reach as a goal."""
        prefix = f'{api.prefix}/goals/'
        words = {route.path.removeprefix(prefix) for route in api.routes if isinstance(route, APIRoute) and route.path.startswith(prefix)}
        return tuple(sorted(word for word in words if '/' not in word and '{' not in word))

    @api.get('/goals')
    def goal_list(caller: Person) -> dict:
        """Every goal, the period each stands in now, the period of each that waits for review, and each running goal's long run.

        This read first closes each period that has ended. schemas/goal-records.schema.json describes it.
        """
        return views.goals_list()

    @api.get('/goals/history')
    def goal_history(
        caller: Person, goal: Annotated[str | None, Query(description='One goal by its name. Every goal when omitted.')] = None
    ) -> dict:
        """Every change to each goal and its periods, oldest first, each named as a person knows it."""
        return views.goal_history(goal)

    @api.get('/goals/periods')
    def goal_periods(caller: Person) -> dict:
        """Each closed period that waits for review, with its done read live, what recalculate would set, and the goal's version."""
        return views.goal_periods_waiting()

    @api.get('/goals/{name}')
    def goal_show(
        name: str,
        caller: Person,
        amount: Annotated[list[float] | None, Query(description='An amount a period to price beside the rows. Repeats.')] = None,
    ) -> dict:
        """One goal both ways: its target divided down into an amount a period, and each amount rolled up to a date."""
        return views.goal_show(name, amount or [])

    @api.get('/goals/{name}/versions')
    def goal_versions(name: str, caller: Person) -> list[dict]:
        """Every saved version of one goal, oldest first, each with its settings, the login that set or ended it, and when.

        The current one has no `valid_to`. A goal never set answers none.
        """
        return views.goal_versions(name)

    @api.put('/goals/{name}')
    def goal_set(name: str, body: GoalSet, caller: Person) -> dict:
        """Set a goal from its whole settings, or replace them, built on the version it loaded.

        A version another write moved past is refused with 409, and none with 428. A set of what the goal already holds
        answers `changed: false`. A second goal on a pursuit one already paces is refused with 409, naming the first.
        """
        if body.version is None:
            raise PreconditionRequired(
                f'a set of goal {name} names the version of it the set loaded, and this one names none. '
                'Run `doit update` for a doit that sends it.'
            )
        return views.set_goal(name, body.settings, body.version, caller.who, fixed_goal_routes())

    @api.post('/goals/{name}/end')
    def goal_end(name: str, body: GoalEnd, caller: Person) -> dict:
        """End a goal now, built on the version it loaded. Its period that waits for review freezes, answered ended."""
        if body.version is None:
            raise PreconditionRequired(f'an end of goal {name} names the version of it the end loaded, and this one names none.')
        return views.end_goal(name, body.reason, body.version, caller.who)

    @api.post('/goals/{name}/periods/{starts_on}')
    def goal_period_answer(name: str, starts_on: str, body: PeriodAnswer, caller: Person) -> dict:
        """Answer a closed period's review, freezing what it did and setting the goal, in one write.

        An answer to a period that no longer waits is refused with 409, naming its state. The same answer sent again
        after it landed answers `changed: false`.
        """
        if body.version is None:
            raise PreconditionRequired(f'an answer for goal {name} names the version of it the answer loaded, and this one names none.')
        return views.answer_period(name, starts_on, body.model_dump(), caller.who)

    def fixed_scenario_routes() -> tuple[str, ...]:
        """Each word a fixed route under /scenarios takes, such as `compare`, which `/scenarios/{name}` would never reach."""
        prefix = f'{api.prefix}/scenarios/'
        words = {route.path.removeprefix(prefix) for route in api.routes if isinstance(route, APIRoute) and route.path.startswith(prefix)}
        return tuple(sorted(word for word in words if '/' not in word and '{' not in word))

    @api.get('/scenarios')
    def scenario_list(caller: Person) -> dict:
        """Every saved scenario, newest edit first, and the text the goals in force make as one.

        schemas/scenario-list.schema.json describes it.
        """
        return views.scenario_list()

    @api.get('/scenarios/compare')
    def scenario_compare(
        caller: Person,
        scenario: Annotated[list[str] | None, Query(description='A saved scenario to set beside the others, by its name. Repeats.')] = None,
    ) -> dict:
        """The scenarios named side by side: each goal a year, a month, a week and a day, the year its target is met, and each fit.

        A scenario whose text does not read is refused with 409. schemas/scenario-compare.schema.json describes it.
        """
        return views.scenario_compare(scenario or [])

    @api.get('/scenarios/{name}')
    def scenario_show(name: str, caller: Person) -> dict:
        """One scenario's text and version, each goal read every way, its five years by month, and what adopting it writes.

        This read first closes each goal period that has ended. schemas/scenario.schema.json describes it.
        """
        return views.scenario_show(name, fixed_goal_routes())

    @api.get('/scenarios/{name}/history')
    def scenario_history(name: str, caller: Person) -> dict:
        """Every saved version of one scenario, deletes among them, oldest first. The current one has no `valid_to`."""
        return views.scenario_history(name)

    @api.put('/scenarios/{name}')
    def scenario_save(name: str, body: ScenarioSave, caller: Person) -> dict:
        """Save a scenario's whole text, built on the version it loaded, checked as a read of it checks it.

        A version another write moved past is refused with 409, and none with 428. A save of the text already held
        answers `changed: false`. schemas/scenario-writes.schema.json describes the answer.
        """
        if body.version is None:
            raise PreconditionRequired(
                f'a save of scenario {name} names the version of it the save loaded, and this one names none. '
                'Run `doit update` for a doit that sends it.'
            )
        return views.save_scenario(name, body.text, body.version, caller.who, fixed_scenario_routes(), fixed_goal_routes())

    @api.delete('/scenarios/{name}')
    def scenario_delete(
        name: str,
        caller: Person,
        version: Annotated[str | None, Query(description="The version the delete loaded: the scenario's `version` in its read.")] = None,
    ) -> dict:
        """Delete a scenario, built on the version it loaded. Its history keeps every version.

        One already deleted answers `changed: false`.
        """
        if version is None:
            raise PreconditionRequired(
                f'a delete of scenario {name} names the version of it the delete loaded, and this one names none. '
                'Run `doit update` for a doit that sends it.'
            )
        return views.delete_scenario(name, version, caller.who)

    @api.post('/scenarios/{name}/adopt')
    def scenario_adopt(name: str, body: ScenarioAdopt, caller: Person) -> dict:
        """Put a scenario in force in one write: end each goal it replaces, set each of its goals, and set the tracked week.

        A refused plan, or a version that moved since the read, writes nothing and answers 409. Either version left out
        answers 428. A plan that changes nothing answers `changed: false`. schemas/scenario-writes.schema.json describes it.
        """
        if body.version is None or body.plan_version is None:
            raise PreconditionRequired(
                f'an adoption of scenario {name} names the version and the plan version of the read it was shown, '
                'and this one leaves one out. Run `doit update` for a doit that sends them.'
            )
        return views.adopt_scenario(name, body.version, body.plan_version, caller.who, fixed_goal_routes())

    @api.get('/forecasts')
    def forecast_list(
        caller: Person,
        summaries: Annotated[
            bool,
            Query(
                description=(
                    "Answer only each forecast's generated, machine, budget_minutes and estimates. "
                    'Without it each forecast is whole, as a CLI released before summaries reads it.'
                )
            ),
        ] = False,
    ) -> list[dict]:
        """Every forecast taken, oldest first."""
        return views.forecast_list(summaries)

    @api.post('/forecasts', status_code=201)
    def forecast_take(body: ForecastBody, caller: Person) -> dict:
        return views.take_forecast(body.budget_minutes)

    @api.get('/forecasts/trend')
    def forecast_trend(caller: Person, days: Annotated[int, Query(description='Which horizon to grade: 7, 14 or 30.')] = 7) -> dict:
        return views.forecast_trend(days)

    @api.get('/forecasts/{generated}')
    def forecast_show(generated: str, caller: Person) -> dict:
        """The forecast taken at a moment, by any prefix of its timestamp; `latest` for the newest."""
        return views.forecast_show('' if generated == 'latest' else generated)

    app.include_router(api)
    return app
