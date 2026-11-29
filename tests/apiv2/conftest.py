# coding=utf-8
"""Configuration for pytest."""
from __future__ import unicode_literals

from fastapi import FastAPI
from medusa.server.api.v2.router import build_api_router
from medusa.server.api.v2.contracts import configure_api_schema
from medusa.server.core import configure_api_errors, get_api_controllers
import pytest

from six import iteritems


TEST_API_KEY = 'myhiddenkey'

@pytest.fixture(scope='session')
def app():
    from medusa import app as medusa_app
    medusa_app.APP_VERSION = '0.0.0'
    application = FastAPI()
    configure_api_errors(application)
    configure_api_schema(application)
    application.include_router(build_api_router(get_api_controllers(), prefix=''))
    return application


@pytest.fixture
def auth_headers(app_config):
    username = app_config('WEB_USERNAME', 'user')
    password = app_config('WEB_PASSWORD', 'password')

    return dict(auth=(username, password))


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
