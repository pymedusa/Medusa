# coding=utf-8
"""Tests for medusa/indexers/imdb/api.py."""
from __future__ import unicode_literals

from datetime import date
from types import SimpleNamespace

from imdbpie.exceptions import ImdbAPIError

from medusa.indexers.exceptions import IndexerShowIncomplete, IndexerUnavailable
from medusa.indexers.imdb.api import Imdb

from mock.mock import MagicMock

import pytest

from requests import Session


@pytest.fixture
def imdb_api():
    """Return an Imdb indexer whose session and imdbpie client are mocked out."""
    indexer = Imdb(session=MagicMock())
    indexer.imdb_api = MagicMock()
    return indexer


def test_get_episodes_does_not_scrape_imdb_html(imdb_api):
    """Get episode details from the imdb api only, never by scraping imdb.com.

    IMDb answers scripted requests to /title/{imdb_id}/episodes with a 403, and an
    empty WAF challenge when a browser user agent is used, so scraping it can only
    log a warning and waste a request per season on every show update.
    """
    # Given
    imdb_api.imdb_api.get_title_episodes.return_value = {
        'seasons': [{
            'season': 1,
            'episodes': [{
                'season': 1,
                'episode': 1,
                'id': '/title/tt0000002/',
                'title': 'Pilot',
                'year': 2023,
            }],
        }],
    }
    imdb_api.imdb_api.get_title_episodes_detailed.return_value = {'episodes': []}

    # When
    imdb_api._get_episodes(1, detailed=True)

    # Then
    assert not imdb_api.config['session'].get.called
    imdb_api.imdb_api.get_title_episodes_detailed.assert_called_once_with(imdb_id='tt0000001', season=1, limit=None)


@pytest.fixture
def season_update_api(imdb_api, monkeypatch):
    """Provide an IMDb library show with no locally stored episodes."""
    imdb_api.indexer = 10
    show = MagicMock()
    show.get_all_episodes.return_value = []
    monkeypatch.setattr('medusa.indexers.imdb.api.Show.find_by_id', MagicMock(return_value=show))
    return imdb_api


def test_empty_seasons_returns_requested_show_entry(season_update_api):
    """A valid empty response must include the requested ID with no season updates."""
    season_update_api.imdb_api.get_title_episodes.return_value = {'seasons': []}
    cache = MagicMock()

    assert season_update_api.get_last_updated_seasons([29713007], cache=cache) == {29713007: []}
    season_update_api.imdb_api.get_title_episodes.assert_called_once_with('tt29713007')
    cache.set_last_update_season.assert_not_called()


@pytest.mark.parametrize('response', [None, {}, [], 'invalid', {'seasons': None}, {'seasons': {}}, {'seasons': ''}])
def test_incomplete_season_response_raises_indexer_error(season_update_api, response):
    """Incomplete responses must not be reported as successfully checked shows."""
    season_update_api.imdb_api.get_title_episodes.return_value = response
    cache = MagicMock()

    with pytest.raises(IndexerUnavailable, match='invalid season data'):
        season_update_api.get_last_updated_seasons([29713007], cache=cache)
    cache.set_last_update_season.assert_not_called()


def test_empty_show_does_not_omit_other_requested_shows(season_update_api):
    """Return one result per requested show, including the show with no seasons."""
    season_update_api.imdb_api.get_title_episodes.side_effect = [
        {'seasons': []},
        {'seasons': [{'season': 1, 'episodes': [{'season': 1, 'episode': 1}]}]},
    ]

    assert season_update_api.get_last_updated_seasons([29713007, 123], cache=MagicMock()) == {29713007: [], 123: [1]}


def test_imdb_checks_importable_episode_numbers(imdb_api, show_update_cache, monkeypatch):
    """Unnumbered and duplicate listings cannot be imported as additional episodes."""
    episode = SimpleNamespace(season=1, episode=1, airdate=date(2026, 12, 1))
    show = MagicMock()
    show.get_all_episodes.return_value = [episode]
    monkeypatch.setattr('medusa.indexers.imdb.api.Show.find_by_id', MagicMock(return_value=show))
    monkeypatch.setattr('medusa.schedulers.show_updater.time.time', lambda: 1800000000)
    show_update_cache.set_last_update_season(10, 123, 1)
    episodes = [{'season': 1, 'episode': 1}, {'season': 1, 'episode': 1}, {'season': 1}]
    imdb_api.imdb_api.get_title_episodes.return_value = {'seasons': [{'season': 1, 'episodes': episodes}]}

    assert imdb_api.get_last_updated_seasons([123], cache=show_update_cache) == {123: []}
    episodes.append({'season': 1, 'episode': 2})
    assert imdb_api.get_last_updated_seasons([123], cache=show_update_cache) == {123: [1]}


def test_imdb_api_failure_has_show_context_without_response_body(season_update_api):
    season_update_api.imdb_api.get_title_episodes.side_effect = ImdbAPIError('403 private response')
    with pytest.raises(IndexerUnavailable, match='tt0472954') as error:
        season_update_api.get_last_updated_seasons([472954], cache=MagicMock())
    assert 'private response' not in str(error.value)


GRAPHQL = 'https://api.graphql.imdb.com/'
SERIES = {
    'id': 'tt0903747', 'titleType': {'id': 'tvSeries', 'canHaveEpisodes': True},
    'titleText': {'text': 'Breaking Bad'}, 'releaseYear': {'year': 2008},
    'countriesOfOrigin': {'countries': [{'id': 'US'}]}, 'runtime': {'seconds': 2880},
}


def connection(*nodes):
    """Build the aliased connection returned by IMDbPie GraphQL queries."""
    return {'total': len(nodes), 'edges': [{'node': node} for node in nodes]}


def title_response(title=SERIES, **fields):
    """Wrap a GraphQL title for requests-mock."""
    return {'json': {'data': {'title': dict(title, **fields)}}}


def distributor(name, region, year, *labels, company_id=None):
    """Return an IMDb company credit with its distribution territory and attributes."""
    return {
        'category': {'id': 'distribution'}, 'company': {'id': company_id, 'companyText': {'text': name}},
        'countries': [{'id': region}], 'yearsInvolved': {'year': year},
        'attributes': [{'text': label} for label in labels],
    }


@pytest.mark.parametrize('labels, expected', [
    (['original broadcast', 'TV'], 'NBC'),
    (['original airing', 'TV'], 'NBC'),
    (['original airing', 'rerun', 'TV'], None),
    (['original broadcast', 'video'], None),
    (['TV'], None),
    (['VOD', 'video'], None),
])
def test_imdb_network_uses_domestic_broadcast_credit(requests_mock, labels, expected):
    """A series-only lookup requires an explicit original broadcast."""
    response = requests_mock.post(GRAPHQL, [
        title_response(),
        title_response(conn=connection()),
        title_response(conn=connection(
            distributor('Foreign network', 'GB', 2008, 'original airing', 'TV', company_id='co003'),
            distributor('NBC', 'US', 2008, *labels, company_id='co001'),
            distributor('Other', 'US', 2009, 'TV'),
        )),
    ])

    show = Imdb(session=Session())._get_show_by_id(903747)['series']

    assert show.get('network') == expected
    assert show['firstaired'] == 2008
    assert show['runtime'] == 48
    assert response.call_count == 3
    assert 'companyCredits(' in response.last_request.json()['query']


def paired_network(requests_mock, series, series_credits, pilot_credits):
    """Read the series and S01E01 credits through the bundled client."""
    pilot = {'id': 'tt8162428', 'titleType': {'id': 'tvEpisode'}, 'titleText': {'text': 'Pilot'}}
    requests_mock.post(GRAPHQL, [
        title_response(series), title_response(series, conn=connection(*series_credits)),
        title_response(pilot), title_response(pilot, conn=connection(*pilot_credits)),
    ])
    return Imdb(session=Session())._original_network(series['id'], {pilot['id']})


def test_imdb_network_uses_premiere_year_tv_credit(requests_mock):
    """Chernobyl has two origins, a US premiere on HBO, a UK broadcaster and later VOD."""
    series = dict(SERIES, id='tt7366338', titleText={'text': 'Chernobyl'}, releaseYear={'year': 2019},
                  countriesOfOrigin={'countries': [{'id': 'US'}, {'id': 'GB'}]})
    credits = [
        distributor('Sky Atlantic', 'GB', 2019, 'TV', company_id='co0329071'),
        distributor('Home Box Office (HBO)', 'US', 2019, 'TV', company_id='co0008693'),
    ]
    streaming = distributor('HBO Max', 'US', 2020, 'VOD', 'video', company_id='co002')
    result = paired_network(requests_mock, series, credits + [streaming], credits)
    assert result == {'network': 'Home Box Office (HBO)', 'network_inferred': True}


@pytest.mark.parametrize('level, series_label, pilot_label, outcome', [
    ('DEBUG', 'original broadcast', 'TV', 'explicit series credit'),
    ('DEBUG', 'TV', 'original airing', 'explicit pilot credit'),
    ('DEBUG', 'TV', 'TV', 'matching series and pilot TV credits'),
    ('DEBUG', 'TV', 'rerun', 'pilot excluded non-original broadcast'),
    ('DEBUG', 'season 2', 'TV', 'series excluded later season'),
    ('DEBUG', 'video', 'TV', 'series excluded video/VOD'),
    ('INFO', 'TV', 'TV', None),
])
def test_imdb_network_debug_summary(requests_mock, imdb_warnings, level, series_label, pilot_label, outcome):
    """Log one decision per lookup at debug level without dumping the credits."""
    imdb_warnings.set_level(level, logger='medusa.indexers.imdb.api')
    series = [distributor('AMC', 'US', 2008, 'TV', series_label, company_id='co001')]
    pilot = [distributor('AMC', 'US', 2008, 'TV', pilot_label, company_id='co001')]
    paired_network(requests_mock, SERIES, series, pilot)
    messages = [record.getMessage() for record in imdb_warnings.records if 'IMDb network' in record.getMessage()]
    if not outcome:
        assert not messages
        return
    assert len(messages) == 1
    assert 'Breaking Bad (tt0903747) [US, 2008]' in messages[0] and outcome in messages[0]
    assert 'companyCredits' not in messages[0] and 'co001' not in messages[0]


@pytest.mark.parametrize('labels', [
    ['TV', 'rerun'], ['TV', 'TV Re-air'], ['TV', 'Banned'], ['TV', 'syndication'],
    ['TV', 'original airing', 'repeats'], ['TV', 'original airing, rerun'], ['video'], ['VOD', 'video'],
])
def test_imdb_network_ignores_inconclusive_credits(requests_mock, labels):
    """Repeating an ineligible credit on the pilot does not make it a broadcaster."""
    credits = [distributor('A', 'US', 2008, *labels, company_id='co001')]
    assert not paired_network(requests_mock, SERIES, credits, credits)


@pytest.mark.parametrize('name', ['King World Productions', 'TV Distribution', 'Syndication'])
def test_imdb_network_skips_distribution_companies(requests_mock, name):
    """A syndicated show can credit the same distributor twice and call it the original broadcast."""
    series = [distributor(name, 'US', 2008, 'TV', company_id='co001')]
    pilot = [distributor(name, 'US', 2008, 'TV', 'original broadcast', company_id='co001')]
    assert not paired_network(requests_mock, SERIES, series, pilot)


@pytest.mark.parametrize('series_credits, pilot_credits, expected', [
    (connection(distributor('AMC', 'US', 2008, 'TV')), connection(distributor('AMC', 'US', 2008, 'TV')), None),
    (connection(distributor('AMC', 'US', 2008, 'TV', company_id='co001')), connection(), None),
    (connection(distributor('A', 'US', 2008, 'TV', company_id='co001'), distributor('B', 'US', 2008, 'TV', company_id='co002')),
     connection(distributor('B', 'US', 2008, 'TV', company_id='co002')), None),
    (connection(distributor('A', 'US', 2008, 'TV', company_id='co001')),
     connection(distributor('A', 'US', 2008, 'TV', company_id='co001'), distributor('B', 'US', 2008, 'TV', company_id='co002')), None),
    (connection(distributor('AMC', 'US', 2008, 'TV', company_id='co001')), None, None),
    (None, connection(distributor('AMC', 'US', 2008, 'original airing', 'TV', company_id='co001')), None),
    (connection(distributor('A', 'US', 2008, 'TV', company_id='co001')),
     connection(distributor('Other', 'US', 2008, 'original broadcast', 'TV', company_id='co002')), None),
    (connection(), connection(distributor('Distributor', 'US', 2008, 'TV', company_id='co001')), None),
    (connection(distributor('AMC', 'US', 2008, 'TV', company_id='co001')),
     connection(distributor('Alternate name', 'US', 2008, 'TV', company_id='co001')), 'AMC'),
    (connection(distributor('Same name', 'US', 2008, 'TV', company_id='co001')),
     connection(distributor('Same name', 'US', 2008, 'TV', company_id='co002')), None),
])
def test_imdb_network_compares_series_and_pilot(requests_mock, imdb_warnings, series_credits, pilot_credits, expected):
    """A pilot must confirm the series company even when IMDb marks it as an original broadcast."""
    imdb_warnings.set_level('DEBUG', logger='medusa.indexers.imdb.api')
    pilot = {
        'id': 'tt0959621', 'titleType': {'id': 'tvEpisode'}, 'titleText': {'text': 'Pilot'},
        'series': {'episodeNumber': {'seasonNumber': 1, 'episodeNumber': 1}},
    }
    episodes = title_response(episodes={'conn': connection(pilot)})
    requests_mock.post(GRAPHQL, [
        title_response(), title_response(conn=connection()), episodes, episodes,
        title_response(conn=series_credits),
        title_response(pilot), title_response(pilot, conn=pilot_credits),
    ])
    show = Imdb(session=Session())[903747]
    assert show.data.get('network') == expected
    assert bool(show.data.get('network_inferred')) == bool(expected and series_credits)
    if series_credits and len(series_credits['edges']) > 1:
        assert 'series has 2 competing TV companies' in imdb_warnings.text
    if pilot_credits and len(pilot_credits['edges']) > 1:
        assert 'pilot has 2 competing TV companies' in imdb_warnings.text


def test_imdb_network_requires_reliable_premiere_year(requests_mock, imdb_warnings):
    """Never infer a network from an errored release year, even when the response includes it."""
    imdb_warnings.set_level('DEBUG', logger='medusa.indexers.imdb.api')
    title = title_response()
    title['json']['errors'] = [{'path': ['title', 'releaseYear', 'year']}]
    credits = connection(distributor('AMC', 'US', 2008, 'TV', company_id='co001'))
    pilot = dict(SERIES, id='tt0959621')
    requests_mock.post(GRAPHQL, [title, title_response(conn=credits), title_response(pilot), title_response(pilot, conn=credits)])
    assert not Imdb(session=Session())._original_network(SERIES['id'], {pilot['id']})
    assert 'releaseYear.year' in imdb_warnings.text
    assert 'IMDb network for' not in imdb_warnings.text


@pytest.mark.parametrize('year, text, status', [
    (None, None, None),
    ({'year': 2008}, '', None),
    ({'year': 2008, 'endYear': None}, 'Updated description', None),
    ({'year': 2008, 'endYear': 2013}, 'Updated description', 'Ended'),
])
def test_partial_imdb_series_keeps_unknown_status_and_maps_overview(requests_mock, year, text, status):
    """A start year alone cannot establish the current status of the show."""
    requests_mock.post(GRAPHQL, [
        title_response(releaseYear=year, countriesOfOrigin=None, plot={'plotText': {'plainText': text}}),
        title_response(conn=connection()),
    ])
    show = Imdb(session=Session())._get_show_by_id(903747)['series']
    assert show.get('status') == status
    assert show.get('overview') == text


def test_imdb_failed_indexer_fields_do_not_create_an_update(requests_mock, imdb_warnings):
    """Successful siblings survive without inferring an ongoing show from a failed end year."""
    partial = title_response(countriesOfOrigin=None, plot={'plotText': {'plainText': 'Unreliable'}})
    partial['json']['errors'] = [
        {'path': ['title', 'titleText']}, {'path': ['title', 'releaseYear', 'endYear']}, {'path': ['title', 'plot', 'plotText']},
    ]
    requests_mock.post(GRAPHQL, [partial, title_response(conn=connection())])
    show = Imdb(session=Session())._get_show_by_id(903747)['series']
    assert 'status' not in show and 'overview' not in show and 'seriesname' not in show
    assert show['runtime'] == 48
    assert show['firstaired'] == 2008
    assert len(imdb_warnings.records) == 1
    assert 'plot.plotText, releaseYear.endYear, titleText' in imdb_warnings.text


@pytest.mark.parametrize('path, expected', [
    (['plots', 'edges', 0, 'node', 'author'], 'Outline'),
    (['plot', 'plotText', 'plainText'], 'Outline'),
    (['plots', 'edges', 0, 'node', 'plotText', 'plainText'], 'Primary'),
])
def test_partial_plot_only_discards_the_failed_source(requests_mock, imdb_warnings, path, expected):
    """Preserve the usable outline when one of the two plot sources fails."""
    partial = title_response(plot={'plotText': {'plainText': 'Primary'}},
                             plots=connection({'plotType': 'OUTLINE', 'plotText': {'plainText': 'Outline'}}))
    partial['json']['errors'] = [{'path': ['title'] + path}, {'path': ['title', 'releaseYear', 'endYear']}]
    requests_mock.post(GRAPHQL, [partial, title_response(conn=connection())])
    client = Imdb(session=Session())
    show = client._get_show_by_id(903747, include_network=False)['series']
    assert show['overview'] == expected
    assert show['firstaired'] == 2008
    assert 'status' not in show
    assert len(imdb_warnings.records) == 1


def test_graphql_episodes_and_first_episode_network(requests_mock):
    """Use the pilot's explicit credit and import only precise dates and available ratings."""
    pilot = {
        'id': 'tt0959621', 'titleText': {'text': 'Pilot'}, 'titleType': {'id': 'tvEpisode'},
        'series': {'series': SERIES, 'episodeNumber': {'seasonNumber': 1, 'episodeNumber': 1}},
    }
    second = dict(pilot, id='tt1054724', titleText={'text': 'Second'},
                  series={'series': SERIES, 'episodeNumber': {'seasonNumber': 1, 'episodeNumber': 2}})
    episodes = connection(pilot, second)
    detailed = connection(
        dict(pilot, releaseDate={'year': 2008, 'month': 1, 'day': 20}, ratingsSummary={'aggregateRating': 9.0, 'voteCount': 100},
             plot={'plotText': {'plainText': 'Pilot description'}}),
        dict(second, releaseDate={'year': 2008, 'month': 1}, ratingsSummary={'aggregateRating': None, 'voteCount': 0},
             plot={'plotText': {'plainText': ''}}),
        dict(second, id='tt9999999', releaseDate={'year': 2009, 'month': 2, 'day': 2}, ratingsSummary={'aggregateRating': 3}),
        dict(second, series={'episodeNumber': {'seasonNumber': 1}}, ratingsSummary={'aggregateRating': 5.5}),
        dict(second, series={'episodeNumber': {'seasonNumber': 1, 'episodeNumber': 3}}, ratingsSummary={'aggregateRating': 6.0}),
    )
    response = requests_mock.post(GRAPHQL, [
        title_response(plot={'plotText': {'plainText': 'Series description'}}),
        title_response(conn=connection({'year': 2008, 'month': 1, 'day': 20, 'country': {'id': 'US'}})),
        title_response(episodes={'conn': episodes}),
        title_response(episodes={'conn': detailed}),
        title_response(conn=connection(distributor('AMC', 'US', 2008, 'TV', company_id='co0019701'))),
        title_response(pilot),
        title_response(pilot, conn=connection(
            distributor('AMC', 'US', 2008, 'original airing', 'TV', company_id='co0019701'),
            distributor('IFC', 'US', 2008, 'TV', company_id='co0046530'),
        )),
    ])

    session = Session()
    client = Imdb(session=session)
    show = client[903747]

    assert client.imdb_api.session is session
    assert show.data['network'] == 'AMC'
    assert not show.data.get('network_inferred')
    assert show.data['overview'] == 'Series description'
    assert show.data['firstaired'] == '2008-01-20'
    assert set(show[1]) == {1, 2}
    assert show[1][1]['firstaired'] == '2008-01-20'
    assert show[1][1]['rating'] == 9.0
    assert show[1][1]['votes'] == 100
    assert show[1][1]['overview'] == 'Pilot description'
    assert show[1][2]['overview'] == ''
    assert show[1][2]['votes'] == 0
    assert 'firstaired' not in show[1][2]
    assert 'rating' not in show[1][2]
    assert response.last_request.json()['variables']['id'] == pilot['id']
    assert 'companyCredits(' in response.last_request.json()['query']
    assert 'includeSeasons: ["1"]' in response.request_history[3].json()['query']


def test_imdb_distinguishes_empty_and_missing_episode_data(requests_mock):
    """Only a successful empty listing can complete an updater check."""
    requests_mock.post(GRAPHQL, [
        title_response(),
        title_response(episodes={'conn': connection()}),
        title_response(episodes=None),
    ])
    client = Imdb(session=Session())
    assert client._episode_seasons(SERIES['id']) == []
    with pytest.raises(IndexerUnavailable):
        client._episode_seasons(SERIES['id'])


def test_imdb_skips_incomplete_artwork_and_keeps_localized_poster(requests_mock):
    """A missing dimension must not discard other language-matched artwork."""
    poster = {'id': 'rm123', 'type': 'poster', 'width': 700, 'height': 1000,
              'url': 'https://example.com/poster._V1_.jpg', 'languages': [{'id': 'en'}],
              'names': [None, {}], 'titles': [{}, None]}
    response = requests_mock.post(GRAPHQL, [
        title_response(),
        title_response(conn=connection(dict(poster, height=None), poster)),
    ])
    client = Imdb(session=Session())
    client._parse_images(903747)
    assert client.shows[903747].data['poster'] == poster['url']
    assert 'languages { id }' in response.last_request.json()['query']


@pytest.mark.parametrize('credits, expected', [
    ([distributor('A', 'US', 2008, 'Original Airing', 'TV', company_id='co001'),
      distributor('B', 'US', 2009, 'original airing', 'TV', company_id='co002')], 'A'),
    ([distributor('A', 'US', 2008, 'original airing', 'TV', company_id='co001'),
      distributor('B', 'US', 2008, 'original broadcast', 'TV', company_id='co002')], None),
    ([distributor('A', 'US', None, 'original airing', 'TV', company_id='co001')], None),
    ([distributor('Later', 'US', 2013, 'original airing', 'seasons 6-10', 'TV', company_id='co001')], None),
    ([distributor('Later', 'US', 2008, 'original airing', 'seasons 2-3', 'TV', company_id='co001')], None),
    ([distributor('First', 'US', 2008, 'original airing', 'season 1-5', 'TV', company_id='co001')], 'First'),
    ([distributor('Syndication', 'US', 2008, 'original airing', 'TV', company_id='co001')], None),
    ([distributor('A', 'US', 2008, 'original airing', 'TV')], None),
])
def test_original_network_needs_one_premiere_credit(requests_mock, credits, expected):
    """Ignore undated and ambiguous credits instead of picking a network by order."""
    requests_mock.post(GRAPHQL, [title_response(), title_response(conn=connection(*credits))])
    assert Imdb(session=Session())._original_network(SERIES['id']).get('network') == expected


@pytest.mark.parametrize('reported_error', [False, True])
def test_missing_imdb_title_identity_blocks_metadata(requests_mock, reported_error):
    """Never accept a title whose ID is absent or reported as unreliable."""
    response = title_response()
    if reported_error:
        response['json']['errors'] = [{'path': ['title', 'id']}]
    else:
        response['json']['data']['title']['id'] = None
    requests_mock.post(GRAPHQL, [response])
    with pytest.raises(IndexerUnavailable):
        Imdb(session=Session())._get_show_by_id(903747, include_network=False)
    assert requests_mock.call_count == 1


def test_null_principal_does_not_block_title_metadata(requests_mock, imdb_warnings):
    """Keep the title even if IMDb cannot resolve an optional principal credit."""
    response = title_response(principalCredits=[{'category': {'id': 'cast'}, 'credits': [None]}],
                              moreLikeThisTitles=connection({'id': None}), soundtrack=connection({'text': 'Song'}),
                              latestTrailer={'id': 'vi123', 'playbackURLs': [None]}, episodes={'seasons': [None]})
    response['json']['errors'] = [{'path': ['title', 'principalCredits', 0, 'credits', 0]}]
    requests_mock.post(GRAPHQL, [response])
    title = Imdb(session=Session()).imdb_api.get_title(SERIES['id'])
    assert title['base']['title'] == 'Breaking Bad'
    assert 'principalCredits.credits' in imdb_warnings.text


def test_partial_cast_keeps_named_actors(requests_mock, imdb_warnings):
    """A missing name must not block valid cast members or abort the show import."""
    partial = {'name': {'id': 'nm0000001', 'nameText': None}, 'category': {'id': 'actor'}}
    actor = {'name': {'id': 'nm0000002', 'nameText': {'text': 'Example'}}, 'category': {'id': 'actor'},
             'characters': [{'name': 'Walter'}]}
    response = title_response(conn=connection(partial, actor))
    response['json']['errors'] = [{'path': ['title', 'conn', 'edges', 0, 'node', 'name', 'nameText']}]
    requests_mock.post(GRAPHQL, [title_response(), response])
    client = Imdb(session=Session())
    client._parse_actors(903747)
    actors = client[903747]._actors
    assert [(actor['id'], actor['name'], actor['role']) for actor in actors] == [('nm0000002', 'Example', 'Walter')]
    assert 'name.nameText' in imdb_warnings.text


def test_premiere_date_does_not_require_a_release_country(requests_mock, imdb_warnings):
    """A missing region does not invalidate a known date."""
    release = title_response(conn=connection({'year': 2008, 'month': 1, 'day': 20, 'country': None}))
    release['json']['errors'] = [{'path': ['title', 'conn', 'edges', 0, 'node', 'country', 'id']}]
    requests_mock.post(GRAPHQL, [title_response(), release])
    show = Imdb(session=Session())._get_show_by_id(903747, include_network=False)['series']
    assert show['firstaired'] == '2008-01-20'
    assert 'country.id' in imdb_warnings.text


def test_season_update_keeps_absolute_numbers_and_native_episode_fields(requests_mock, imdb_warnings):
    """A title error leaves episode identity, the still and the other season's numbering usable."""
    pilot = {'id': 'tt0959621', 'series': {'episodeNumber': {'seasonNumber': 1, 'episodeNumber': 1}}}
    episode = {'id': 'tt1054724', 'series': {'episodeNumber': {'seasonNumber': 2, 'episodeNumber': 1}},
               'primaryImage': {'url': 'https://example.com/still.jpg'}, 'titleText': None}
    listing = title_response(episodes={'conn': connection(pilot, episode)})
    listing['json']['errors'] = [{'path': ['title', 'episodes', 'conn', 'edges', 1, 'node', 'titleText', 'text']}]
    details = dict(episode, titleText={'text': 'Second season'}, primaryImage=None)
    requests_mock.post(GRAPHQL, [title_response(), listing, title_response(episodes={'conn': connection(details)})])
    client = Imdb(session=Session())
    client._set_show_data(903747, 'seriesname', 'Example')
    client._get_episodes(903747, aired_season=[2])
    show = client[903747]
    assert 1 not in show
    assert show[2][1]['absolute_number'] == 2
    assert show[2][1]['episodename'] == 'Second season'
    assert show[2][1]['filename'] == 'https://example.com/still.jpg'
    assert 'titleText.text' in imdb_warnings.text


def test_native_episode_details_are_not_cut_off_at_500(requests_mock):
    """The public IMDbPie default must not truncate a season Medusa already retrieved."""
    pages = [title_response()]
    for offset in (0, 250, 500):
        items = [{'id': 'tt{0:07d}'.format(i), 'series': {'episodeNumber': {'seasonNumber': 1, 'episodeNumber': i}}}
                 for i in range(offset + 1, min(offset + 251, 502))]
        page = dict(connection(*items), total=501, pageInfo={'hasNextPage': offset < 500, 'endCursor': str(offset)})
        pages.append(title_response(episodes={'conn': page}))
    requests_mock.post(GRAPHQL, pages)
    result = Imdb(session=Session()).imdb_api.get_title_episodes_detailed(SERIES['id'], 1, limit=None)
    assert len(result['episodes']) == 501
    assert result['episodes'][-1]['episode'] == 501


@pytest.mark.parametrize('method', ['_parse_images', '_parse_actors', '_get_show_by_id'])
def test_imdb_graphql_failure_reports_indexer_unavailable(requests_mock, method):
    """A rejected IMDb request should not mark a show as missing or expose the response."""
    requests_mock.post(GRAPHQL, status_code=403, text='private response')
    with pytest.raises(IndexerUnavailable) as error:
        getattr(Imdb(session=Session()), method)(903747)
    assert 'private response' not in str(error.value)


@pytest.mark.parametrize('failure', [
    {'status_code': 403, 'text': 'private response'},
    title_response(conn=None),
    title_response(conn={'total': 2, 'edges': []}),
    {'json': {'data': {'title': dict(SERIES, conn=connection(distributor('A', 'US', 2008, 'original airing')))},
              'errors': [{'path': ['title', 'conn', 'edges', 1, 'node', 'attributes'], 'message': 'private response'}]}},
])
def test_failed_network_lookup_warns_once_and_keeps_show(requests_mock, imdb_warnings, failure):
    """An incomplete lookup gets one warning without a duplicate debug decision."""
    imdb_warnings.set_level('DEBUG', logger='medusa.indexers.imdb.api')
    requests_mock.post(GRAPHQL, [title_response(), title_response(conn=connection()), failure])
    show = Imdb(session=Session())._get_show_by_id(903747)['series']
    assert show['seriesname'] == 'Breaking Bad'
    assert 'network' not in show
    assert 'IMDb network for' not in imdb_warnings.text
    warnings = [record.getMessage() for record in imdb_warnings.records if record.levelname == 'WARNING']
    assert len(warnings) == 1
    assert 'original network' in warnings[0]
    assert 'tt0903747' in warnings[0]
    assert 'private response' not in imdb_warnings.text
    if failure.get('json', {}).get('errors'):
        assert 'attributes' in warnings[0]


def test_partial_empty_episode_listing_is_not_a_success(requests_mock, imdb_warnings):
    """An error on the listing can produce an empty edge list even when episodes exist."""
    failed_listing = title_response(episodes={'conn': connection()})
    failed_listing['json']['errors'] = [{'path': ['title', 'episodes', 'conn']}]
    requests_mock.post(GRAPHQL, [title_response(), failed_listing])
    with pytest.raises(IndexerUnavailable):
        Imdb(session=Session())._episode_seasons(SERIES['id'])
    assert 'tt0903747' in imdb_warnings.text
    assert 'episodes' in imdb_warnings.text


@pytest.mark.parametrize('node', [None, {'id': None}, {'id': 'bad'}])
def test_episode_without_an_identity_is_not_a_complete_listing(requests_mock, node):
    """Without an IMDb ID the updater cannot prove what happened to a saved episode."""
    listing = {'edges': [{'node': node}]}
    requests_mock.post(GRAPHQL, [title_response(), title_response(episodes={'conn': listing})])
    with pytest.raises(IndexerUnavailable):
        Imdb(session=Session())._episode_seasons(SERIES['id'])


def test_incomplete_numbering_aborts_import_and_same_client_retries(requests_mock, imdb_warnings):
    """A lost episode number must not cause deletion of an episode missing from a partial import."""
    pilot = {
        'id': 'tt0959621', 'titleType': {'id': 'tvEpisode'}, 'titleText': {'text': 'Pilot'},
        'series': {'episodeNumber': {'seasonNumber': 1, 'episodeNumber': 1}},
    }
    broken = title_response(episodes={'conn': connection(dict(pilot, series={'episodeNumber': None}))})
    broken['json']['errors'] = [{'path': ['title', 'episodes', 'conn', 'edges', 0, 'node', 'series', 'episodeNumber']}]
    credits = title_response(conn=connection(distributor('AMC', 'US', 2008, 'original airing', 'TV', company_id='co0019701')))
    normal = title_response(episodes={'conn': connection(pilot)})
    detailed = title_response(episodes={'conn': connection(dict(pilot, releaseDate={'year': 2008, 'month': 1, 'day': 20}))})
    detailed['json']['errors'] = [{'path': ['title', 'episodes', 'conn', 'edges', 0, 'node', 'ratingsSummary']}]
    requests_mock.post(GRAPHQL, [
        title_response(), title_response(conn=connection()), broken,
        title_response(conn=connection()), normal, detailed, credits,
    ])
    client = Imdb(session=Session())
    with pytest.raises(IndexerUnavailable):
        client[903747]
    assert 903747 not in client.shows
    assert 'episodeNumber' in imdb_warnings.text

    show = client[903747]
    assert show[1][1]['id'] == 959621
    assert show[1][1]['firstaired'] == '2008-01-20'
    assert 'rating' not in show[1][1]
    assert 'ratingsSummary' in imdb_warnings.text


@pytest.mark.parametrize('bad_connection', [
    {'total': 2, 'edges': []},
    {'total': 0, 'edges': [], 'pageInfo': {'hasNextPage': True, 'endCursor': None}},
    None,
])
def test_failed_episode_details_do_not_finish_an_import(requests_mock, bad_connection):
    """A season with an incomplete second query must not be recorded as successfully refreshed."""
    requests_mock.post(GRAPHQL, [title_response(), title_response(episodes={'conn': bad_connection})])
    with pytest.raises(IndexerShowIncomplete):
        Imdb(session=Session())._get_episodes_detailed(SERIES['id'], 1)


def test_failed_origin_does_not_promote_a_secondary_country(requests_mock, imdb_warnings):
    """A secondary market is not an acceptable fallback when the first origin fails."""
    imdb_warnings.set_level('DEBUG', logger='medusa.indexers.imdb.api')
    title = title_response(countriesOfOrigin={'countries': [{'id': None}, {'id': 'GB'}]})
    title['json']['errors'] = [{'path': ['title', 'countriesOfOrigin', 'countries', 0, 'id']}]
    response = requests_mock.post(GRAPHQL, [title, title_response(conn=connection())])
    show = Imdb(session=Session())._get_show_by_id(903747)['series']
    assert 'network' not in show
    assert 'countriesOfOrigin' in imdb_warnings.text
    assert response.call_count == 2
    assert 'IMDb network for' not in imdb_warnings.text


def test_credit_lookup_can_use_intact_credits_when_artwork_fails(requests_mock, imdb_warnings):
    """An independent network decision is useful even when IMDb reports an image error."""
    imdb_warnings.set_level('DEBUG', logger='medusa.indexers.imdb.api')
    credits = title_response(conn=connection(distributor('AMC', 'US', 2008, 'original airing', 'TV', company_id='co0019701')))
    credits['json']['errors'] = [{'path': ['title', 'primaryImage', 'url']}]
    requests_mock.post(GRAPHQL, [title_response(), title_response(conn=connection()), credits])
    show = Imdb(session=Session())._get_show_by_id(903747)['series']
    assert show['network'] == 'AMC'
    assert 'primaryImage.url' in imdb_warnings.text
    assert 'explicit series credit' in imdb_warnings.text


@pytest.mark.parametrize('numbering, expected', [('unique', 'AMC'), ('duplicate', None), ('missing', None)])
def test_imdb_network_uses_only_one_listed_pilot_before_season_filtering(requests_mock, numbering, expected):
    """A season-two import can use a unique pilot without importing season one."""
    pilot = {
        'id': 'tt0959621', 'titleText': {'text': 'Pilot'}, 'titleType': {'id': 'tvEpisode'},
        'series': {'episodeNumber': {'seasonNumber': 1, 'episodeNumber': 1}},
    }
    later = dict(pilot, id='tt1054724', titleText={'text': 'Later'},
                 series={'episodeNumber': {'seasonNumber': 2, 'episodeNumber': 1}})
    listing = [pilot, later]
    if numbering == 'duplicate':
        listing.append(dict(pilot, id='tt0959622'))
    elif numbering == 'missing':
        listing[0] = dict(pilot, series={'episodeNumber': None})
    requests_mock.post(GRAPHQL, [
        title_response(),
        title_response(conn=connection()),
        title_response(episodes={'conn': connection(*listing)}),
        title_response(episodes={'conn': connection(later)}),
        title_response(conn=connection(distributor('AMC', 'US', 2008, 'TV', company_id='co0019701'))),
        title_response(pilot),
        title_response(pilot, conn=connection(distributor('AMC', 'US', 2008, 'original airing', 'TV', company_id='co0019701'))),
    ])
    client = Imdb(session=Session())
    client.config['limit_seasons'] = [2]
    show = client[903747]

    assert show.data.get('network') == expected
    assert 1 not in show and set(show[2]) == {1}
    requests = [call.json() for call in requests_mock.request_history]
    assert sum('query TitleEpisodes(' in request['query'] for request in requests) == 2
    checked = [request['variables']['id'] for request in requests if 'companyCredits(' in request['query']]
    assert checked == ([SERIES['id'], pilot['id']] if expected else [SERIES['id']])


@pytest.mark.parametrize('country, year', [('GB', 2008), ('US', 2009), ('US', None)])
def test_imdb_network_requires_primary_market_and_premiere_year(requests_mock, country, year):
    """Even matching TV credits cannot substitute a different market or year."""
    series = dict(SERIES, countriesOfOrigin={'countries': [{'id': 'US'}, {'id': 'GB'}]})
    credits = [distributor('A', country, year, 'TV', company_id='co001')]
    assert not paired_network(requests_mock, series, credits, credits)
