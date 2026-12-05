"""Application boundary for adding and refreshing movie library metadata."""

from medusa.movies.models import validate_imdb_id
from medusa.movies.repository import MovieIdentityConflict


class MovieLibrary:
    """Coordinate network metadata and short database transactions."""

    def __init__(self, repository, metadata_client):
        self.repository = repository
        self.metadata = metadata_client

    def search(self, title, year=None, page=1):
        """Return movie candidates for explicit selection before adding."""
        return self.metadata.search(title, year=year, page=page)

    def add(self, *, tmdb_id=None, imdb_id=None, **settings):
        """Resolve an explicitly selected external identity before committing an add."""
        if tmdb_id is None and imdb_id is None:
            raise ValueError('Select a TMDB or IMDb movie identifier')
        if imdb_id is not None:
            validate_imdb_id(imdb_id)
        metadata = self.metadata.details(tmdb_id) if tmdb_id is not None else self.metadata.find_imdb(imdb_id)
        if imdb_id is not None and metadata.imdb_id != imdb_id:
            raise MovieIdentityConflict('Selected TMDB and IMDb identifiers disagree')
        return self.repository.add(metadata, **settings)

    def refresh(self, movie_id):
        """Fetch fresh metadata without holding a database lock or losing preferences."""
        snapshot = self.repository.get(movie_id)
        metadata = self.metadata.details(snapshot.metadata.tmdb_id, force=True)
        return self.repository.refresh(movie_id, metadata, snapshot.metadata_revision)
