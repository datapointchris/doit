"""The service over a test's store, with a stand-in for each app, token and clock it reads.

The tests and serve_on_a_temporary_store.py import these by name, and conftest.py
builds its fixtures from them.
"""

import datetime as dt
import json
from collections.abc import Callable
from collections.abc import Mapping
from types import SimpleNamespace

import httpx2
from fastapi.testclient import TestClient
from pyapiauth import Caller
from pyapiauth import Rejected

from doit_api.app import create_app
from doit_api.computed_views import Views
from doit_api.readers.apps import App
from doit_api.readers.declared_reads import Readers
from doit_api.readers.github import GitHub
from doit_api.settings import AppSettings
from doit_api.settings import ClickHouseSettings
from doit_api.settings import GitHubSettings
from doit_api.settings import Settings
from doit_api.store import Store

NOW = dt.datetime(2026, 11, 2, 12, 0, tzinfo=dt.timezone(dt.timedelta(hours=-5)))
TOKEN = 'person-token'


class Verifier:
    """Knows one person's token."""

    def verify(self, token):
        if token != TOKEN:
            raise Rejected('unknown token')
        return Caller(subject='person-1', client_id='doit-cli-desk', name='chris')


class Tokens:
    def token(self):
        return SimpleNamespace(access_token='service-token')


Routes = Mapping[str, Callable[[httpx2.Request], object]]


def served(routes: Routes) -> httpx2.Client:
    """A client whose requests are answered by `routes`, keyed by path; an unknown path answers 404."""

    def answer(request: httpx2.Request) -> httpx2.Response:
        route = routes.get(request.url.path)
        if route is None:
            return httpx2.Response(404, json={'error': 'Not Found', 'message': f'no route {request.url.path}'})
        found = route(request)
        return found if isinstance(found, httpx2.Response) else httpx2.Response(200, content=json.dumps(found))

    return httpx2.Client(transport=httpx2.MockTransport(answer))


def stand_in(name: str, routes: Routes) -> App:
    """An app served by `routes` under its `/api/v1` prefix."""
    settings = AppSettings(name, f'https://{name}.test', f'{name}-svc-doit', 'secret', (), 'URL', 'SECRET')
    return App(settings, 'https://id.test', client=served({f'/api/v1{path}': route for path, route in routes.items()}), tokens=Tokens())


def unconfigured(name: str) -> App:
    return App(
        AppSettings(name, '', f'{name}-svc-doit', '', (), f'DOIT_API_{name.upper()}_URL', f'DOIT_API_{name.upper()}_CLIENT_SECRET'), 'x'
    )


def unconfigured_apps() -> dict[str, App]:
    """Every app the service reads, each with no address, so a read of one fails as unconfigured."""
    return {name: unconfigured(name) for name in ('life', 'learning', 'meso', 'nomad', 'slate', 'ingestion', 'fleet')}


def client_for(
    store: Store,
    apps: dict[str, App] | None = None,
    github: GitHub | None = None,
    clock: Callable[[], dt.datetime] | None = lambda: NOW,
    clickhouse: httpx2.Client | None = None,
) -> TestClient:
    """The service over `store`, at `NOW` unless handed another clock; None is the real one.

    ClickHouse is unconfigured unless a client stands in for it.
    """
    apps = unconfigured_apps() | (apps or {})
    clickhouse_settings = ClickHouseSettings('https://clickhouse.test', 'doit', 'secret') if clickhouse else ClickHouseSettings()
    readers = Readers(apps, github or GitHub(GitHubSettings()), clickhouse_settings, clickhouse)
    views = Views(store, readers, clock=clock)
    settings = Settings(issuer='https://id.test', public_url='https://doit.test', database_path=store.path)
    client = TestClient(create_app(settings=settings, store=store, views=views, verifier=Verifier()))
    client.headers['Authorization'] = f'Bearer {TOKEN}'
    return client


def save_document(client: TestClient, name: str, text: str):
    """PUT `text` as the document `name`, on the version an edit that loaded it just now names."""
    held = client.get(f'/api/v1/documents/{name}')
    loaded = held if held.status_code == 200 else client.get(f'/api/v1/documents/{name}/template')
    return client.put(f'/api/v1/documents/{name}', json={'text': text, 'version': loaded.json()['version']})
