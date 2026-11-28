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


@pytest.mark.anyio
async def test_add_show_passes_future_episode_status(http_client, create_url, auth_headers, monkeypatch):
    """The selected future status reaches the queue independently from existing episodes."""
    from types import SimpleNamespace
    from unittest.mock import Mock

    from medusa import app
    from medusa.tv.series import Series

    add_show = Mock(return_value=SimpleNamespace(to_json={'queued': True}))
    monkeypatch.setattr(Series, 'find_by_identifier', lambda identifier: None)
    monkeypatch.setattr(app, 'show_queue_scheduler', SimpleNamespace(action=SimpleNamespace(addShow=add_show)))
    response = await http_client.post(
        create_url('/series'),
        json={'id': {'tvmaze': 83}, 'options': {'status': 3, 'statusAfter': 7}},
        **auth_headers
    )
    assert response.status_code == 201
    assert add_show.call_args.kwargs['default_status'] == 3
    assert add_show.call_args.kwargs['default_status_after'] == 7
