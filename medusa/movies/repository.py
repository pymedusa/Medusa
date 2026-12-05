"""Transactional movie persistence using Medusa's shared SQLite connection lock."""

import json
from contextlib import contextmanager
from dataclasses import asdict, replace
from datetime import datetime, timezone
from uuid import uuid4

from medusa import db
from medusa.common import Quality
from medusa.movies.models import Movie, MovieDownload, MovieFile, MovieHistory, MovieMetadata, QualityProfile, ReleaseDate


class MovieIdentityConflict(ValueError):
    """External identifiers refer to different library movies."""


class MovieAlreadyExists(MovieIdentityConflict):
    """An interactive add selected an existing library movie."""


def _encode(value):
    return json.dumps(asdict(value), sort_keys=True, ensure_ascii=False)


def _movie(row):
    if not row:
        raise KeyError('Movie does not exist')
    metadata = json.loads(row['metadata'])
    metadata['releases'] = tuple(ReleaseDate(**release) for release in metadata['releases'])
    return Movie(row['id'], MovieMetadata(**metadata), bool(row['monitored']), row['library_root'],
                 QualityProfile(**json.loads(row['quality'])), row['metadata_revision'])


class MovieRepository:
    """Store immutable snapshots; never retain a process-local library cache."""

    def __init__(self, database=None):
        self.database = database if database is not None else db.DBConnection()

    @contextmanager
    def _transaction(self):
        # Public DBConnection methods acquire the same non-reentrant lock, so use
        # the raw connection only while owning it. BEGIN also serializes other processes.
        with db.db_locks[self.database.filename]:
            self.database._set_row_factory()
            connection = self.database.connection
            try:
                connection.execute('BEGIN IMMEDIATE')
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise

    @staticmethod
    def _check_identity(connection, metadata, movie_id=None):
        rows = connection.execute('SELECT * FROM movies WHERE tmdb_id = ? OR imdb_id = ?',
                                  (metadata.tmdb_id, metadata.imdb_id)).fetchall()
        for row in rows:
            if (movie_id is not None and row['id'] != movie_id
                    or row['tmdb_id'] != metadata.tmdb_id
                    or row['imdb_id'] and metadata.imdb_id and row['imdb_id'] != metadata.imdb_id):
                raise MovieIdentityConflict('Conflicting TMDB/IMDb movie identifiers')
        return rows[0] if rows else None

    def get(self, movie_id):
        """Read committed movie state or raise KeyError."""
        return _movie(self.database.selectOne('SELECT * FROM movies WHERE id = ?', [movie_id]))

    def list(self):
        """Return library snapshots in stable internal-ID order."""
        return [_movie(row) for row in self.database.select('SELECT * FROM movies ORDER BY id')]

    def add(self, metadata, monitored=False, library_root='', quality=None, reject_duplicate=False):
        """Add once by external identity, preserving preferences on duplicate adds."""
        quality = QualityProfile() if quality is None else quality
        self._validate_settings(monitored, library_root, quality)
        if not isinstance(metadata, MovieMetadata):
            raise ValueError('MovieMetadata is required')
        with self._transaction() as connection:
            existing = self._check_identity(connection, metadata)
            if existing:
                if reject_duplicate:
                    raise MovieAlreadyExists('This movie is already in your library')
                return _movie(existing)
            movie_id = str(uuid4())
            connection.execute('INSERT INTO movies (id, tmdb_id, imdb_id, metadata, monitored, library_root, quality) '
                               'VALUES (?, ?, ?, ?, ?, ?, ?)',
                               (movie_id, metadata.tmdb_id, metadata.imdb_id, _encode(metadata), int(monitored), library_root, _encode(quality)))
            self._event(connection, movie_id, 'added')
            result = _movie(connection.execute('SELECT * FROM movies WHERE id = ?', (movie_id,)).fetchone())
        return result

    def refresh(self, movie_id, metadata, expected_revision):
        """Replace metadata only, rejecting stale responses and identity changes."""
        if not isinstance(metadata, MovieMetadata):
            raise ValueError('MovieMetadata is required')
        with self._transaction() as connection:
            current = _movie(connection.execute('SELECT * FROM movies WHERE id = ?', (movie_id,)).fetchone())
            if current.metadata_revision != expected_revision:
                raise db.StaleRecordError('Movie metadata changed during refresh')
            if metadata.tmdb_id != current.metadata.tmdb_id:
                raise MovieIdentityConflict('Refresh cannot change a movie TMDB ID')
            self._check_identity(connection, metadata, movie_id)
            # An omitted IMDb ID is not evidence that the stored cross-reference is wrong.
            metadata = replace(metadata, imdb_id=metadata.imdb_id or current.metadata.imdb_id)
            connection.execute('UPDATE movies SET imdb_id = ?, metadata = ?, metadata_revision = metadata_revision + 1 WHERE id = ?',
                               (metadata.imdb_id, _encode(metadata), movie_id))
            self._event(connection, movie_id, 'metadata_refreshed')
            result = _movie(connection.execute('SELECT * FROM movies WHERE id = ?', (movie_id,)).fetchone())
        return result

    @staticmethod
    def _validate_settings(monitored, library_root, quality):
        if type(monitored) is not bool or not isinstance(library_root, str) or not isinstance(quality, QualityProfile):
            raise ValueError('Invalid movie library settings')

    def update_settings(self, movie_id, *, monitored, library_root, quality):
        """Update preferences without overwriting concurrently refreshed metadata."""
        self._validate_settings(monitored, library_root, quality)
        with self._transaction() as connection:
            _movie(connection.execute('SELECT * FROM movies WHERE id = ?', (movie_id,)).fetchone())
            connection.execute('UPDATE movies SET monitored = ?, library_root = ?, quality = ? WHERE id = ?',
                               (int(monitored), library_root, _encode(quality), movie_id))
            self._event(connection, movie_id, 'settings_changed')
            result = _movie(connection.execute('SELECT * FROM movies WHERE id = ?', (movie_id,)).fetchone())
        return result

    @staticmethod
    def _event(connection, movie_id, event, download_id=None):
        record = MovieHistory(str(uuid4()), movie_id, event, datetime.now(timezone.utc).isoformat(), download_id)
        connection.execute('INSERT INTO movie_history (id, movie_id, event, created_at, download_id) VALUES (?, ?, ?, ?, ?)',
                           (record.id, record.movie_id, record.event, record.created_at, record.download_id))

    def set_file(self, movie_id, *, path, size, quality):
        """Record a verified managed file; filesystem validation belongs to the importer."""
        if (not isinstance(path, str) or not path.strip() or type(size) is not int or size < 0
                or type(quality) is not int or quality not in Quality.qualityStrings):
            raise ValueError('Invalid movie file details')
        with self._transaction() as connection:
            _movie(connection.execute('SELECT * FROM movies WHERE id = ?', (movie_id,)).fetchone())
            previous = connection.execute('SELECT id FROM movie_files WHERE movie_id = ?', (movie_id,)).fetchone()
            record = MovieFile(previous['id'] if previous else str(uuid4()), movie_id, path, size, quality)
            connection.execute('INSERT INTO movie_files (id, movie_id, path, size, quality) VALUES (?, ?, ?, ?, ?) '
                               'ON CONFLICT(movie_id) DO UPDATE SET path = excluded.path, size = excluded.size, quality = excluded.quality',
                               (record.id, record.movie_id, record.path, record.size, record.quality))
            self._event(connection, movie_id, 'file_recorded')
        return record

    def get_file(self, movie_id):
        """Return the managed file record, or None when the movie is missing."""
        row = self.database.selectOne('SELECT * FROM movie_files WHERE movie_id = ?', [movie_id])
        return MovieFile(**row) if row else None

    def record_download(self, movie_id, *, client_key, job_id, release_name, status):
        """Persist an observed submission without ever contacting a download client."""
        statuses = {'submitted', 'submission_unknown', 'downloading', 'completed', 'failed', 'imported'}
        if (not isinstance(client_key, str) or not client_key.strip()
                or not isinstance(release_name, str) or not release_name.strip() or status not in statuses
                or job_id is not None and (not isinstance(job_id, str) or not job_id.strip())
                or job_id is None and status != 'submission_unknown'):
            raise ValueError('Invalid movie download identity or status')
        with self._transaction() as connection:
            _movie(connection.execute('SELECT * FROM movies WHERE id = ?', (movie_id,)).fetchone())
            previous = connection.execute('SELECT * FROM movie_downloads WHERE client_key = ? AND job_id = ?', (client_key, job_id)).fetchone()
            if previous:
                if previous['movie_id'] != movie_id or previous['release_name'] != release_name:
                    raise MovieIdentityConflict('Client job already belongs to another movie or release')
                return MovieDownload(**previous)
            record = MovieDownload(str(uuid4()), movie_id, client_key, job_id, release_name, status)
            connection.execute('INSERT INTO movie_downloads (id, movie_id, client_key, job_id, release_name, status) VALUES (?, ?, ?, ?, ?, ?)',
                               (record.id, movie_id, client_key, job_id, release_name, status))
            self._event(connection, movie_id, status, record.id)
        return record

    def downloads(self, movie_id):
        """Read all download observations owned by this movie."""
        return [MovieDownload(**row) for row in self.database.select('SELECT * FROM movie_downloads WHERE movie_id = ? ORDER BY id', [movie_id])]

    def history(self, movie_id):
        """Read only this movie's events, never TV history."""
        return [MovieHistory(**row) for row in self.database.select(
            'SELECT * FROM movie_history WHERE movie_id = ? ORDER BY created_at, id', [movie_id])]

    def page(self, limit, offset):
        """Read one library page without loading metadata for off-page movies."""
        if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or offset < 0:
            raise ValueError('Invalid movie page limits')
        with self._transaction() as connection:
            total = connection.execute('SELECT COUNT(*) AS total FROM movies').fetchone()['total']
            rows = connection.execute('SELECT * FROM movies ORDER BY id LIMIT ? OFFSET ?', (limit, offset)).fetchall()
            return [_movie(row) for row in rows], total

    def remove(self, movie_id):
        """Remove library records atomically, preserving every filesystem file."""
        with self._transaction() as connection:
            _movie(connection.execute('SELECT * FROM movies WHERE id = ?', (movie_id,)).fetchone())
            active = connection.execute('SELECT id FROM movie_downloads WHERE movie_id = ? AND status IN '
                                        "('submitted', 'submission_unknown', 'downloading') LIMIT 1", (movie_id,)).fetchone()
            if active:
                raise MovieIdentityConflict('Resolve the active or untracked download before removing this movie')
            for table in ('movie_history', 'movie_files', 'movie_downloads', 'movies'):
                column = 'id' if table == 'movies' else 'movie_id'
                connection.execute('DELETE FROM {} WHERE {} = ?'.format(table, column), (movie_id,))
