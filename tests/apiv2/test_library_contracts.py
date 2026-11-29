"""Library contracts describe actual serializer output without altering it."""
from pydantic import TypeAdapter
import pytest

from medusa.queues.show_queue import ShowQueueActions, ShowQueueItem
from medusa.server.api.v2.library_contracts import (
    CONTRACTS, EpisodeResponse, SeriesResponse, ShowQueueResponse,
)
from medusa.server.api.v2.series_projection import build_series_projections
from tests.apiv2.test_episode_memory import episode_library as episode_library
from tests.apiv2.test_series_projection import library as library


@pytest.mark.parametrize('detailed', [False, True])
def test_series_schema_accepts_real_projection_without_inventing_fields(library, detailed):
    projections = build_series_projections(library.shows, detailed=detailed)
    for show in library.shows:
        payload = show.to_json(detailed=detailed, projection=projections[(show.indexer, show.series_id)])
        parsed = SeriesResponse.model_validate(payload)
        assert parsed.model_dump(exclude_unset=True) == payload
        assert ('size' in payload) == detailed
        assert ('searchTemplates' in payload['config']) == detailed


@pytest.mark.parametrize('detailed', [False, True])
def test_episode_schema_accepts_real_serialization(episode_library, detailed):
    episodes, _ = episode_library.show.get_episode_page(limit=10, offset=0)
    for episode in episodes:
        payload = episode.to_json(detailed=detailed)
        assert EpisodeResponse.model_validate(payload).model_dump(exclude_unset=True) == payload


def test_empty_show_queue_payload_has_explicit_common_fields():
    queue_item = ShowQueueItem(ShowQueueActions.ADD, None)
    payload = queue_item.to_json
    assert ShowQueueResponse.model_validate(payload).model_dump(exclude_unset=True) == payload


def test_contract_names_are_unique_and_valid_for_client_generation():
    names = [value['operation_id'] for value in CONTRACTS.values()]
    assert len(names) == len(set(names))
    assert all(name.isidentifier() and not name.endswith(('_0', '_1', '_2')) for name in names)


def test_bulk_episode_patch_and_binary_asset_have_distinct_wire_contracts():
    bulk = CONTRACTS['EpisodeHandler', 'PATCH', 0]
    assert set(bulk['responses']) == {207}
    assert TypeAdapter(bulk['responses'][207]['model']).validate_python({'s01e01': {'status': 404}})['s01e01'].status == 404
    asset = CONTRACTS['SeriesAssetHandler', 'GET', 1]['responses'][200]
    assert 'model' not in asset
    assert asset['content'] == {'image/*': {'schema': {'type': 'string', 'format': 'binary'}}}
    assert set(CONTRACTS['SeriesHandler', 'DELETE', 1]['responses']) == {204}


def test_query_schema_defaults_match_controller_defaults():
    collection = CONTRACTS['EpisodeHandler', 'GET', 0]['openapi_extra']['parameters']
    detail = CONTRACTS['EpisodeHandler', 'GET', 1]['openapi_extra']['parameters']
    collection = {field['name']: field['schema'] for field in collection}
    detail = {field['name']: field['schema'] for field in detail}
    assert collection['detailed']['default'] is False
    assert detail['detailed']['default'] is True
    assert collection['page']['default'] == 1
    assert collection['limit']['maximum'] == 1000
    assert collection['sort']['default'] == 'airDate'
    alias_queries = CONTRACTS['AliasHandler', 'GET', 0]['openapi_extra']['parameters']
    assert 'episodetemplate' in {field['name'] for field in alias_queries}
    assert 'seasontemplate' not in {field['name'] for field in alias_queries}
