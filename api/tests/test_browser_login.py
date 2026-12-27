"""The page's browser login, against pybrowserlogin's provider in the test process."""

from fastapi.testclient import TestClient
from stand_ins import PUBLIC_URL
from stand_ins import TOKEN
from stand_ins import app_for
from stand_ins import connected_login

from doit_api.store import BROWSER_LOGIN_TABLES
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


def test_a_browser_session_saves_a_document_as_its_person_needs_the_csrf_header_and_ships_no_login_row(store):
    browser = logged_in_browser(store)
    template = browser.get('/api/v1/documents/review/template', headers=CSRF).json()

    saved = save(browser, REVIEW, template['version'])
    assert saved.status_code == 200, saved.text
    assert browser.get('/api/v1/documents/review', headers=CSRF).json()['edited_by'] == 'chris'

    assert save(browser, REVIEW.replace('1w', '2w'), saved.json()['version'], headers={}).status_code == 403
    with store.connect() as connection:
        marks = ','.join('?' * len(BROWSER_LOGIN_TABLES))
        shipped = connection.execute(
            f'SELECT count(*) FROM warehouse_outbox WHERE table_name IN ({marks})', BROWSER_LOGIN_TABLES
        ).fetchone()[0]
    assert shipped == 0, 'a login row reached the outbox'


def test_a_request_carrying_a_bearer_token_is_judged_on_the_token_alone_and_logout_ends_the_session(store):
    browser = logged_in_browser(store)

    beside_a_session = browser.get('/api/v1/documents', headers={**CSRF, 'Authorization': 'Bearer not-a-token'})
    assert beside_a_session.status_code == 401
    assert browser.get('/api/v1/documents', headers={'Authorization': f'Bearer {TOKEN}'}).status_code == 200

    assert browser.post('/api/auth/logout', headers=CSRF).status_code == 204
    assert browser.get('/api/v1/documents', headers=CSRF).status_code == 401
