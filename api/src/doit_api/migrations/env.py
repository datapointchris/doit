"""Alembic's environment for doit's store: the migrate Job's `alembic upgrade head`, and `store.upgrade` in process.

It logs in as the database's owner, the one role that may change the schema.
The Job reads that login from Secret postgres, as the five POSTGRES_ variables
`DatabaseLogin.from_environment` reads. `store.upgrade` hands the URL in as the
config's `url` attribute instead.

The run holds the store's writer lock from its first statement to its commit,
so no change the service writes meanwhile takes an outbox `seq` that commits
out of order. Once it stands at head, `store.ship_each_table` gives each shipped
table its outbox trigger, so a table a migration adds ships unless
`store.NOT_SHIPPED` names it.
"""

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


def run_migrations_online() -> None:
    engine = sa.create_engine(url(), poolclass=sa.pool.NullPool)
    with engine.connect() as connection:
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
