"""The service on a temporary store, for the Go doit's contract test in cli/internal/contract.

It serves every route as the deployed service does, on the real clock, with
`stand_ins.TOKEN` the one token it accepts. The browser login is on, against
pybrowserlogin's provider in this process, so every request the Go doit sends
is admitted by its bearer token beside a login that takes a session. life answers `/tasks` with TASKS, so a
pursuit that resolves there offers choices. ingestion is read at
`DOIT_API_INGESTION_URL` where the test sets it, sending `service-token`, and
every other app is unconfigured. Where `DOIT_API_CLOCK_FILE` names a file, the
clock reads the instant the file holds, run on since the file was written, so
the test moves the clock past a goal period's end by writing the file. It
prints the port it listens on, on 127.0.0.1, then serves until it is stopped.

The store is a migrated database of its own on the Postgres TEST_DATABASE_URL
names, or on one this process starts, as `postgres_for_tests` says. The test
stops the process with SIGKILL, so the database lives on until the server ends.

    uv run --project api python api/tests/serve_on_a_temporary_store.py
"""

import datetime as dt
import os
import socket
from collections.abc import Callable
from pathlib import Path

import uvicorn
from postgres_for_tests import postgres_server
from stand_ins import Tokens
from stand_ins import Verifier
from stand_ins import connected_login
from stand_ins import login_of
from stand_ins import stand_in
from stand_ins import unconfigured_apps

from doit_api.app import create_app
from doit_api.computed_views import Views
from doit_api.readers.apps import App
from doit_api.readers.declared_reads import Readers
from doit_api.readers.github import GitHub
from doit_api.settings import INGESTION_SCOPES
from doit_api.settings import AppSettings
from doit_api.settings import ClickHouseSettings
from doit_api.settings import GitHubSettings
from doit_api.settings import Settings
from doit_api.store import Store

# Invented tasks. The contract test logs one by its id and reads its label back.
TASKS = [{'name': 'Water the plants', 'id': 501}, {'name': 'Return the parcel', 'id': 512}, {'name': 'Sort the mail', 'id': 474}]


def ingestion_at(url: str) -> App:
    settings = AppSettings(
        'ingestion', url, 'ingestion-svc-doit', 'secret', INGESTION_SCOPES, 'DOIT_API_INGESTION_URL', 'DOIT_API_INGESTION_CLIENT_SECRET'
    )
    return App(settings, 'https://id.test', tokens=Tokens())


def clock_in(path: Path) -> Callable[[], dt.datetime]:
    """The instant the file at ``path`` holds, run on by the time since the file was written."""

    def now() -> dt.datetime:
        written = path.stat().st_mtime
        return dt.datetime.fromisoformat(path.read_text().strip()) + dt.timedelta(seconds=dt.datetime.now().timestamp() - written)

    return now


def main() -> None:
    with postgres_server() as server:
        serve(Store(server.as_app(server.migrated_database())))


def serve(store: Store) -> None:
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    port = listener.getsockname()[1]
    apps = unconfigured_apps() | {'life': stand_in('life', {'/tasks': lambda request: TASKS})}
    if url := os.environ.get('DOIT_API_INGESTION_URL'):
        apps['ingestion'] = ingestion_at(url)
    readers = Readers(apps, GitHub(GitHubSettings()), ClickHouseSettings())
    settings = Settings(issuer='https://id.test', public_url=f'http://127.0.0.1:{port}', database=login_of(store))
    _, login = connected_login(store, settings.public_url)
    clock = clock_in(Path(os.environ['DOIT_API_CLOCK_FILE'])) if os.environ.get('DOIT_API_CLOCK_FILE') else None
    app = create_app(settings=settings, store=store, views=Views(store, readers, clock=clock), verifier=Verifier(), browser_login=login)
    print(port, flush=True)
    uvicorn.Server(uvicorn.Config(app, log_level='warning')).run(sockets=[listener])


if __name__ == '__main__':
    main()
