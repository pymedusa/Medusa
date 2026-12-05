"""Authenticated movie API integration with real SQLite and mocked TMDB HTTP."""

import json
import sqlite3
from types import SimpleNamespace

from configobj import ConfigObj

from medusa import app as medusa_app, db, logger
from medusa.common import Quality
from medusa.databases.main_db import AddMovieLibrary
from medusa.movies import config as movie_config
from medusa.movies.models import MovieMetadata
from medusa.movies.repository import MovieRepository
from medusa.server.api.v2 import movies

import pytest


@pytest.fixture
def library(tmp_path, monkeypatch, app_config):
    """Use a production repository and isolate the shared metadata client/config."""
    filename = str(tmp_path / 'movies.db')
    database = db.DBConnection(filename)
    database.action('CREATE TABLE db_version (db_version INTEGER, db_minor_version INTEGER)')
    database.action('INSERT INTO db_version VALUES (44, 19)')
    AddMovieLibrary(database).execute()
    repository = MovieRepository(database)
    monkeypatch.setattr(movies, 'MovieRepository', lambda: repository)
    monkeypatch.setattr(movies, '_client', None)
    monkeypatch.setattr(movies, '_client_token', None)
    app_config('MOVIE_TMDB_TOKEN', 'test-token')
    app_config('CONFIG_FILE', str(tmp_path / 'config.ini'))
    app_config('ENCRYPTION_VERSION', 2)
    app_config('ENCRYPTION_SECRET', 'test-movie-encryption-key')

    def save_config():
        configuration = ConfigObj()
        configuration.filename = medusa_app.CONFIG_FILE
        configuration['General'] = {}
        movie_config.save_token(configuration)
        configuration.write()

    app_config('instance', SimpleNamespace(save_config=save_config))
    monkeypatch.setattr(logger, 'censored_items', dict(logger.censored_items))
    monkeypatch.setattr(logger, 'censored', list(logger.censored))
    yield repository
    if movies._client is not None:
        movies._client.close()
    database.connection.close()
    db.db_cons.pop(filename, None)
    db.db_locks.pop(filename, None)


@pytest.fixture
def settings(tmp_path):
    """Use an existing folder and a valid movie quality policy."""
    return {'monitored': False, 'libraryRoot': str(tmp_path), 'quality': {'allowed': [Quality.FULLHDBLURAY], 'cutoff': None}}


@pytest.fixture
def metadata(requests_mock):
    """Mock network only, retaining the real session and response parser."""
    payload = {'id': 550, 'title': 'Fight Club', 'imdb_id': 'tt0137523', 'release_date': '1999-10-15', 'poster_path': '/poster.jpg'}
    requests_mock.get('https://api.themoviedb.org/3/movie/550', json=payload)
    requests_mock.get('https://api.themoviedb.org/3/search/movie', json={'results': [payload]})
    return payload


@pytest.mark.gen_test
@pytest.mark.parametrize('method,path,body', [
    ('GET', '/movies', None), ('GET', '/movies/search?title=Movie', None), ('GET', '/movies/config', None),
    ('POST', '/movies', '{}'), ('PATCH', '/movies/config', '{"accessToken":"other-token"}'), ('DELETE', '/movies/missing', None),
])
async def test_movie_routes_require_authentication(library, http_client, base_url, method, path, body):
    """Unauthorized callers cannot read the library, change config, or contact TMDB."""
    response = await http_client.fetch(base_url + path, method=method, body=body, raise_error=False)
    assert response.code == 401
    assert library.list() == []
    assert medusa_app.MOVIE_TMDB_TOKEN == 'test-token'


@pytest.mark.gen_test
async def test_authenticated_search_add_edit_refresh_and_remove(library, settings, metadata, requests_mock, http_client, create_url):
    """Exercise the main CRUD flow and preserve the real file on library removal."""
    response = await http_client.fetch(create_url('/movies/search', title='Fight%20Club'))
    assert json.loads(response.body)[0]['tmdbId'] == 550
    response = await http_client.fetch(create_url('/movies'), method='POST', body=json.dumps({'tmdbId': 550, 'settings': settings}))
    assert response.code == 201
    movie = json.loads(response.body)
    movie_id = movie['id']
    assert movie['metadata']['posterUrl'] == 'https://image.tmdb.org/t/p/w185/poster.jpg'
    assert response.headers['Location'].endswith(movie_id)
    duplicate = await http_client.fetch(create_url('/movies'), method='POST', body=json.dumps({'tmdbId': 550, 'settings': settings}), raise_error=False)
    assert duplicate.code == 409 and 'already' in json.loads(duplicate.body)['error']
    settings['monitored'] = True
    edited = await http_client.fetch(create_url('/movies/' + movie_id), method='PATCH', body=json.dumps(settings))
    assert json.loads(edited.body)['monitored'] is True
    assert MovieRepository(library.database).get(movie_id).monitored is True
    requests_mock.get('https://api.themoviedb.org/3/movie/550', json=dict(metadata, title='Updated title'))
    refreshed = await http_client.fetch(create_url('/movies/' + movie_id), method='POST', body='{"action":"refresh"}')
    assert json.loads(refreshed.body)['metadata']['title'] == 'Updated title'
    assert json.loads(refreshed.body)['monitored'] is True
    listing = await http_client.fetch(create_url('/movies', page=1, limit=1))
    assert json.loads(listing.body)['total'] == 1
    assert json.loads(listing.body)['results'][0]['id'] == movie_id
    from pathlib import Path
    movie_file = Path(settings['libraryRoot']) / 'keep.mkv'
    movie_file.write_bytes(b'keep this media')
    library.set_file(movie_id, path=str(movie_file), size=15, quality=Quality.FULLHDBLURAY)
    removal = await http_client.fetch(create_url('/movies/' + movie_id), method='DELETE')
    assert removal.code == 204
    assert movie_file.read_bytes() == b'keep this media'
    assert library.list() == []
    assert library.database.select('SELECT * FROM movie_history') == []


@pytest.mark.gen_test
@pytest.mark.parametrize('payload', [None, [], {}, {'tmdbId': True, 'settings': {}}, {'tmdbId': 550, 'settings': []}])
async def test_invalid_add_does_not_write_or_fetch(library, http_client, create_url, requests_mock, payload):
    """Malformed input fails before metadata or database changes."""
    response = await http_client.fetch(create_url('/movies'), method='POST', body=json.dumps(payload), raise_error=False)
    assert response.code == 400
    assert library.list() == []
    assert not requests_mock.called


@pytest.mark.gen_test
@pytest.mark.parametrize('change', [
    {'monitored': 'false'}, {'libraryRoot': 'relative/path'}, {'quality': {'allowed': [], 'cutoff': None}},
    {'quality': {'allowed': [True], 'cutoff': None}}, {'quality': {'allowed': [512], 'cutoff': 256}}, {'extra': True},
])
async def test_invalid_settings_leave_movie_unchanged(library, settings, http_client, create_url, change):
    """Strict preferences reject partial or incorrectly typed writes."""
    movie = library.add(MovieMetadata(550, 'Movie'))
    response = await http_client.fetch(create_url('/movies/' + movie.id), method='PATCH', body=json.dumps(dict(settings, **change)), raise_error=False)
    assert response.code == 400
    assert library.get(movie.id) == movie


@pytest.mark.gen_test
async def test_metadata_errors_and_configuration_are_actionable(library, settings, http_client, create_url, app_config, requests_mock):
    """Unconfigured and rate-limited clients never create phantom library entries."""
    app_config('MOVIE_TMDB_TOKEN', '')
    response = await http_client.fetch(create_url('/movies/search', title='Movie'), raise_error=False)
    assert response.code == 503 and 'Configure' in json.loads(response.body)['error']
    app_config('MOVIE_TMDB_TOKEN', 'test-token')
    endpoint = requests_mock.get('https://api.themoviedb.org/3/movie/550', status_code=429, headers={'Retry-After': '10'})
    for unused in range(2):
        response = await http_client.fetch(create_url('/movies'), method='POST', body=json.dumps({'tmdbId': 550, 'settings': settings}), raise_error=False)
        assert response.code == 429 and int(response.headers['Retry-After']) > 0
    assert endpoint.call_count == 1
    assert library.list() == []


@pytest.mark.gen_test
async def test_config_token_is_write_only_and_persisted_encrypted(library, http_client, create_url):
    """The production config writer stores a decryptable secret without returning it."""
    token = 'new-movie-secret-token'
    response = await http_client.fetch(create_url('/movies/config'), method='PATCH', body=json.dumps({'accessToken': token}))
    assert json.loads(response.body) == {'configured': True}
    stored = ConfigObj(medusa_app.CONFIG_FILE)
    assert token not in stored['General']['movie_tmdb_token']
    assert movie_config.load_token(stored) == token
    response = await http_client.fetch(create_url('/movies/config'))
    assert token.encode() not in response.body
    assert json.loads(response.body)['configured'] is True
    response = await http_client.fetch(create_url('/movies/config'), method='PATCH', body='{"accessToken":""}')
    assert json.loads(response.body) == {'configured': False}
    assert movies._client is None


@pytest.mark.gen_test
async def test_failed_config_save_preserves_previous_token(library, http_client, create_url, monkeypatch, caplog):
    """A configuration write failure neither leaks the token nor changes active config."""
    def fail():
        raise OSError('cannot write')
    monkeypatch.setattr(medusa_app.instance, 'save_config', fail)
    response = await http_client.fetch(create_url('/movies/config'), method='PATCH', body='{"accessToken":"unsaved-secret"}', raise_error=False)
    assert response.code == 500
    assert medusa_app.MOVIE_TMDB_TOKEN == 'test-token'
    assert 'unsaved-secret' not in caplog.text
    assert b'unsaved-secret' not in response.body


@pytest.mark.gen_test
async def test_missing_movie_and_unsupported_deletion(library, http_client, create_url):
    """Unknown IDs and file-delete attempts cannot silently succeed."""
    response = await http_client.fetch(create_url('/movies/missing'), raise_error=False)
    assert response.code == 404
    movie = library.add(MovieMetadata(550, 'Keep'))
    response = await http_client.fetch(create_url('/movies/' + movie.id, deleteFiles='true'), method='DELETE', raise_error=False)
    assert response.code == 400
    assert library.get(movie.id) == movie


@pytest.mark.gen_test
async def test_pagination_bounds_and_empty_page(library, http_client, create_url):
    """Page reads do not fabricate entries or accept unbounded limits."""
    library.add(MovieMetadata(550, 'Movie'))
    response = await http_client.fetch(create_url('/movies', page=2, limit=1))
    assert json.loads(response.body) == {'results': [], 'total': 1, 'page': 2, 'limit': 1}
    for limit in (0, 101, 'true', 'null', '[]'):
        response = await http_client.fetch(create_url('/movies', limit=limit), raise_error=False)
        assert response.code == 400


@pytest.mark.gen_test
@pytest.mark.parametrize('status', ['submitted', 'downloading', 'submission_unknown'])
async def test_active_download_blocks_removal(library, http_client, create_url, status):
    """Library removal cannot abandon an active or uncertain remote download."""
    movie = library.add(MovieMetadata(550, 'Movie'))
    library.record_download(movie.id, client_key='client-server-account', job_id=None if status == 'submission_unknown' else 'job',
                            release_name='Release', status=status)
    response = await http_client.fetch(create_url('/movies/' + movie.id), method='DELETE', raise_error=False)
    assert response.code == 409
    assert library.get(movie.id) == movie
    assert len(library.downloads(movie.id)) == 1


def test_failed_removal_rolls_back_children_and_retries(library):
    """A failed final delete preserves previously removed file and history rows."""
    movie = library.add(MovieMetadata(550, 'Movie'))
    movie_file = library.set_file(movie.id, path='/movies/keep.mkv', size=123, quality=Quality.FULLHDBLURAY)
    history = library.history(movie.id)
    library.database.action("CREATE TRIGGER reject_removal BEFORE DELETE ON movies BEGIN SELECT RAISE(ABORT, 'failure'); END")
    with pytest.raises(sqlite3.IntegrityError):
        library.remove(movie.id)
    assert library.get_file(movie.id) == movie_file
    assert library.history(movie.id) == history
    assert library.get(movie.id) == movie
    library.database.action('DROP TRIGGER reject_removal')
    library.remove(movie.id)
    assert library.list() == []
