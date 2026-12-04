"""HTTP boundary checks for the server migration, without external services."""
import asyncio
import inspect
from concurrent.futures import ThreadPoolExecutor
from functools import wraps
from types import SimpleNamespace

from fastapi.testclient import TestClient

import httpx

from medusa import app
from medusa.server.api.v1 import core as v1
from medusa.server.api.v1.routing import create_v1_router
from medusa.server.api.v2.routing import create_api_router
from medusa.server.core import get_apiv2_controllers
from medusa.server.http import create_application
from medusa.server.web.core.authentication import create_auth_router
from medusa.server.web.core.base import WebPage
from medusa.server.web.core.token import create_token_router
from medusa.server.web.routing import create_page_router
from medusa.ws import Message
from medusa.ws.handler import WebSocketUIHandler, clients

import pytest


# Concrete public URLs, including nested resources that can be shadowed by
# generic series/history routes. Domain methods are replaced only at the final
# boundary so the real routing, dependencies and parameter binding still run.
API_PATHS = [
    ('PostProcessHandler', '/postprocess/abc-123'),
    ('ProvidersHandler', '/providers/example'),
    ('EpisodeHistoryHandler', '/history/tvdb123/episode/s01e01'),
    ('NotificationsHandler', '/notifications/test'),
    ('ScheduleHandler', '/schedule'),
    ('HistoryHandler', '/history/tvdb123'),
    ('SearchHandler', '/search/backlog'),
    ('GuessitHandler', '/guessit'),
    ('EpisodeHandler', '/series/tvdb123/episodes/s01e01'),
    ('SeriesMassEdit', '/massedit'),
    ('SeriesMassOperation', '/massupdate'),
    ('SeriesChangeIndexer', '/changeindexer'),
    ('SeriesOperationHandler', '/series/tvdb123/operation'),
    ('SeriesAssetHandler', '/series/tvdb123/asset/banner'),
    ('SeriesLegacyHandler', '/series/tvdb123/legacy/quality'),
    ('SeriesHandler', '/series/tvdb123'),
    ('ConfigHandler', '/config/general'),
    ('StatsHandler', '/stats/show'),
    ('InternalHandler', '/internal/search'),
    ('LogHandler', '/log/error'),
    ('AliasSourceOperationHandler', '/alias-source/xem/operation'),
    ('AliasSourceHandler', '/alias-source/local'),
    ('AliasHandler', '/alias/123'),
    ('SystemHandler', '/system/restart'),
    ('RecommendedHandler', '/recommended/imdb'),
]


@pytest.fixture
def routed_api(monkeypatch):
    monkeypatch.setattr(app, 'API_KEY', 'contract-key')
    calls = []

    def intercept(controller, name, original):
        @wraps(original)
        def invoke(self, *args, **kwargs):
            # Bind against the actual domain signature, including required
            # nested identifiers, without performing destructive operations.
            bound = inspect.signature(original).bind(self, *args, **kwargs)
            arguments = {key: value for key, value in bound.arguments.items() if key != 'self'}
            calls.append((controller.__name__, name, arguments))
            return self._ok(data={'controller': controller.__name__, 'method': name,
                                  'body': self.body.decode(), 'query': self.get_arguments('value')})
        return invoke

    controllers = get_apiv2_controllers()
    for controller in controllers:
        if controller.name == 'authenticate':
            continue
        for name in ('get', 'post', 'put', 'patch', 'delete'):
            if hasattr(controller, name):
                monkeypatch.setattr(controller, name, intercept(controller, name, getattr(controller, name)))
    application = create_application(gzip=True)
    application.include_router(create_api_router(controllers, '/medusa/api/v2'))
    return application, calls


@pytest.mark.parametrize('controller_name,path', API_PATHS)
def test_every_api_controller_authentication_and_dispatch(routed_api, controller_name, path):
    application, calls = routed_api
    controller = next(c for c in get_apiv2_controllers() if c.__name__ == controller_name)
    with TestClient(application) as client:
        for method in ('get', 'post', 'put', 'patch', 'delete'):
            if not hasattr(controller, method):
                continue
            for suffix in ('', '/'):
                url = '/medusa/api/v2' + path + suffix
                before = len(calls)
                assert client.request(method, url).status_code == 401
                assert len(calls) == before
                response = client.request(method, url + '?value=one&value=two',
                                          headers={'X-Api-Key': 'contract-key'}, content=b'{"value":"body"}')
                assert response.status_code == 200, (method, url, response.text)
                assert response.json() == {'controller': controller_name, 'method': method,
                                           'body': '{"value":"body"}', 'query': ['one', 'two']}
                assert calls[-1][:2] == (controller_name, method)
                assert response.headers['content-type'] == 'application/json; charset=UTF-8'


def test_api_inventory_covers_all_protected_controllers():
    assert {name for name, _ in API_PATHS} == {
        controller.__name__ for controller in get_apiv2_controllers()
        if getattr(controller, 'authentication_required', True)
    }


@pytest.mark.asyncio
async def test_v1_concurrent_requests_keep_their_own_context(monkeypatch):
    monkeypatch.setattr(app, 'API_KEY', 'contract-key')

    class Command:
        def __init__(self, args, kwargs):
            self.marker = kwargs['marker']

        def run(self):
            import time
            time.sleep(0.01)
            return {'argument': self.marker, 'request': self.rh.request.query_params['marker']}

    monkeypatch.setitem(v1.function_mapper, 'http-contract', Command)
    application = create_application()
    application.include_router(create_v1_router('/medusa'))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=application), base_url='http://test') as client:
        responses = await asyncio.gather(*[
            client.get('/medusa/api/v1/contract-key', params={'cmd': 'http-contract', 'marker': str(i)})
            for i in range(30)
        ])
    assert [r.json() for r in responses] == [{'argument': str(i), 'request': str(i)} for i in range(30)]
    assert not hasattr(Command, 'rh')


@pytest.mark.parametrize('multipart', [False, True])
def test_page_query_and_form_values_and_response_headers(monkeypatch, multipart):
    monkeypatch.setattr(app, 'WEB_USERNAME', '')
    monkeypatch.setattr(app, 'WEB_PASSWORD', '')

    class FormPage(WebPage):
        def save(self, value, other):
            self.response.headers['X-Result'] = 'saved'
            return {'value': value, 'other': other}

    application = create_application()
    application.include_router(create_page_router('/medusa', services=[('/form', FormPage)]))
    data = [('value', 'form-one'), ('value', 'form-two'), ('other', 'café')]
    with TestClient(application) as client:
        if multipart:
            response = client.post('/medusa/form/save?value=query', files=[(key, (None, value)) for key, value in data])
        else:
            response = client.post('/medusa/form/save?value=query',
                                   content='value=form-one&value=form-two&other=caf%C3%A9',
                                   headers={'Content-Type': 'application/x-www-form-urlencoded'})
        assert response.status_code == 200
        assert response.json() == {'value': ['query', 'form-one', 'form-two'], 'other': 'café'}
        assert response.headers['x-result'] == 'saved'


def test_background_notifications_reach_multiple_websockets(monkeypatch):
    monkeypatch.setattr(app, 'WEB_USERNAME', '')
    monkeypatch.setattr(app, 'WEB_PASSWORD', '')
    application = create_application()
    application.add_api_websocket_route('/medusa/ws/ui', WebSocketUIHandler.serve)
    with TestClient(application) as client:
        loop = client.portal.call(asyncio.get_running_loop)
        monkeypatch.setattr(app, 'instance', SimpleNamespace(web_server=SimpleNamespace(io_loop=loop)))
        with client.websocket_connect('/medusa/ws/ui') as first, client.websocket_connect('/medusa/ws/ui') as second:
            with ThreadPoolExecutor(max_workers=1) as executor:
                executor.submit(Message('notification', {'message': 'worker update'}).push).result(timeout=5)
            expected = {'event': 'notification', 'data': {'message': 'worker update'}}
            assert first.receive_json() == expected
            assert second.receive_json() == expected
        assert clients == []


def test_gzip_response_keeps_body_and_content_type(routed_api):
    application, _ = routed_api
    with TestClient(application) as client:
        response = client.post('/medusa/api/v2/massedit', content='x' * 2000,
                               headers={'X-Api-Key': 'contract-key', 'Accept-Encoding': 'gzip'})
        assert response.status_code == 200
        assert response.headers['content-encoding'] == 'gzip'
        assert response.headers['content-type'] == 'application/json; charset=UTF-8'
        assert response.json()['body'] == 'x' * 2000


def test_browser_session_token_and_api_authentication_work_together(routed_api, monkeypatch):
    application, _ = routed_api
    application.state.settings.update(cookie_secret='contract-cookie-secret', login_url='/medusa/login/')
    monkeypatch.setattr(app, 'WEB_USERNAME', 'alice')
    monkeypatch.setattr(app, 'WEB_PASSWORD', 'secret')
    monkeypatch.setattr(app, 'WEB_ROOT', '/medusa')
    monkeypatch.setattr(app, 'NOTIFY_ON_LOGIN', False)
    monkeypatch.setattr(app, 'ENCRYPTION_SECRET', 'a sufficiently long contract signing secret')
    application.include_router(create_auth_router('/medusa'))
    application.include_router(create_token_router('/medusa'))
    with TestClient(application, base_url='https://medusa.test', follow_redirects=False) as client:
        assert client.get('/medusa/token').status_code == 302
        response = client.post('/medusa/login', data={'username': 'alice', 'password': 'wrong'})
        assert 'set-cookie' not in response.headers
        assert client.get('/medusa/token').status_code == 302
        response = client.post('/medusa/login', data={'username': 'alice', 'password': 'secret', 'remember_me': '1'})
        cookie = response.headers['set-cookie'].lower()
        assert all(flag in cookie for flag in ('secure', 'httponly', 'samesite=lax', 'max-age=2592000'))
        token = client.get('/medusa/token').text
        assert client.get('/medusa/api/v2/series', headers={'X-Auth': 'Bearer ' + token}).status_code == 200
        assert client.get('/medusa/api/v2/series', auth=('alice', 'secret')).status_code == 200
        assert client.get('/medusa/api/v2/series', auth=('alice', 'wrong')).status_code == 401
        assert client.get('/medusa/api/v2/series?api_key=contract-key').status_code == 200
        client.get('/medusa/logout')
        assert client.get('/medusa/token').status_code == 302


def test_expired_browser_session_is_rejected(monkeypatch):
    from itsdangerous import TimestampSigner, URLSafeTimedSerializer
    monkeypatch.setattr(app, 'WEB_USERNAME', 'alice')
    monkeypatch.setattr(app, 'WEB_PASSWORD', 'secret')
    application = create_application(cookie_secret='contract-secret', login_url='/medusa/login/')
    application.include_router(create_token_router('/medusa'))
    with monkeypatch.context() as clock:
        clock.setattr(TimestampSigner, 'get_timestamp', lambda self: 1)
        cookie = URLSafeTimedSerializer('contract-secret', salt='medusa-session').dumps(
            {'name': app.SECURE_TOKEN, 'value': 'contract-key'})
    with TestClient(application, follow_redirects=False) as client:
        client.cookies.set(app.SECURE_TOKEN, cookie)
        assert client.get('/medusa/token').status_code == 302


@pytest.mark.parametrize('path', ['/history', '/history/tvdb123', '/history/tvdb123/episode/s01e01'])
def test_history_routes_serialize_real_database_rows(monkeypatch, tmp_path, create_tvshow, create_tvepisode, path):
    import sqlite3

    from medusa import db
    from medusa.common import DOWNLOADED
    from medusa.tv.episode import Episode

    monkeypatch.setattr(app, 'API_KEY', 'contract-key')
    show = create_tvshow(indexerid=123, name='HTTP Contract Show')
    episode = create_tvepisode(show, 1, 1)
    monkeypatch.setattr(app, 'showList', [show])
    monkeypatch.setattr(Episode, 'find_by_series_and_episode', lambda *args: episode)
    # Legacy test collection replaces DBConnection globally. Keep this real
    # database independent of that fixture and of the application's DB cache.
    connection = sqlite3.connect(str(tmp_path / 'http-history.db'), check_same_thread=False)
    connection.row_factory = sqlite3.Row

    def select(sql, parameters=None):
        return [dict(row) for row in connection.execute(sql, parameters or [])]

    monkeypatch.setattr(db, 'DBConnection', lambda: SimpleNamespace(select=select))
    connection.execute('CREATE TABLE history (date INTEGER, action INTEGER, quality INTEGER, '
                       'provider TEXT, version INTEGER, resource TEXT, size INTEGER, proper_tags TEXT, '
                       'indexer_id INTEGER, showid INTEGER, season INTEGER, episode INTEGER, '
                       'manually_searched INTEGER, info_hash TEXT, provider_type TEXT, '
                       'client_status INTEGER, part_of_batch INTEGER)')
    connection.execute('INSERT INTO history VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                       [20261204000000, DOWNLOADED, 0, 'ExampleGroup', 1, 'Show.S01E01.mkv', 1024, '',
                        1, 123, 1, 1, 0, '', 'nzb', None, 0])
    application = create_application()
    application.include_router(create_api_router(get_apiv2_controllers(), '/medusa/api/v2'))
    try:
        with TestClient(application) as client:
            response = client.get('/medusa/api/v2' + path, headers={'X-Api-Key': 'contract-key'})
            assert response.status_code == 200, response.text
            row = response.json()[0]
            assert row['series'] == 'tvdb123'
            assert row['season'] == row['episode'] == 1
            assert row['fileName'] == 'Show.S01E01.mkv'
            assert row['releaseGroup'] == 'ExampleGroup'
            if '/episode/' not in path:
                assert response.headers['x-pagination-page'] == '1'
    finally:
        connection.close()
