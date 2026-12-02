# coding=utf-8
"""Configuration for pytest."""
from __future__ import unicode_literals

from medusa.server.core import get_apiv2_handlers
import pytest
import tornado.web

from six import iteritems


TEST_API_KEY = 'myhiddenkey'

@pytest.fixture(scope='session')
def app():
    from medusa import app as medusa_app
    medusa_app.APP_VERSION = '0.0.0'
    return tornado.web.Application(get_apiv2_handlers(''))


@pytest.fixture
def auth_headers(app_config):
    username = app_config('WEB_USERNAME', 'user')
    password = app_config('WEB_PASSWORD', 'password')

    return dict(auth_username=username, auth_password=password)


@pytest.fixture
def create_url(app_config, base_url):
    def create(url, **kwargs):
        api_key = app_config('API_KEY', TEST_API_KEY)
        params = dict(api_key=api_key)
        params.update(kwargs)
        q = '?' + ('&'.join(['{0}={1}'.format(k, v) for k, v in iteritems(params)])) if params else ''
        url = '{base}{url}{query}'.format(base=base_url, url=url, query=q)
        return url

    return create


@pytest.fixture
def perf_client(http_client):
    """Run migrated performance regressions through the real Tornado transport."""
    import json
    from types import SimpleNamespace
    from tornado.httputil import url_concat

    class Client:
        async def request(self, method, url, params=None, **kwargs):
            if params:
                url = url_concat(url, params)
            if 'json' in kwargs:
                kwargs['body'] = json.dumps(kwargs.pop('json'))
                kwargs.setdefault('headers', {})['Content-Type'] = 'application/json'
            response = await http_client.fetch(url, method=method, raise_error=False, **kwargs)
            return SimpleNamespace(status_code=response.code, content=response.body,
                                   text=response.body.decode(), headers=response.headers,
                                   json=lambda: json.loads(response.body))

        async def get(self, url, **kwargs):
            return await self.request('GET', url, **kwargs)

        async def patch(self, url, **kwargs):
            return await self.request('PATCH', url, **kwargs)

        async def delete(self, url, **kwargs):
            return await self.request('DELETE', url, **kwargs)

    return Client()
