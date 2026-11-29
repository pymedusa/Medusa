# coding=utf-8
"""Test /authentication route and authentication checks."""
from __future__ import unicode_literals

import json

import httpx

import pytest


@pytest.mark.anyio
async def test_no_api_key(http_client, create_url):
    # given
    expected = {'error': 'No authorization token.'}

    url = create_url('/log', api_key=None)

    # when
    response = await http_client.get(url)

    # then
    assert response.status_code == 401
    assert expected == json.loads(response.content)


@pytest.mark.anyio
async def test_bad_api_key(http_client, create_url):
    # given
    expected = {'error': 'No authorization token.'}

    url = create_url('/log', api_key='123')

    # when
    response = await http_client.get(url)

    # then
    assert response.status_code == 401
    assert expected == json.loads(response.content)


@pytest.mark.parametrize('password,submitted_password,expected_status', [
    ('password', 'password', 200),
    ('pass:word', 'pass:word', 200),
    ('pass:word:again', 'pass:word:again', 200),
    (':leading', ':leading', 200),
    ('trailing:', 'trailing:', 200),
    (':', ':', 200),
    ('@\'"#%%&/():\\', '@\'"#%%&/():\\', 200),
    ('p\u00e6ssw\u00f8rd:\u00e5', 'p\u00e6ssw\u00f8rd:\u00e5', 200),
    ('pass:word', 'pass', 401),
    ('pass:word', 'pass:wrong', 401),
])
@pytest.mark.anyio
async def test_basic_auth_password(http_client, create_url, app_config, password, submitted_password, expected_status):
    """Basic authentication preserves colons in passwords and rejects mismatches."""
    app_config('WEB_USERNAME', 'alice')
    app_config('WEB_PASSWORD', password)
    app_config('showList', [])
    url = create_url('/series', api_key=None)

    response = await http_client.request(
        'GET', url, auth=httpx.BasicAuth('alice', submitted_password)
    )

    assert response.status_code == expected_status
    if expected_status == 200:
        assert json.loads(response.content) == []
    else:
        assert json.loads(response.content) == {'error': 'Invalid user/pass.'}


@pytest.mark.anyio
@pytest.mark.parametrize('authorization', ['Basic !!!', 'Basic bm9jb2xvbg==', 'Basic /zo=', 'Basic '])
async def test_basic_auth_rejects_malformed_credentials(http_client, create_url, authorization):
    """Invalid base64, missing separators and invalid UTF-8 remain unauthorized."""
    response = await http_client.get(create_url('/series', api_key=None), headers={'Authorization': authorization})
    assert response.status_code == 401
