"""The page's browser login, against pybrowserlogin's provider in the test process."""

import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient
from pybrowserlogin.sqlitestore import SCHEMA
from stand_ins import PUBLIC_URL
from stand_ins import TOKEN
from stand_ins import app_for
from stand_ins import connected_login

from doit_api.store import Store

CSRF = {'X-CSRF': '1'}
REVIEW = 'items:\n  stretch:\n    description: Stretch\n    cadence: 1w\n'


def logged_in_browser(store: Store) -> TestClient:
    """A browser that logged in to the service over `store` and landed back on the review document."""
    provider, login = connected_login(store)
    browser = TestClient(app_for(store, browser_login=login), base_url=PUBLIC_URL, follow_redirects=False)
    to_provider = browser.get('/api/auth/login', params={'return_to': '/documents/review'}).headers['location']
    landed = browser.get(provider.approve(to_provider))
    assert landed.headers.get('location') == '/documents/review', landed.text
    return browser


def save(browser: TestClient, text: str, version: str, headers: dict[str, str] = CSRF):
    return browser.put('/api/v1/documents/review', json={'text': text, 'version': version}, headers=headers)


def test_the_page_logs_in_and_edits_a_document_and_a_stale_version_is_refused(store):
    browser = logged_in_browser(store)
    template = browser.get('/api/v1/documents/review/template', headers=CSRF).json()

    saved = save(browser, REVIEW, template['version'])
    assert saved.status_code == 200, saved.text
    assert browser.get('/api/v1/documents/review', headers=CSRF).json()['edited_by'] == 'chris'

    stale = save(browser, REVIEW.replace('1w', '2w'), template['version'])
    assert stale.status_code == 409
    assert 'moved since this edit loaded it' in stale.json()['message']

    again = save(browser, REVIEW.replace('1w', '2w'), saved.json()['version'])
    assert again.status_code == 200, again.text

    assert save(browser, REVIEW, again.json()['version'], headers={}).status_code == 403
    with store.connect() as connection:
        shipped = connection.execute("SELECT count(*) FROM warehouse_outbox WHERE table_name LIKE 'browser_%'").fetchone()[0]
    assert shipped == 0, 'a session row reached the outbox'


def test_a_request_carrying_a_bearer_token_is_judged_on_the_token_alone_and_logout_ends_the_session(store):
    browser = logged_in_browser(store)

    beside_a_session = browser.get('/api/v1/documents', headers={**CSRF, 'Authorization': 'Bearer not-a-token'})
    assert beside_a_session.status_code == 401
    assert browser.get('/api/v1/documents', headers={'Authorization': f'Bearer {TOKEN}'}).status_code == 200

    assert browser.post('/api/auth/logout', headers=CSRF).status_code == 204
    assert browser.get('/api/v1/documents', headers=CSRF).status_code == 401


def columns_and_indexes(path: Path) -> dict[str, list]:
    connection = sqlite3.connect(path)
    try:
        return {
            table: [
                connection.execute(f'PRAGMA table_xinfo({table})').fetchall(),
                sorted(connection.execute(f"SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = '{table}'").fetchall()),
            ]
            for table in ('browser_login_attempts', 'browser_sessions')
        }
    finally:
        connection.close()


def test_the_login_tables_the_store_migrates_are_the_ones_the_pinned_pybrowserlogin_declares(tmp_path):
    """A release of the library that changes its tables fails here until a new migration in store.py moves them to it."""
    Store(tmp_path / 'doit.db')
    declared = sqlite3.connect(tmp_path / 'declared.db')
    declared.executescript(SCHEMA)
    declared.close()
    assert columns_and_indexes(tmp_path / 'doit.db') == columns_and_indexes(tmp_path / 'declared.db')
