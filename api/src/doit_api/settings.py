"""What the service is configured with, read from the environment and nowhere else.

The same image runs under compose or as the Kubernetes StatefulSet in `deploy/`,
so every value arrives as a variable. The issuer, the public URL and the database's
login are required: a refusal at startup names the variable nothing set, where a
compiled-in default would answer with an outage that reads like someone else's.

Each app the service reads is optional. One left unset is a lane that says which
variable is missing, so the service still starts while a credential is on its way,
and the dashboard says what it cannot read rather than going dark.

The service computes in the process's local zone, which the deployment sets with
`TZ`. A desk computes "today" in its own zone, and the service answers for the
same person, so it runs in theirs.
"""

from __future__ import annotations

import datetime as dt
import os
from dataclasses import dataclass
from dataclasses import field

import sqlalchemy as sa

from doit import window

# The per-product halves of the client naming: `doit-cli-<machine>` for a
# person's device login and `doit-svc-<service>` for a service's
# client-credentials login. They are this API's identity, not deployment values.
CLIENT_ID_PREFIX = 'doit-cli-'
SERVICE_CLIENT_ID_PREFIX = 'doit-svc-'

# The page's own client at the provider, and the path under `public_url` the
# provider sends a browser back to, where pybrowserlogin serves the callback.
WEB_CLIENT_ID = 'doit-web'
BROWSER_LOGIN_CALLBACK_PATH = '/api/auth/callback'

# Sent on every request the service makes: discovery and keys at the identity
# provider, each app it reads, GitHub and ClickHouse.
USER_AGENT = 'doit-api (+https://github.com/datapointchris/doit)'

# What a journal entry or a forecast reading the service writes on its own names
# as its machine. The desks' records keep theirs.
MACHINE = 'doit-service'

# How often the service takes a forecast unless told otherwise.
DEFAULT_FORECAST_INTERVAL = dt.timedelta(hours=4)

# How long a draw keeps answering `next`. Long enough to survive deciding what to
# do, short enough that coming back after a task gives a fresh draw. Re-running
# inside it is the common case, and a reshuffle there reads as the tool having
# changed its mind.
DEFAULT_DRAW_LIFETIME = dt.timedelta(minutes=15)


class Unconfigured(RuntimeError):
    """A variable the service cannot start without is unset or unreadable."""


def required_env(name: str) -> str:
    value = os.environ.get(name, '').strip()
    if not value:
        raise Unconfigured(f'{name} is unset; the deployment renders it into the environment the service reads')
    return value


def optional_env(name: str) -> str:
    return os.environ.get(name, '').strip()


def interval_env(name: str, default: dt.timedelta) -> dt.timedelta:
    text = optional_env(name)
    if not text:
        return default
    interval = window.span(text, 'mhd')
    if not interval:
        raise Unconfigured(f'{name}={text!r} is not an interval; write a whole number and one of m, h or d, like 4h')
    return interval


@dataclass(frozen=True)
class DatabaseLogin:
    """A login to the store's Postgres, as the cluster's Secrets `postgres-app` and `postgres` hold it.

    The service signs in as the database's app role, which holds no DDL. The
    migrations sign in as its owner. Each Secret sets the same five variables.
    """

    host: str
    port: int
    username: str
    password: str
    database: str

    @classmethod
    def from_environment(cls) -> DatabaseLogin:
        port = required_env('POSTGRES_PORT')
        if not port.isdigit():
            raise Unconfigured(f'POSTGRES_PORT={port!r} is not a port; a Service link sets a URL here unless enableServiceLinks is false')
        return cls(
            host=required_env('POSTGRES_HOST'),
            port=int(port),
            username=required_env('POSTGRES_USERNAME'),
            password=required_env('POSTGRES_PASSWORD'),
            database=required_env('POSTGRES_DB'),
        )

    def url(self) -> sa.URL:
        return sa.URL.create(
            'postgresql+psycopg', username=self.username, password=self.password, host=self.host, port=self.port, database=self.database
        )


@dataclass(frozen=True)
class AppSettings:
    """One app read with a client-credentials token of the service's own.

    `client_id` is the identity provider's client the app admits, compiled in
    because the app's scope table names it. `secret` is empty where the
    deployment has not supplied one, and `missing` then names the variable.
    """

    name: str
    url: str
    client_id: str
    secret: str
    scopes: tuple[str, ...]
    url_variable: str
    secret_variable: str

    @property
    def missing(self) -> str:
        unset = [name for name, value in ((self.url_variable, self.url), (self.secret_variable, self.secret)) if not value]
        return ', '.join(unset)


@dataclass(frozen=True)
class GitHubSettings:
    """doit's own GitHub App, which reads pull requests and repository metadata on every installation."""

    client_id: str = ''
    private_key: str = ''

    @property
    def missing(self) -> str:
        unset = [
            name
            for name, value in (('DOIT_API_GITHUB_CLIENT_ID', self.client_id), ('DOIT_API_GITHUB_PRIVATE_KEY', self.private_key))
            if not value
        ]
        return ', '.join(unset)


@dataclass(frozen=True)
class ClickHouseSettings:
    """A ClickHouse account granted `SELECT` on `otel.desk_reports` and `gold.hours_with_claude_by_day`, and nothing else."""

    url: str = ''
    user: str = ''
    password: str = ''

    @property
    def missing(self) -> str:
        variables = (
            ('DOIT_API_CLICKHOUSE_URL', self.url),
            ('DOIT_API_CLICKHOUSE_USER', self.user),
            ('DOIT_API_CLICKHOUSE_PASSWORD', self.password),
        )
        return ', '.join(name for name, value in variables if not value)


def app_settings(name: str, client_id: str, scopes: tuple[str, ...]) -> AppSettings:
    prefix = f'DOIT_API_{name.upper().replace("-", "_")}'
    return AppSettings(
        name=name,
        url=optional_env(f'{prefix}_URL').rstrip('/'),
        client_id=client_id,
        secret=optional_env(f'{prefix}_CLIENT_SECRET'),
        scopes=scopes,
        url_variable=f'{prefix}_URL',
        secret_variable=f'{prefix}_CLIENT_SECRET',
    )


# Each app's client and the scopes it is asked for: every read the service
# makes of that app, and each write it passes on for a person.
LIFE_SCOPES = (
    'life.overview.read',
    'life.habits.read',
    'life.tasks.read',
    'life.books.read',
)
LEARNING_SCOPES = ('learning.overview.read', 'learning.completed.read')
MESO_SCOPES = ('meso.cycles.read', 'meso.review.read', 'meso.feedback.read')
NOMAD_SCOPES = ('nomad.overview.read',)
PROJECTS_SCOPES = ('projects.items.read',)
SLATE_SCOPES = ('slate.records.read',)
PRODUCER_SCOPES = ('producer.plan.read',)
INGESTION_SCOPES = ('ingestion.review.read', 'ingestion.review.place')
CONTENT_LIBRARY_SCOPES = ('content-library.lists.read',)
FLEET_SCOPES = ('fleet.inbox.counts.read', 'fleet.quiz-answers.read', 'fleet.warehouse.skill-runs.read')


@dataclass(frozen=True)
class BrowserLoginSettings:
    """The page's login: the provider's confidential client doit-web, which pybrowserlogin logs a browser in as.

    It is off where no secret is set, so the service starts before the provider
    registers the client. Off, no login route is mounted and only a token is admitted.
    """

    client_id: str = WEB_CLIENT_ID
    client_secret: str = ''

    @property
    def on(self) -> bool:
        return bool(self.client_secret)


@dataclass(frozen=True)
class Settings:
    """Everything the service reads, resolved once at startup.

    `public_url` is the address clients reach this API at, with no trailing
    slash. Its RFC 9728 metadata names it as `resource`, and a CLI refuses the
    document unless that equals the URL it fetched it for.
    """

    issuer: str
    public_url: str
    database: DatabaseLogin
    forecast_interval: dt.timedelta = DEFAULT_FORECAST_INTERVAL
    draw_lifetime: dt.timedelta = DEFAULT_DRAW_LIFETIME
    apps: dict[str, AppSettings] = field(default_factory=dict)
    github: GitHubSettings = GitHubSettings()
    clickhouse: ClickHouseSettings = ClickHouseSettings()
    # The warehouse relay ships to this OTLP logs URL. Empty keeps every change in the outbox.
    warehouse_logs_url: str = ''
    browser_login: BrowserLoginSettings = BrowserLoginSettings()
    client_id_prefix: str = CLIENT_ID_PREFIX
    service_client_id_prefix: str = SERVICE_CLIENT_ID_PREFIX

    @property
    def browser_login_redirect_url(self) -> str:
        return self.public_url + BROWSER_LOGIN_CALLBACK_PATH

    @classmethod
    def from_environment(cls) -> Settings:
        return cls(
            issuer=required_env('DOIT_API_ISSUER'),
            public_url=required_env('DOIT_API_PUBLIC_URL').rstrip('/'),
            database=DatabaseLogin.from_environment(),
            forecast_interval=interval_env('DOIT_API_FORECAST_INTERVAL', DEFAULT_FORECAST_INTERVAL),
            draw_lifetime=interval_env('DOIT_API_DRAW_LIFETIME', DEFAULT_DRAW_LIFETIME),
            apps={
                'life': app_settings('life', 'life-svc-doit', LIFE_SCOPES),
                'learning': app_settings('learning', 'learning-svc-doit', LEARNING_SCOPES),
                'meso': app_settings('meso', 'meso-svc-doit', MESO_SCOPES),
                'nomad': app_settings('nomad', 'nomad-svc-doit', NOMAD_SCOPES),
                'projects': app_settings('projects', 'projects-svc-doit', PROJECTS_SCOPES),
                'slate': app_settings('slate', 'slate-svc-doit', SLATE_SCOPES),
                'producer': app_settings('producer', 'producer-svc-doit', PRODUCER_SCOPES),
                'ingestion': app_settings('ingestion', 'ingestion-svc-doit', INGESTION_SCOPES),
                'fleet': app_settings('fleet', 'fleet-svc-doit', FLEET_SCOPES),
                'content-library': app_settings('content-library', 'content-library-svc-doit', CONTENT_LIBRARY_SCOPES),
            },
            github=GitHubSettings(
                client_id=optional_env('DOIT_API_GITHUB_CLIENT_ID'),
                private_key=optional_env('DOIT_API_GITHUB_PRIVATE_KEY'),
            ),
            clickhouse=ClickHouseSettings(
                url=optional_env('DOIT_API_CLICKHOUSE_URL').rstrip('/'),
                user=optional_env('DOIT_API_CLICKHOUSE_USER'),
                password=optional_env('DOIT_API_CLICKHOUSE_PASSWORD'),
            ),
            warehouse_logs_url=optional_env('DOIT_API_WAREHOUSE_LOGS_URL'),
            browser_login=BrowserLoginSettings(
                client_id=optional_env('DOIT_API_WEB_CLIENT_ID') or WEB_CLIENT_ID,
                client_secret=optional_env('DOIT_API_WEB_CLIENT_SECRET'),
            ),
        )


# Fixed rather than configurable, because the image's EXPOSE and HEALTHCHECK name it too.
# The deployment chooses the published port.
LISTEN_PORT = 8080
