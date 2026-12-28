"""Alembic's environment for doit's store: `store.upgrade`, which `doit-api-migrate` calls, and the `alembic` command on a desk.

It logs in as the database's owner, the one role that may change the schema.
`store.upgrade` hands the URL in as the config's `url` attribute. The `alembic`
command reads the POSTGRES_ variables through `DatabaseLogin.from_environment`.

A new pod's first connections may be refused until its network policy admits
it, and each retry of the Job is a new pod. So the run tries its connection
once a second for `FIRST_CONNECTION_SECONDS`, each try bounded by the store's
connect timeout. It retries only the connection, never a migration.

The run holds the store's writer lock from its first statement to its commit,
so no change the service writes meanwhile takes an outbox `seq` that commits
out of order. Once it stands at head, `store.ship_each_table` declares what
each shipped table ships and gives it its outbox trigger, so a table a
migration adds ships unless `store.NOT_SHIPPED` names it.
"""

import logging
import time
from logging.config import fileConfig

import sqlalchemy as sa
from alembic import context

from doit_api import store
from doit_api.settings import DatabaseLogin

config = context.config

# fileConfig disables every logger that already exists, so a caller in process,
# such as the tests, passes configure_logger=False to keep its own.
if config.config_file_name is not None and config.attributes.get('configure_logger', True):
    fileConfig(config.config_file_name)


def url() -> str | sa.URL:
    return config.attributes.get('url') or config.get_main_option('sqlalchemy.url') or DatabaseLogin.from_environment().url()


FIRST_CONNECTION_SECONDS = 60

log = logging.getLogger(__name__)


def first_connection(engine: sa.Engine) -> sa.Connection:
    """A connection to the store, tried once a second until `FIRST_CONNECTION_SECONDS` pass, then the last refusal."""
    deadline = time.monotonic() + FIRST_CONNECTION_SECONDS
    while True:
        try:
            return engine.connect()
        except sa.exc.OperationalError as refused:
            if time.monotonic() >= deadline:
                raise
            log.warning('store_connection_refused', extra={'error': str(refused.orig)})
            time.sleep(1)


def run_migrations_online() -> None:
    engine = sa.create_engine(
        url(),
        poolclass=sa.pool.NullPool,
        connect_args={'application_name': 'doit-api-migrate', 'connect_timeout': store.CONNECT_TIMEOUT_SECONDS},
    )
    with first_connection(engine) as connection:
        context.configure(connection=connection, target_metadata=None, transaction_per_migration=False)
        with context.begin_transaction():
            store.hold_the_writer_lock(connection)
            before = set(context.get_context().get_current_heads())
            context.run_migrations()
            after = set(context.get_context().get_current_heads())
            if after == set(context.script.get_heads()):
                store.ship_each_table(connection, migrated=after != before)


if context.is_offline_mode():
    raise SystemExit("doit's migrations run against a database, so `alembic upgrade --sql` is not offered")
run_migrations_online()
