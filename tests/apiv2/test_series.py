# coding=utf-8
"""Test /show route."""
from __future__ import unicode_literals
import json

import pytest


@pytest.mark.anyio
async def test_show_get_no_series(http_client, create_url, auth_headers):
    # given
    url = create_url('/series')

    # when
    response = await http_client.get(url, **auth_headers)
    actual = json.loads(response.content)

    # then
    assert response.status_code == 200
    assert '1' == response.headers['X-Pagination-Page']
    assert '20' == response.headers['X-Pagination-Limit']
    assert '0' == response.headers['X-Pagination-Count']
    assert [] == actual
