# coding=utf-8
"""Exercise adapter-specific JSON formats without contacting trackers."""

from copy import deepcopy
from importlib import import_module

import pytest


TITLE = 'Example.S01E02.1080p-GROUP'
URL = 'https://example.test/download/42'
HASH = '0123456789ABCDEF0123456789ABCDEF01234567'
DATE = '2026-12-02 12:00:00'
# Each row models the provider's wire format, not the normalized result.
CASES = {
    'ncore': (dict(release_name=TITLE, download_url=URL, seeders=5, leechers=2, size=1024), 'results', 'seeders', URL),
    'bitcannon': (
        dict(title=TITLE, infoHash=HASH, swarm=dict(seeders=5, leechers=2), size=1024),
        'torrents',
        'swarm.seeders',
        'magnet:?xt=urn:btih:' + HASH,
    ),
    'danishbits': (
        dict(release_name=TITLE, download_url=URL, seeders=5, leechers=2, size=1, publish_date=DATE, freeleech=True),
        'results',
        'seeders',
        URL,
    ),
    'norbits': (
        dict(name=TITLE, id=42, seeders=5, leechers=2, size=1024),
        'data.torrents',
        'seeders',
        'https://norbits.net/download.php?id=42&passkey=secret',
    ),
    'privatehd': (
        dict(file_name=TITLE, download=URL, seed=5, leech=2, file_size=1024, created_at=DATE),
        'data',
        'seed',
        URL,
    ),
    'theoldschool': (
        dict(
            type='torrent',
            attributes=dict(
                name=TITLE, download_link=URL, seeders=5, leechers=2, size=1024, created_at=DATE, freeleech='100%'
            ),
        ),
        'data',
        'attributes.seeders',
        URL,
    ),
    'xthor': (dict(name=TITLE, download_link=URL, seeders=5, leechers=2, size=1024), 'torrents', 'seeders', URL),
    'hdbits': (
        dict(name=TITLE, id=42, seeders=5, leechers=2, size=1024, added=DATE),
        'data',
        'seeders',
        'https://hdbits.org/download.php?id=42&passkey=secret',
    ),
    'eztv': (
        dict(title=TITLE, magnet_url=URL, seeds=5, peers=2, size_bytes=1024, date_released_unix=1796212800),
        'torrents',
        'seeds',
        URL,
    ),
    'torrentleech': (
        dict(name=TITLE, fid=42, filename='example.torrent', seeders=5, leechers=2, size=1024, addedTimestamp=DATE),
        'torrentList',
        'seeders',
        'https://www.torrentleech.org/download/42/example.torrent',
    ),
    'torrentday': (
        dict(name=TITLE, t=42, seeders=5, leechers=2, size=1024, ctime=1796212800, **{'download-multiplier': 0}),
        '',
        'seeders',
        'https://torrentday.it/download.php/42/' + TITLE + '.torrent',
    ),
    'btn': (
        dict(ReleaseName=TITLE, DownloadURL=URL, Seeders=5, Leechers=2, Size=1024, Time=1796212800),
        'btn',
        'Seeders',
        URL,
    ),
}


def payload(name, rows):
    path = CASES[name][1]
    if path == 'btn':
        return {str(i): row for i, row in enumerate(rows)}
    result = deepcopy(rows)
    for key in reversed(path.split('.')) if path else []:
        result = {key: result}
    if name == 'danishbits':
        result['total_results'] = len(rows)
    return result


def make_adapter(name):
    provider = type(import_module('medusa.providers.torrent.json.' + name).provider)()
    provider.passkey = 'secret'
    if name == 'torrentday':
        provider.urls = {'download': 'https://torrentday.it/download.php/'}
    return name, provider


@pytest.fixture(params=CASES)
def adapter(request):
    return make_adapter(request.param)


@pytest.fixture(params=[name for name in CASES if name != 'btn'])
def http_adapter(request):
    return make_adapter(request.param)


@pytest.mark.parametrize('mode', ['RSS', 'Episode'])
def test_parse_normalizes_wire_fields(adapter, mode):
    name, provider = adapter
    row, _, _, expected_url = CASES[name]
    provider.minseed = 5
    results = provider.parse(payload(name, [deepcopy(row)]), mode)
    assert len(results) == 1
    item = results[0]
    assert item['title'] == TITLE
    assert item['link'] == expected_url
    assert item['size'] == (1048576 if name == 'danishbits' else 1024)
    assert (item['seeders'], item['leechers']) == (5, 2)
    if name in ['hdbits', 'privatehd', 'torrentleech', 'eztv', 'torrentday', 'btn']:
        assert item['pubdate'].isoformat() == '2026-12-02T12:00:00+00:00'
    if name in ['danishbits', 'theoldschool']:
        assert item['pubdate'].isoformat() == '2026-12-02T13:00:00+01:00'


@pytest.mark.parametrize('mode', ['RSS', 'Episode'])
def test_minseed_rejects_only_below_boundary(adapter, mode):
    name, provider = adapter
    row, _, seed_path, _ = CASES[name]
    low = deepcopy(row)
    target = low
    keys = seed_path.split('.')
    for key in keys[:-1]:
        target = target[key]
    target[keys[-1]] = 4
    provider.minseed = 5
    results = provider.parse(payload(name, [low, deepcopy(row)]), mode)
    assert len(results) == 1
    assert results[0]['seeders'] == 5


def test_empty_search_results(adapter):
    name, provider = adapter
    assert provider.parse(payload(name, []), 'RSS') == []


def test_bad_row_does_not_hide_following_valid_release(adapter):
    name, provider = adapter
    bad = {'type': 'torrent'} if name == 'theoldschool' else {}
    results = provider.parse(payload(name, [bad, deepcopy(CASES[name][0])]), 'Episode')
    assert len(results) == 1
    assert results[0]['title'] == TITLE


@pytest.mark.parametrize(
    'name,field,paid',
    [
        ('danishbits', 'freeleech', False),
        ('theoldschool', 'freeleech', '50%'),
        ('torrentday', 'download-multiplier', 1),
    ],
)
def test_freeleech_filter_keeps_only_completely_free_downloads(name, field, paid):
    provider = type(import_module('medusa.providers.torrent.json.' + name).provider)()
    provider.urls['download'] = 'https://example.test/'
    provider.freeleech = True
    free = deepcopy(CASES[name][0])
    charged = deepcopy(free)
    (charged['attributes'] if name == 'theoldschool' else charged)[field] = paid
    assert len(provider.parse(payload(name, [charged, free]), 'Episode')) == 1


def test_hdbits_auth_error_stops_alias_searches(requests_mock):
    provider = type(import_module('medusa.providers.torrent.json.hdbits').provider)()
    provider.username, provider.passkey = 'test-user', 'test-key'
    endpoint = requests_mock.post(provider.urls['search'], json={'status': 5, 'message': 'Invalid credentials'})
    assert provider.search({'Episode': ['Example', 'Alternative']}) == []
    assert endpoint.call_count == 1


@pytest.mark.parametrize('body,status', [('', 200), ('not json', 200), ('unavailable', 503)])
def test_hdbits_unavailable_or_invalid_json_is_not_a_result(requests_mock, body, status):
    provider = type(import_module('medusa.providers.torrent.json.hdbits').provider)()
    provider.username, provider.passkey = 'test-user', 'test-key'
    requests_mock.post(provider.urls['search'], text=body, status_code=status)
    assert provider.search({'RSS': ['']}) == []


@pytest.mark.parametrize('mode', ['RSS', 'Episode'])
def test_search_transport_and_normalized_results(http_adapter, requests_mock, monkeypatch, mode):
    from requests_mock import ANY
    from types import SimpleNamespace

    name, provider = http_adapter
    monkeypatch.setattr(provider, 'login', lambda: True)
    provider.username, provider.api_key, provider._token = 'test-user', 'test-key', 'test-token'
    provider.series = SimpleNamespace(externals={'imdb_id': 'tt1234567'}, is_anime=False)
    provider.max_pages = 1
    if name == 'xthor':
        monkeypatch.setattr('medusa.providers.torrent.json.xthor.sleep', lambda _: None)
    body = payload(name, [deepcopy(CASES[name][0])])
    if name == 'xthor':
        body['user'] = {'can_leech': True}
    method = 'POST' if name in {'norbits', 'hdbits'} else 'GET'
    endpoint = requests_mock.register_uri(method, ANY, json=body)
    results = provider.search({mode: ['Example S01E02' if mode == 'Episode' else '']})
    assert len(results) == 1
    assert results[0]['title'] == TITLE
    assert endpoint.call_count == 1
    if name == 'privatehd':
        assert endpoint.last_request.headers['Authorization'] == 'Bearer test-token'
    if mode == 'Episode':
        if method == 'POST':
            assert endpoint.last_request.json()['search'] == 'Example S01E02'
        elif name == 'torrentleech':
            assert '/query/Example%20S01E02/' in endpoint.last_request.url
        else:
            key = {'ncore': 'mire', 'bitcannon': 'q', 'theoldschool': 'name', 'torrentday': 'q', 'eztv': 'imdb_id'}.get(
                name, 'search'
            )
            expected = '1234567' if name == 'eztv' else 'example+s01e02' if name == 'torrentday' else 'example s01e02'
            assert endpoint.last_request.qs[key] == [expected]


@pytest.mark.parametrize('body', ['', 'not json'])
def test_json_search_does_not_treat_bad_responses_as_results(http_adapter, requests_mock, monkeypatch, body):
    from requests_mock import ANY

    name, provider = http_adapter
    monkeypatch.setattr(provider, 'login', lambda: True)
    provider.username, provider.api_key, provider._token = 'test-user', 'test-key', 'test-token'
    if name == 'xthor':
        monkeypatch.setattr('medusa.providers.torrent.json.xthor.sleep', lambda _: None)
    requests_mock.register_uri(ANY, ANY, text=body)
    assert provider.search({'RSS': ['']}) == []


@pytest.mark.parametrize('bad', [None, [], 'invalid row'])
def test_non_object_json_row_does_not_abort_remaining_results(adapter, bad):
    name, provider = adapter
    results = provider.parse(payload(name, [bad, deepcopy(CASES[name][0])]), 'Episode')
    assert len(results) == 1
    assert results[0]['title'] == TITLE
    assert results[0]['link'] == CASES[name][3]


def test_invalid_seed_count_does_not_abort_remaining_results(adapter):
    name, provider = adapter
    provider.minseed = 1
    bad = deepcopy(CASES[name][0])
    keys = CASES[name][2].split('.')
    target = bad
    for key in keys[:-1]:
        target = target[key]
    target[keys[-1]] = None
    results = provider.parse(payload(name, [bad, deepcopy(CASES[name][0])]), 'Episode')
    assert len(results) == 1
    assert results[0]['title'] == TITLE
    assert results[0]['seeders'] == 5


@pytest.mark.parametrize('empty', [{'error': 'Temporarily unavailable'}, {'total_results': 0}])
def test_danishbits_error_or_zero_results_does_not_hide_next_alias(empty, requests_mock):
    name, provider = make_adapter('danishbits')
    endpoint = requests_mock.get(provider.urls['search'], [{'json': empty}, {'json': payload(name, [CASES[name][0]])}])
    results = provider.search({'Episode': ['Example', 'Alias']})
    assert len(results) == 1
    assert results[0]['title'] == TITLE
    assert [r.qs['search'] for r in endpoint.request_history] == [['example'], ['alias']]


@pytest.mark.parametrize('identifier', [None, ''])
def test_hdbits_requires_torrent_id_before_building_download_url(identifier):
    name, provider = make_adapter('hdbits')
    bad = dict(CASES[name][0], id=identifier)
    results = provider.parse(payload(name, [bad, CASES[name][0]]), 'Episode')
    assert len(results) == 1
    assert results[0]['link'] == CASES[name][3]
