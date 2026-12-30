"""`api/store-schema.sql` is what the store's migrations build, so a reader never has to run them to learn the tables.

It is rendered from the catalog of a migrated database: each table with its
columns and constraints, then each index, function and trigger. Each table's and
column's comment is written as `--` lines above it, where the data catalog reads
a description. `alembic_version` is Alembic's own, so it is left out.
"""

import os
import textwrap
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa

from doit_api.store import Store

SCHEMA_FILE = Path(__file__).parent.parent / 'store-schema.sql'
HEADER = "-- doit's store as its migrations build it. Rendered from a migrated database by tests/test_store_schema_file.py.\n"

TABLES = """
SELECT c.oid, c.relname, obj_description(c.oid, 'pg_class') FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relname <> 'alembic_version' ORDER BY c.relname
"""
COLUMNS = """
SELECT a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull, a.attidentity, a.attgenerated,
    pg_get_expr(d.adbin, d.adrelid), col_description(a.attrelid, a.attnum)
FROM pg_attribute a LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
WHERE a.attrelid = :table AND a.attnum > 0 AND NOT a.attisdropped ORDER BY a.attnum
"""
CONSTRAINTS = """
SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = :table
ORDER BY CASE contype WHEN 'p' THEN 0 WHEN 'u' THEN 1 ELSE 2 END, conname
"""
INDEXES = """
SELECT pg_get_indexdef(i.indexrelid) FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND NOT EXISTS (SELECT FROM pg_constraint WHERE conindid = i.indexrelid) ORDER BY c.relname
"""
FUNCTIONS = """
SELECT pg_get_functiondef(p.oid) FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace WHERE n.nspname = 'public' ORDER BY p.proname
"""
TRIGGERS = 'SELECT pg_get_triggerdef(oid) FROM pg_trigger WHERE NOT tgisinternal ORDER BY tgname'


def commented(text: str | None, indent: str) -> list[str]:
    return [f'{indent}-- {line}' for line in textwrap.wrap(text or '', 110)]


def column_line(name: str, kind: str, not_null: bool, identity: str, generated: str, expression: str | None) -> str:
    if generated:
        return f'{name} {kind} GENERATED ALWAYS AS ({expression}) STORED'
    if identity:
        return f'{name} {kind} GENERATED {"ALWAYS" if identity == "a" else "BY DEFAULT"} AS IDENTITY'
    return ' '.join(part for part in (name, kind, 'NOT NULL' if not_null else '', f'DEFAULT {expression}' if expression else '') if part)


def rendered_schema(connection: sa.Connection) -> str:
    lines = [HEADER.rstrip(), '']
    for table, name, description in connection.execute(sa.text(TABLES)).all():
        parts: list[list[str]] = []
        for column, kind, not_null, identity, generated, expression, comment in connection.execute(sa.text(COLUMNS), {'table': table}):
            parts.append([*commented(comment, '    '), '    ' + column_line(column, kind, not_null, identity, generated, expression)])
        for constraint, definition in connection.execute(sa.text(CONSTRAINTS), {'table': table}):
            parts.append([f'    CONSTRAINT {constraint} {definition}'])
        body: list[str] = []
        for index, part in enumerate(parts):
            body += [*part[:-1], part[-1] + (',' if index < len(parts) - 1 else '')]
        lines += [*commented(description, ''), f'CREATE TABLE {name} (', *body, ');', '']
    indexes: Sequence[str] = connection.execute(sa.text(INDEXES)).scalars().all()
    lines += [f'{definition};' for definition in indexes] + ['']
    statements: Sequence[str] = [*connection.execute(sa.text(FUNCTIONS)).scalars(), *connection.execute(sa.text(TRIGGERS)).scalars()]
    for statement in statements:
        lines += [statement.rstrip().rstrip(';') + ';', '']
    return '\n'.join(line.rstrip() for line in lines).rstrip() + '\n'


def test_the_published_schema_is_what_the_migrations_build(store: Store) -> None:
    with store.connect() as connection:
        built = rendered_schema(connection)
    if os.environ.get('WRITE_STORE_SCHEMA'):
        SCHEMA_FILE.write_text(built)
    assert SCHEMA_FILE.read_text() == built, 'a migration changed the tables: rerun this test with WRITE_STORE_SCHEMA=1'
