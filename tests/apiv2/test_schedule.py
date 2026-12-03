# coding=utf-8
"""Regression coverage for schedule dates when the process locale changes."""

import _strptime
import json
from datetime import date, timedelta, timezone
from itertools import cycle
from unittest.mock import Mock

from medusa import network_timezones
from medusa.server.api.v2.schedule import ComingEpisodes

import pytest


@pytest.fixture
def schedule_data(monkeypatch):
    """Provide grouped episodes while retaining real date and time conversion."""
    monkeypatch.setattr(network_timezones, 'app_timezone', timezone(timedelta(hours=5, minutes=30)))
    monkeypatch.setattr(network_timezones, 'network_dict', {'Example': 'UTC'})
    get_episodes = Mock()
    monkeypatch.setattr(ComingEpisodes, 'get_coming_episodes', get_episodes)
    return get_episodes


@pytest.mark.gen_test
@pytest.mark.parametrize('changing_locale', [False, True])
@pytest.mark.parametrize('airdate,airs,expected_time', [
    ('2022-12-11', '9:00 PM', '21:00:00'),
    ('2024-02-29', '12:00 AM', '00:00:00'),
    ('2023-12-31', '12:00 PM', '12:00:00'),
    ('2024-01-01', '23:45', '23:45:00'),
])
async def test_schedule_dates(
        schedule_data, monkeypatch, http_client, create_url, auth_headers,
        changing_locale, airdate, airs, expected_time):
    """Keep valid schedule responses and dates even if locale initialization races."""
    episode = {
        'airdate': airdate, 'airs': airs, 'name': 'Episode title', 'description': 'Episode plot',
        'season': 1, 'episode': 2, 'indexer_id': 123, 'indexer': 1, 'network': 'Example',
        'paused': False, 'qualityValue': 4, 'series_slug': 'tvdb123', 'show_name': 'Example Show',
        'status': 'Continuing', 'tvdbid': 123, 'weekday': date.fromisoformat(airdate).weekday(),
        'runtime': 60, 'externals': {},
    }
    schedule_data.return_value = {'today': [episode], 'soon': []}

    if changing_locale:
        # Force a cache rebuild, then change the reported locale between the
        # start and end of Python's LocaleTime initialization, as in #11055.
        languages = [('en_US', 'UTF-8'), ('de_DE', 'UTF-8')]
        if _strptime._TimeRE_cache.locale_time.lang == languages[0]:
            languages.reverse()
        monkeypatch.setattr(_strptime, '_getlang', Mock(side_effect=cycle(languages)))

    response = await http_client.fetch(
        create_url('/schedule', **{'category[]': 'today'}), raise_error=False, **auth_headers
    )

    assert response.code == 200
    assert json.loads(response.body) == {
        'today': [{
            'airdate': airdate, 'airs': airs,
            'localAirTime': '{0}T{1}+05:30'.format(airdate, expected_time),
            'epName': 'Episode title', 'epPlot': 'Episode plot', 'season': 1, 'episode': 2,
            'episodeSlug': 's01e02', 'indexerId': 123, 'indexer': 1, 'network': 'Example',
            'paused': False, 'quality': 4, 'showSlug': 'tvdb123', 'showName': 'Example Show',
            'showStatus': 'Continuing', 'tvdbid': 123, 'weekday': episode['weekday'],
            'runtime': 60, 'externals': {},
        }],
        'soon': [],
    }
    schedule_data.assert_called_once_with(['today'], 'desc', True, False)


@pytest.mark.gen_test
async def test_empty_schedule(schedule_data, http_client, create_url, auth_headers):
    """Return empty categories when there are no matching episodes."""
    schedule_data.return_value = {'missed': []}
    response = await http_client.fetch(create_url('/schedule'), **auth_headers)
    assert response.code == 200
    assert json.loads(response.body) == {'missed': []}
