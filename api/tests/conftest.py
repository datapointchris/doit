from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from stand_ins import client_for

from doit_api.store import Store


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / 'doit.db')


@pytest.fixture
def api(store) -> TestClient:
    """The service over the test's store, on the real clock, as a desk asks it."""
    return client_for(store, clock=None)
