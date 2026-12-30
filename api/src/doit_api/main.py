"""The process: build the collaborators from the environment and serve.

`factory` is what uvicorn imports. `serve` is the console script the image runs,
so the container's command is one word and the drain settings live in code.

## Shutting down

uvicorn closes the listener on SIGTERM, waits for in-flight requests and exits 0.
`GRACEFUL_SHUTDOWN_SECONDS` bounds the wait, under the thirty an orchestrator
gives before SIGKILL. Each app call carries its own deadline, but the GitHub read
chains one call per installation and page, so a dashboard can outlast the drain.
A request still open when it ends is cut off, and the client sees no answer. The
forecast loop's thread, the warehouse relay's and the browser login's are daemons
and stop with the process. A change the relay had not shipped stays in the outbox
for the next start.
"""

from __future__ import annotations

import logging
import logging.config
from importlib.metadata import version

import uvicorn
from pyapiauth import LazyVerifier
from pybrowserlogin import Config
from pybrowserlogin import Connecting

from . import log_format
from . import warehouse_relay
from .app import create_app
from .computed_views import Views
from .forecasting import ForecastLoop
from .readers.apps import App
from .readers.declared_reads import Readers
from .readers.github import GitHub
from .settings import LISTEN_PORT
from .settings import USER_AGENT
from .settings import DatabaseLogin
from .settings import Settings
from .store import Store
from .store import release_head
from .store import upgrade

GRACEFUL_SHUTDOWN_SECONDS = 25

log = logging.getLogger(__name__)


def factory():
    """The production app, wired from `Settings.from_environment()`."""
    settings = Settings.from_environment()
    store = Store(settings.database.url())
    readers = Readers(
        {name: App(app, settings.issuer) for name, app in settings.apps.items()},
        GitHub(settings.github),
        settings.clickhouse,
    )
    views = Views(store, readers, draw_lifetime=settings.draw_lifetime)
    relay = None
    if settings.warehouse_logs_url:
        relay = warehouse_relay.WarehouseRelay(store, warehouse_relay.otlp_sender(version('doit'), settings.warehouse_logs_url))
    else:
        log.warning('warehouse_relay_off', extra={'reason': 'DOIT_API_WAREHOUSE_LOGS_URL is unset, so the outbox keeps every change'})
    browser_login = None
    if settings.browser_login.on:
        browser_login = Connecting(
            Config(
                issuer=settings.issuer,
                client_id=settings.browser_login.client_id,
                client_secret=settings.browser_login.client_secret,
                redirect_url=settings.browser_login_redirect_url,
                store=store.browser_logins(),
            )
        )
    else:
        log.warning('browser_login_off', extra={'reason': 'DOIT_API_WEB_CLIENT_SECRET is unset, so only a token is admitted'})
    return create_app(
        settings=settings,
        store=store,
        views=views,
        verifier=LazyVerifier(
            settings.issuer, settings.client_id_prefix, service_prefix=settings.service_client_id_prefix, user_agent=USER_AGENT
        ),
        forecast_loop=ForecastLoop(views, settings.forecast_interval),
        warehouse_relay=relay,
        browser_login=browser_login,
    )


def serve():
    config = log_format.config()
    logging.config.dictConfig(config)
    uvicorn.run(
        'doit_api.main:factory',
        factory=True,
        # Every interface inside the container. The deployment decides what
        # the published port is reachable from.
        host='0.0.0.0',
        port=LISTEN_PORT,
        log_config=config,
        proxy_headers=True,
        forwarded_allow_ips='*',
        timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_SECONDS,
    )


def migrate():
    """Run each migration this release holds against the database the POSTGRES_ variables name, signed in as its owner.

    The doit-migrate Job runs it from Secret postgres before the release serves.
    """
    logging.config.dictConfig(log_format.config())
    login = DatabaseLogin.from_environment()
    log.info('store_migrating', extra={'database': login.database, 'head': release_head()})
    upgrade(login.url())
    log.info('store_migrated', extra={'database': login.database, 'head': release_head()})
