"""Operational schemas describe actual serializers without installing validators."""
import json

from fastapi import FastAPI
from pydantic import TypeAdapter
from starlette.requests import Request
from starlette.responses import Response

from medusa.queues.generic_queue import QueueItem
from medusa.server.api.v2 import operations_contracts as contracts
from medusa.server.api.v2.schedule import ScheduleHandler
from medusa.show.coming_episodes import ComingEpisodes
from medusa.show.recommendations.recommended import RecommendedShow


def test_all_contract_models_generate_valid_openapi_with_unique_names():
    app = FastAPI()
    names = []
    for (controller, verb, count), source in contracts.CONTRACTS.items():
        options = {key: value for key, value in source.items() if key not in ('body_model', 'body_optional')}
        names.append(options['operation_id'])
        app.add_api_route('/' + controller + '/' + str(count), lambda: None, methods=[verb], **options)
    schema = app.openapi()
    assert len(names) == len(set(names))
    assert 'HistoryEvent' in schema['components']['schemas']
    assert 'PerShowStatistics' in schema['components']['schemas']
    assert 'ProviderCacheResult' in schema['components']['schemas']
    assert contracts.CONTRACTS['StatsHandler', 'GET', 0]['operation_id'] == 'StatsHandler_get_0'


def test_schedule_schema_matches_controller_serialization(monkeypatch):
    row = dict(airdate=739000, airs='10:00 PM', localAirTime='2026-01-01T22:00:00+00:00',
               name='Pilot', description='', season=1, episode=1, indexer_id=12, indexer=1,
               network='Example', paused=0, qualityValue=4, series_slug='tvdb12', show_name='Example',
               status='Continuing', tvdbid=12, weekday=3, runtime='60', externals={'imdb': {'id': 'tt1234'}})
    monkeypatch.setattr(ComingEpisodes, 'get_coming_episodes', lambda *args: {'today': [row]})
    request = Request({'type': 'http', 'query_string': b''})
    response = ScheduleHandler(request, Response()).get()
    payload = json.loads(response.body)
    TypeAdapter(dict[str, list[contracts.ScheduledEpisode]]).validate_python(payload)
    assert payload['today'][0]['episodeSlug'] == 's01e01'


def test_recommendation_contract_preserves_tuple_trakt_and_nullable_library_slug():
    recommendation = RecommendedShow.__new__(RecommendedShow)
    for name, value in dict(source=1, cache_subfolder='source', series_id=12, title='Example',
                            mapped_indexer=None, mapped_indexer_name=None, mapped_series_id=None,
                            rating=0, votes=None, image_href=None, image_src=None, ids={}, is_anime=False,
                            show_in_list=None, subcat=None, genres=[], plot='').items():
        setattr(recommendation, name, value)
    wire = json.loads(json.dumps(recommendation.to_json()))
    parsed = contracts.RecommendedShow.model_validate(wire)
    assert parsed.trakt == [{'blacklisted': False}]
    assert parsed.showInLibrary is None


def test_queue_contract_accepts_live_and_completed_snapshots():
    item = QueueItem('isolated fixture')
    contracts.QueueSnapshot.model_validate(item.to_json)
    item.finish()
    contracts.QueueSnapshot.model_validate(item.history_snapshot().to_json)


def test_query_contract_preserves_wire_truthiness_and_json_encoding():
    spec = contracts.CONTRACTS['HistoryHandler', 'GET', 0]
    params = {entry['name']: entry for entry in spec['openapi_extra']['parameters']}
    assert params['compact']['schema']['type'] == 'string'
    assert 'non-empty' in params['last']['description']
    assert params['sort']['schema']['type'] == 'string'
    assert params['limit']['schema']['default'] == 50
    schedule = contracts.CONTRACTS['ScheduleHandler', 'GET', 0]
    categories = next(p for p in schedule['openapi_extra']['parameters'] if p['name'] == 'category[]')
    assert categories['explode'] is True
    assert categories['schema']['type'] == 'array'


def test_json_messages_empty_bodies_and_text_logs_are_distinct():
    search = contracts.CONTRACTS['SearchHandler', 'PUT', 1]
    assert search['responses'][202]['model'] is str
    assert search['body_optional'] is True
    assert 'model' not in contracts.CONTRACTS['LogHandler', 'POST', 0]['responses'][201]
    assert 'text/plain' in contracts.CONTRACTS['LogHandler', 'GET', 0]['responses'][200]['content']
    assert 'model' not in contracts.CONTRACTS['HistoryHandler', 'DELETE', 1]['responses'][204]


def test_provider_order_is_wrapped_in_object_and_internal_errors_allow_details():
    body = contracts.CONTRACTS['ProvidersHandler', 'POST', 0]['body_model']
    parsed = body.model_validate({'providers': [{'id': 'example', 'order': 0}]})
    assert parsed.providers[0]['id'] == 'example'
    contracts.OperationalError.model_validate({'error': {'showDir': '', 'error': 'missing information'}})
