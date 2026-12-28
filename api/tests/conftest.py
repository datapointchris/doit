from collections.abc import Callable
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from postgres_for_tests import PostgresServer
from postgres_for_tests import postgres_server
from stand_ins import client_for

from doit_api.store import Store


@pytest.fixture(scope='session')
def postgres() -> Iterator[PostgresServer]:
    with postgres_server() as server:
        yield server


@pytest.fixture
def new_store(postgres: PostgresServer) -> Iterator[Callable[[], Store]]:
    """Makes a store on a migrated database of its own, each dropped when the test ends."""
    made: list[tuple[Store, str]] = []

    def make() -> Store:
        database = postgres.migrated_database()
        store = Store(postgres.as_app(database))
        made.append((store, database))
        return store

    yield make
    for store, database in made:
        store.engine.dispose()
        postgres.drop(database)


@pytest.fixture
def store(new_store: Callable[[], Store]) -> Store:
    return new_store()


@pytest.fixture
def api(store) -> TestClient:
    """The service over the test's store, on the real clock, as a desk asks it."""
    return client_for(store, clock=None)
