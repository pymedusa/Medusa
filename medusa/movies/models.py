"""Validated movie identities and immutable library snapshots."""

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Optional, Tuple

from medusa.common import Quality


def validate_tmdb_id(value):
    """Require a positive integer movie identifier, never a TV identifier."""
    if type(value) is not int or value <= 0:
        raise ValueError('TMDB movie ID must be a positive integer')
    return value


def validate_imdb_id(value):
    """Require a canonical IMDb title identifier."""
    if not isinstance(value, str) or not re.fullmatch(r'tt[0-9]{7,}', value):
        raise ValueError('IMDb movie ID must have the form tt1234567')
    return value


@dataclass(frozen=True)
class ReleaseDate:
    """Country-specific release evidence; no availability policy is implied."""

    country: str
    kind: int
    date: str

    def __post_init__(self):
        """Reject invalid release types and dates at the boundary."""
        if not re.fullmatch(r'[A-Z]{2}', self.country) or type(self.kind) is not int or self.kind not in range(1, 7):
            raise ValueError('Invalid movie release country or type')
        date.fromisoformat(self.date)


@dataclass(frozen=True)
class MovieMetadata:
    """TMDB movie details, with optional IMDb cross-reference and release dates."""

    tmdb_id: int
    title: str
    imdb_id: Optional[str] = None
    year: Optional[int] = None
    original_title: str = ''
    aliases: Tuple[str, ...] = ()
    overview: str = ''
    poster_path: Optional[str] = None
    releases: Tuple[ReleaseDate, ...] = ()

    def __post_init__(self):
        """Validate identity and freeze collection fields."""
        validate_tmdb_id(self.tmdb_id)
        if self.imdb_id is not None:
            validate_imdb_id(self.imdb_id)
        if not isinstance(self.title, str) or not self.title.strip():
            raise ValueError('Movie title is required')
        if self.year is not None and (type(self.year) is not int or not 1 <= self.year <= 9999):
            raise ValueError('Movie year must be a calendar year or unknown')
        if any(not isinstance(alias, str) or not alias.strip() for alias in self.aliases):
            raise ValueError('Movie aliases must be nonempty strings')
        if any(not isinstance(release, ReleaseDate) for release in self.releases):
            raise ValueError('Movie releases must be ReleaseDate records')
        object.__setattr__(self, 'aliases', tuple(dict.fromkeys(self.aliases)))
        object.__setattr__(self, 'releases', tuple(self.releases))


@dataclass(frozen=True)
class QualityProfile:
    """Ordered acceptable qualities and optional upgrade cutoff; empty means unset."""

    allowed: Tuple[int, ...] = ()
    cutoff: Optional[int] = None

    def __post_init__(self):
        """Use existing quality codes without importing TV status semantics."""
        if any(type(quality) is not int or quality not in Quality.qualityStrings for quality in self.allowed):
            raise ValueError('Unknown movie quality')
        if self.cutoff is not None and (type(self.cutoff) is not int or self.cutoff not in self.allowed):
            raise ValueError('Movie quality cutoff must be an allowed quality')
        object.__setattr__(self, 'allowed', tuple(dict.fromkeys(self.allowed)))


@dataclass(frozen=True)
class Movie:
    """Persisted library item; metadata revisions guard concurrent refreshes."""

    id: str
    metadata: MovieMetadata
    monitored: bool = False
    library_root: str = ''
    quality: QualityProfile = field(default_factory=QualityProfile)
    metadata_revision: int = 0

    @property
    def identity(self):
        """Return a namespace-safe key for later queues, caches, and assets."""
        return 'movie:{}'.format(self.id)


@dataclass(frozen=True)
class MovieFile:
    """One managed file per movie; creating this record does not move a file."""

    id: str
    movie_id: str
    path: str
    size: int
    quality: int


@dataclass(frozen=True)
class MovieDownload:
    """Download ownership includes client, server, and account configuration identity."""

    id: str
    movie_id: str
    client_key: str
    job_id: Optional[str]
    release_name: str
    status: str


@dataclass(frozen=True)
class MovieHistory:
    """Movie-only event, optionally tied to a tracked download."""

    id: str
    movie_id: str
    event: str
    created_at: str
    download_id: Optional[str] = None
