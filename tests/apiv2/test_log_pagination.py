"""Log pagination bounds formatting without changing filters, tracebacks or raw exports."""
import json
from types import SimpleNamespace

from medusa.server.api.v2 import log as log_api
from medusa.server.api.v2.base import BaseRequestHandler

import pytest



def test_generator_pagination_stops_at_limit_and_closes_source():
    """Do not exhaust an infinite or expensive iterator to return one page."""
    controller = object.__new__(BaseRequestHandler)
    controller.request = SimpleNamespace(path='/items', query_arguments={})
    controller.get_argument = lambda key, default=None: {'limit': '3', 'page': '7'}.get(key, default)
    headers = {}
    controller.set_header = headers.__setitem__
    controller._ok = lambda data, headers: data
    produced = []
    closed = []

    def rows():
        try:
            number = 0
            while True:
                produced.append(number)
                yield {'number': number}
                number += 1
        finally:
            closed.append(True)

    response = controller._paginate(data_generator=rows)
    assert response == [{'number': 0}, {'number': 1}, {'number': 2}]
    assert produced == [0, 1, 2]
    assert closed == [True]
    assert 'page=8' in headers['Link']


@pytest.mark.gen_test
async def test_late_log_page_only_formats_requested_rows(monkeypatch, perf_client, create_url, auth_headers):
    """A late page passes a bounded output limit and formats exactly that page."""
    formatted = []
    options = []

    def read_loglines(**kwargs):
        options.append(kwargs)
        for number in range(10000):
            def to_json(number=number):
                formatted.append(number)
                return {'message': str(number), 'traceback': ['first', 'second']}
            yield SimpleNamespace(to_json=to_json)

    monkeypatch.setattr(log_api, 'read_loglines', read_loglines)
    response = await perf_client.get(create_url('/log', page=100, limit=50, query='needle'), **auth_headers)
    assert response.status_code == 200
    assert len(response.json()) == 50
    assert len(formatted) == 50
    assert options[0]['start_index'] == 4951
    assert options[0]['max_lines'] == 50
    assert response.json()[0]['traceback'] == ['first', 'second']


@pytest.mark.gen_test
async def test_log_filters_and_traceback_groups_remain_intact(perf_client, create_url, auth_headers, logger):
    """Filtering and reverse traversal retain complete exception records on later pages."""
    logger.info('Excluded normal line')
    for number in range(3):
        try:
            raise ValueError('failure {}'.format(number))
        except ValueError:
            logger.exception('Selected failure {}'.format(number))
    response = await perf_client.get(create_url('/log', page=2, limit=1, level='ERROR', query='Selected'), **auth_headers)
    assert response.status_code == 200
    record = response.json()[0]
    assert record['message'] == 'Selected failure 1'
    assert 'failure 1' in json.dumps(record)
    assert 'ValueError' in json.dumps(record)


@pytest.mark.gen_test
async def test_raw_log_export_keeps_existing_range(monkeypatch, perf_client, create_url, auth_headers):
    """The raw endpoint keeps its established export extent rather than JSON slicing."""
    options = []

    def read_loglines(**kwargs):
        options.append(kwargs)
        yield 'line one'
        yield 'traceback continuation'
        yield 'line two'

    monkeypatch.setattr(log_api, 'read_loglines', read_loglines)
    response = await perf_client.get(create_url('/log', raw='true', page=3, limit=2), **auth_headers)
    assert response.status_code == 200
    assert response.text == 'line one\ntraceback continuation\nline two'
    assert options[0]['start_index'] == 5
    assert options[0]['max_lines'] == 6
