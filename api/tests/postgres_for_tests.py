"""The Postgres the tests run against, with a migrated database of its own for each store.

It is the server TEST_DATABASE_URL names, where the environment provides one,
as a fleet run's test service does. Otherwise the caller starts its own on a
port Docker picks, and testcontainers' reaper removes it however the process
ends. The URL logs in as the server's superuser, which only makes the roles and
the databases. The migrations run as the owner role `doit`, and each store
signs in as `doit_app`, which holds the grants the cluster's role converge
gives it and no DDL.

Each database is a copy of one template the session migrated once, so a test
pays a `CREATE DATABASE` rather than every migration.
"""

from __future__ import annotations

import contextlib
import os
import uuid
from collections.abc import Iterator
from urllib.parse import parse_qsl
from urllib.parse import unquote
from urllib.parse import urlsplit

import sqlalchemy as sa
from testcontainers.community.postgres import PostgresContainer
from testcontainers.core.config import testcontainers_config

from doit_api.store import Store
from doit_api.store import upgrade

# Readiness is checked every 100ms instead of every second, under the same two-minute ceiling.
testcontainers_config.sleep_time = 0.1
testcontainers_config.max_tries = 1200

IMAGE = 'postgres:16-alpine'
OWNER = 'doit'
APP = 'doit_app'
OWNER_PASSWORD = 'doit-owner'
APP_PASSWORD = 'doit-app'


class PostgresServer:
    """One server, the two roles on it, and a database for each store asked of it."""

    def __init__(self, superuser_url: str) -> None:
        parts = urlsplit(superuser_url)
        assert parts.hostname is not None and parts.port is not None, 'the database URL names a host and a port'
        self.host = parts.hostname
        self.port = parts.port
        self.query = dict(parse_qsl(parts.query))
        self.superuser = self.url(parts.path.lstrip('/') or 'postgres', unquote(parts.username or ''), unquote(parts.password or ''))
        self.template: str | None = None
        self.converge_roles()

    def url(self, database: str, username: str, password: str) -> sa.URL:
        return sa.URL.create(
            'postgresql+psycopg', username=username, password=password, host=self.host, port=self.port, database=database, query=self.query
        )

    def as_owner(self, database: str) -> sa.URL:
        return self.url(database, OWNER, OWNER_PASSWORD)

    def as_app(self, database: str) -> sa.URL:
        return self.url(database, APP, APP_PASSWORD)

    def run_as_superuser(self, *statements: str, database: str | None = None) -> None:
        engine = sa.create_engine(self.superuser.set(database=database or self.superuser.database), isolation_level='AUTOCOMMIT')
        try:
            with engine.connect() as connection:
                for statement in statements:
                    connection.execute(sa.text(statement))
        finally:
            engine.dispose()

    def converge_roles(self) -> None:
        self.run_as_superuser(
            f"""
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{OWNER}') THEN
                    CREATE ROLE {OWNER} LOGIN PASSWORD '{OWNER_PASSWORD}';
                END IF;
                IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{APP}') THEN
                    CREATE ROLE {APP} LOGIN PASSWORD '{APP_PASSWORD}';
                END IF;
            END
            $$
            """
        )

    def empty_database(self) -> str:
        """A new database owned by `doit`, with the grants the cluster's converge gives `doit_app`, and nothing in it."""
        name = f'doit_test_{uuid.uuid4().hex[:12]}'
        self.run_as_superuser(f'CREATE DATABASE {name} OWNER {OWNER}', f'REVOKE ALL ON DATABASE {name} FROM PUBLIC')
        self.run_as_superuser(
            f'GRANT CONNECT ON DATABASE {name} TO {APP}',
            f'ALTER DEFAULT PRIVILEGES FOR ROLE {OWNER} GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {APP}',
            f'ALTER DEFAULT PRIVILEGES FOR ROLE {OWNER} GRANT USAGE ON SEQUENCES TO {APP}',
            f'GRANT USAGE ON SCHEMA public TO {APP}',
            f'REVOKE CREATE ON SCHEMA public FROM PUBLIC, {APP}',
            database=name,
        )
        return name

    def migrated_database(self) -> str:
        """A new database at this release's head, copied from the one the session migrated first."""
        if self.template is None:
            self.template = self.empty_database()
            upgrade(self.as_owner(self.template))
        name = f'doit_test_{uuid.uuid4().hex[:12]}'
        self.run_as_superuser(
            f'CREATE DATABASE {name} OWNER {OWNER} TEMPLATE {self.template}', f'GRANT CONNECT ON DATABASE {name} TO {APP}'
        )
        return name

    def store(self) -> Store:
        """A store on a migrated database of its own, signed in as the app role."""
        return Store(self.as_app(self.migrated_database()))

    def drop(self, database: str) -> None:
        self.run_as_superuser(f'DROP DATABASE IF EXISTS {database} WITH (FORCE)')


@contextlib.contextmanager
def postgres_server() -> Iterator[PostgresServer]:
    """The server TEST_DATABASE_URL names, or one started for this process and stopped when the block ends."""
    named = os.environ.get('TEST_DATABASE_URL')
    if named:
        yield PostgresServer(named)
        return
    # Durability is off and the data lives in memory: nothing outlives the process.
    container = (
        PostgresContainer(IMAGE, username='postgres', password='postgres', dbname='postgres', driver=None)
        .with_tmpfs_mount('/var/lib/postgresql/data')
        .with_command(['postgres', '-c', 'fsync=off', '-c', 'synchronous_commit=off', '-c', 'full_page_writes=off'])
    )
    container.start()
    try:
        host, port = container.get_container_host_ip(), container.get_exposed_port(5432)
        yield PostgresServer(f'postgresql://postgres:postgres@{host}:{port}/postgres')
    finally:
        container.stop()
