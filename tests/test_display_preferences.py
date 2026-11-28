"""Display preferences affect cached dates immediately, without app restarts."""
import datetime
import json
from unittest.mock import Mock

import pytest
from starlette.requests import Request
from starlette.responses import Response

from medusa.app import app
from medusa.server.api.v2.config import ConfigHandler, DataGenerator
from medusa.server.api.v2.schedule import ScheduleHandler
from medusa.tv.series import Series


def test_time_preset_updates_backend_without_seconds(app_config):
    app_config('TIME_PRESET', '%I:%M %p')
    app_config('TIME_PRESET_W_SECONDS', '%I:%M:%S %p')
    assert ConfigHandler.patches['layout.timeStyle'].patch(app, '%H:%M:%S')
    assert app.TIME_PRESET == '%H:%M'
    assert DataGenerator.data_layout()['timeStyle'] == '%H:%M:%S'


def test_remove_from_client_is_read_back(app_config):
    app_config('_REMOVE_FROM_CLIENT', True)
    assert DataGenerator.data_search()['general']['removeFromClient'] is True


@pytest.mark.parametrize('property_name', ['prev_airdate', 'next_airdate'])
def test_cached_airdate_is_converted_using_current_setting(monkeypatch, property_name):
    instant = datetime.datetime(2026, 11, 28, 23, tzinfo=datetime.timezone.utc)
    series = Mock()
    getattr(series, '_' + property_name).return_value = instant
    converter = Mock(side_effect=[instant, instant.astimezone(datetime.timezone(datetime.timedelta(hours=2)))])
    monkeypatch.setattr('medusa.tv.series.sbdatetime.convert_to_setting', converter)
    first = getattr(Series, property_name).fget(series)
    second = getattr(Series, property_name).fget(series)
    assert first.hour == 23
    assert second.hour == 1
    assert converter.call_count == 2


@pytest.mark.parametrize('paused, expected', [('false', False), ('0', False), ('1', True), ('true', True)])
def test_schedule_preserves_timezone_instead_of_reparsing_display_text(monkeypatch, paused, expected):
    episode = dict.fromkeys(['airdate', 'airs', 'name', 'description', 'indexer_id', 'indexer', 'network',
                             'paused', 'qualityValue', 'series_slug', 'show_name', 'status', 'tvdbid',
                             'weekday', 'runtime', 'externals'], '')
    episode.update(season=1, episode=1, localAirTime='2026-11-29T01:00:00+02:00',
                   airdate='2026-11-29', airs='1:00 AM')
    coming = Mock(return_value={'today': [episode]})
    monkeypatch.setattr('medusa.server.api.v2.schedule.ComingEpisodes.get_coming_episodes', coming)
    request = Request({'type': 'http', 'query_string': ('paused=' + paused).encode()})
    response = ScheduleHandler(request, Response()).get()
    assert json.loads(response.body)['today'][0]['localAirTime'] == episode['localAirTime']
    assert coming.call_args.args[-1] is expected
