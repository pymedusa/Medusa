"""Resolve bounded episode edit batches without per-episode database hydration."""
from collections import defaultdict

from medusa import db
from medusa.scene_numbering import SceneNumberingContext
from medusa.tv.episode import AbsoluteNumber, AirByDateNumber, EpisodeNumber, RelativeNumber


def resolve_patch_batch(series, entries):
    """Return existing episodes or individual errors, without fetching indexer metadata."""
    resolved = {}
    errors = {}
    queries = []
    parameters = []
    for position, (slug, data) in enumerate(entries):
        number = EpisodeNumber.from_slug(slug)
        if number is None:
            errors[slug] = 400
            continue
        if isinstance(number, RelativeNumber):
            cached = series.episodes.get(number.season, {}).get(number.episode)
            if cached is not None:
                resolved[slug] = cached
                continue
            predicate, values = 'season = ? AND episode = ?', [number.season, number.episode]
        elif isinstance(number, AbsoluteNumber) and series.is_anime and number.episode:
            predicate, values = 'absolute_number = ?', [number.episode]
        elif isinstance(number, AirByDateNumber):
            predicate, values = 'airdate = ?', [number.air_date.toordinal()]
        else:
            errors[slug] = 404
            continue
        # Two matches suffice to reject ambiguous identities. This also bounds
        # raw rows when many unknown-date episodes share one air date.
        queries.append('SELECT ? AS patch_position, candidate.* FROM '
                       '(SELECT * FROM tv_episodes WHERE indexer = ? AND showid = ? AND '
                       + predicate + ' LIMIT 2) AS candidate')
        parameters.extend([position, series.indexer, series.series_id, *values])

    rows_by_position = defaultdict(list)
    if queries:
        for row in db.DBConnection().select(' UNION ALL '.join(queries), parameters):
            rows_by_position[row['patch_position']].append(row)
    numbering = SceneNumberingContext(series)
    for position, (slug, data) in enumerate(entries):
        if slug in resolved or slug in errors:
            continue
        rows = rows_by_position[position]
        if len(rows) != 1:
            errors[slug] = 404
            continue
        row = rows[0]
        resolved[slug] = series.get_episode(
            row['season'], row['episode'], db_row=row, numbering=numbering, persist=False)
    return resolved, errors
