"""Movie persistence and migration tests against a real isolated SQLite database."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from medusa import db
from medusa.common import Quality
from medusa.databases import main_db
from medusa.movies.metadata import MovieMetadataClient, MovieMetadataError
from medusa.movies.models import MovieMetadata, QualityProfile, ReleaseDate
from medusa.movies.repository import MovieIdentityConflict, MovieRepository
from medusa.movies.service import MovieLibrary

import pytest


@pytest.fixture
def database(tmp_path):
    """Provide an empty on-disk database using the production connection wrapper."""
    filename = str(tmp_path / 'movie-test.db')
    database = db.DBConnection(filename)
    yield database
    database.connection.close()
    db.db_cons.pop(filename, None)
    db.db_locks.pop(filename, None)


def upgrade_to_previous(database):
    """Build the actual TV schema immediately before movie support."""
    for migration in reversed(main_db.AddSearchTemplates.__mro__):
        if migration in (object, db.SchemaUpgrade):
            continue
        instance = migration(database)
        if not instance.test():
            instance.execute()
    assert database.version == (44, 19)


@pytest.fixture
def repository(database):
    """Create the new tables on a minimal previous-version database."""
    database.action('CREATE TABLE db_version (db_version INTEGER, db_minor_version INTEGER)')
    database.action('INSERT INTO db_version VALUES (44, 19)')
    main_db.AddMovieLibrary(database).execute()
    return MovieRepository(database)


def test_fresh_database_uses_normal_startup_migration_chain(database):
    """A fresh installation receives both TV and movie tables."""
    db.upgradeDatabase(database, main_db.InitialSchema)
    assert database.version == (44, 20)
    assert database.select('SELECT * FROM movies') == []
    assert database.select('SELECT * FROM tv_shows') == []
    db.upgradeDatabase(database, main_db.InitialSchema)
    assert database.version == (44, 20)


def test_upgrade_preserves_tv_data_and_has_readable_backup(database):
    """Populated shows, episodes, and history survive the additive upgrade."""
    upgrade_to_previous(database)
    database.action('INSERT INTO tv_shows (indexer_id, indexer, show_name) VALUES (550, 1, ?)', ['Existing show'])
    database.action('INSERT INTO tv_episodes (showid, indexer, season, episode, name) VALUES (550, 1, 1, 1, ?)', ['Pilot'])
    database.action('INSERT INTO history (showid, season, episode) VALUES (550, 1, 1)')
    before = {table: database.select('SELECT * FROM ' + table) for table in ('tv_shows', 'tv_episodes', 'history')}
    db.upgradeDatabase(database, main_db.InitialSchema)
    for table, rows in before.items():
        assert database.select('SELECT * FROM ' + table) == rows
    with sqlite3.connect(database.path + '.v44.19') as backup:
        assert backup.execute('SELECT db_minor_version FROM db_version').fetchone()[0] == 19
        assert backup.execute('SELECT show_name FROM tv_shows').fetchone()[0] == 'Existing show'
    assert database.version == (44, 20)


def test_migration_failure_rolls_back_ddl_and_version_then_retries(database, monkeypatch):
    """A failure after creating a table leaves an upgrade that can be retried."""
    upgrade_to_previous(database)
    execute = database._execute

    def fail_history(query, *args, **kwargs):
        if 'CREATE TABLE movie_history' in query:
            raise sqlite3.OperationalError('injected disk failure')
        return execute(query, *args, **kwargs)

    monkeypatch.setattr(database, '_execute', fail_history)
    with pytest.raises(sqlite3.OperationalError):
        main_db.AddMovieLibrary(database).execute()
    assert database.version == (44, 19)
    assert database.select("SELECT name FROM sqlite_master WHERE name LIKE 'movie%'") == []
    assert not database.connection.in_transaction
    monkeypatch.setattr(database, '_execute', execute)
    main_db.AddMovieLibrary(database).execute()
    assert database.version == (44, 20)


def test_duplicate_identity_preserves_settings_and_roundtrips(repository):
    """External IDs deduplicate while titles and years remain nonunique metadata."""
    metadata = MovieMetadata(550, 'Fight Club', 'tt0137523', 1999, aliases=('Fight Club',),
                             releases=(ReleaseDate('US', 3, '1999-10-15'),))
    quality = QualityProfile((Quality.HDBLURAY, Quality.FULLHDBLURAY), Quality.FULLHDBLURAY)
    movie = repository.add(metadata, monitored=True, library_root='/movies', quality=quality)
    assert repository.add(metadata) == movie
    assert MovieRepository(repository.database).get(movie.id) == movie
    assert movie.identity == 'movie:' + movie.id
    assert len(repository.history(movie.id)) == 1
    different = repository.add(replace(metadata, tmdb_id=551, imdb_id=None))
    assert different.id != movie.id


@pytest.mark.parametrize('conflict', [MovieMetadata(551, 'Other', 'tt0137523'), MovieMetadata(550, 'Other', 'tt0000001')])
def test_conflicting_external_ids_leave_no_partial_records(repository, conflict):
    """Neither side of a contradictory TMDB/IMDb mapping is silently accepted."""
    movie = repository.add(MovieMetadata(550, 'Fight Club', 'tt0137523'))
    with pytest.raises(MovieIdentityConflict):
        repository.add(conflict)
    assert repository.list() == [movie]
    assert len(repository.history(movie.id)) == 1
    assert not repository.database.connection.in_transaction
    assert repository.add(MovieMetadata(552, 'Retry')).metadata.tmdb_id == 552


def test_refresh_preserves_preferences_and_rejects_stale_results(repository):
    """Refresh merges metadata with current settings rather than a stale snapshot."""
    movie = repository.add(MovieMetadata(550, 'Old title', 'tt0137523'))
    quality = QualityProfile((Quality.HDBLURAY,))
    repository.update_settings(movie.id, monitored=True, library_root='/new', quality=quality)
    updated = repository.refresh(movie.id, MovieMetadata(550, 'New title'), movie.metadata_revision)
    assert updated.monitored and updated.library_root == '/new' and updated.quality == quality
    assert updated.metadata.imdb_id == 'tt0137523'
    assert updated.metadata.title == 'New title'
    with pytest.raises(db.StaleRecordError):
        repository.refresh(movie.id, movie.metadata, movie.metadata_revision)
    assert repository.get(movie.id) == updated
    with pytest.raises(MovieIdentityConflict):
        repository.refresh(movie.id, MovieMetadata(550, 'Wrong', 'tt0000001'), updated.metadata_revision)
    assert repository.get(movie.id) == updated


def test_concurrent_adds_have_one_identity_and_one_history_event(repository):
    """Parallel callers observe the same committed movie record."""
    metadata = MovieMetadata(550, 'Fight Club')
    with ThreadPoolExecutor(max_workers=4) as pool:
        movies = list(pool.map(lambda _: repository.add(metadata), range(8)))
    assert len({movie.id for movie in movies}) == 1
    assert len(repository.list()) == 1
    assert len(repository.history(movies[0].id)) == 1


def test_files_downloads_and_history_remain_owned_by_movie(repository):
    """File replacement is atomic and identical job IDs on different clients differ."""
    first = repository.add(MovieMetadata(550, 'First'))
    second = repository.add(MovieMetadata(551, 'Second'))
    movie_file = repository.set_file(first.id, path='/movies/first.mkv', size=100, quality=Quality.HDBLURAY)
    replacement = repository.set_file(first.id, path='/movies/first-new.mkv', size=200, quality=Quality.FULLHDBLURAY)
    assert replacement.id == movie_file.id
    assert repository.get_file(first.id) == replacement
    with pytest.raises(sqlite3.IntegrityError):
        repository.set_file(second.id, path=replacement.path, size=200, quality=Quality.FULLHDBLURAY)
    assert repository.get_file(second.id) is None
    download = repository.record_download(first.id, client_key='client-server-account-a', job_id='1', release_name='Release', status='submitted')
    assert repository.record_download(first.id, client_key=download.client_key, job_id='1', release_name='Release', status='submitted') == download
    other = repository.record_download(second.id, client_key='client-server-account-b', job_id='1', release_name='Release', status='submitted')
    assert other.id != download.id
    with pytest.raises(MovieIdentityConflict):
        repository.record_download(second.id, client_key=download.client_key, job_id='1', release_name='Release', status='submitted')
    unknown = repository.record_download(first.id, client_key=download.client_key, job_id=None, release_name='Unknown', status='submission_unknown')
    assert unknown.id != download.id and unknown.job_id is None
    assert set(repository.downloads(first.id)) == {download, unknown}
    assert all(event.movie_id == first.id for event in repository.history(first.id))
    with pytest.raises(KeyError):
        repository.set_file('missing', path='/movies/orphan.mkv', size=0, quality=Quality.UNKNOWN)


def test_failed_history_write_rolls_back_add_then_allows_retry(repository):
    """Movie and history creation are one transaction, including failure paths."""
    repository.database.action("CREATE TRIGGER reject_history BEFORE INSERT ON movie_history BEGIN SELECT RAISE(ABORT, 'failure'); END")
    with pytest.raises(sqlite3.IntegrityError):
        repository.add(MovieMetadata(550, 'Fight Club'))
    assert repository.list() == []
    repository.database.action('DROP TRIGGER reject_history')
    movie = repository.add(MovieMetadata(550, 'Fight Club'))
    assert len(repository.history(movie.id)) == 1


def test_missing_movie_read_raises_key_error(repository):
    """DBConnection returns an empty list for absent rows, which is still not found."""
    with pytest.raises(KeyError, match='Movie does not exist'):
        repository.get('missing-movie')


@pytest.mark.parametrize('kwargs', [{'tmdb_id': True}, {'tmdb_id': 0}, {'year': 0}, {'imdb_id': 'tv123'}, {'title': ''}])
def test_invalid_metadata_is_rejected(kwargs):
    """Invalid identities and unknown years are not coerced into valid records."""
    fields = dict(tmdb_id=550, title='Title')
    fields.update(kwargs)
    with pytest.raises(ValueError):
        MovieMetadata(**fields)


def test_library_network_failure_preserves_committed_state_then_refreshes(repository, requests_mock):
    """The real service coordinates metadata and DB writes without partial adds."""
    client = MovieMetadataClient('test-token')
    library = MovieLibrary(repository, client)
    url = 'https://api.themoviedb.org/3/movie/550'
    payload = {'id': 550, 'title': 'Original', 'imdb_id': 'tt0137523'}
    requests_mock.get(url, [{'status_code': 500}, {'json': payload}, {'status_code': 500}, {'json': dict(payload, title='Updated')}])
    try:
        with pytest.raises(MovieMetadataError):
            library.add(tmdb_id=550)
        assert repository.list() == []
        movie = library.add(tmdb_id=550, imdb_id='tt0137523', monitored=True, library_root='/movies')
        with pytest.raises(MovieMetadataError):
            library.refresh(movie.id)
        assert repository.get(movie.id) == movie
        assert len(repository.history(movie.id)) == 1
        updated = library.refresh(movie.id)
        assert updated.metadata.title == 'Updated' and updated.monitored and updated.library_root == '/movies'
        assert len(repository.history(movie.id)) == 2
    finally:
        client.close()


def test_library_search_and_external_id_selection(repository, requests_mock):
    """Search requires explicit selection and IMDb adds resolve to the same UUID."""
    client = MovieMetadataClient('test-token')
    library = MovieLibrary(repository, client)
    payload = {'id': 550, 'title': 'Movie', 'imdb_id': 'tt0137523'}
    requests_mock.get('https://api.themoviedb.org/3/search/movie', json={'results': [payload]})
    requests_mock.get('https://api.themoviedb.org/3/movie/550', json=payload)
    requests_mock.get('https://api.themoviedb.org/3/find/tt0137523', json={'movie_results': [payload]})
    try:
        assert library.search('Movie')[0].tmdb_id == 550
        assert repository.list() == []
        movie = library.add(imdb_id='tt0137523')
        assert library.add(tmdb_id=550) == movie
        with pytest.raises(MovieIdentityConflict):
            library.add(tmdb_id=550, imdb_id='tt0000001')
        assert repository.list() == [movie]
    finally:
        client.close()
