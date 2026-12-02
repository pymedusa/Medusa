"""Equivalent SQL ordering for episode fields backed directly by database rows."""

# Match Episode._load_db_row/to_json normalization, including nullable text,
# numeric quality and boolean watched values. Nested/computed/optional fields
# continue through the existing Python serialization/sorting path.
_SQL_FIELDS = {
    'airDate': 'airdate',
    'season': 'season',
    'episode': 'episode',
    'title': "COALESCE(name, '') COLLATE BINARY",
    'description': "COALESCE(description, '') COLLATE BINARY",
    'quality': 'CAST(COALESCE(quality, 0) AS INTEGER)',
    'watched': "CASE WHEN watched IS NULL OR watched = 0 OR watched = '' THEN 0 ELSE 1 END",
}


def episode_order_by(series, season, ordering):
    """Return vetted SQL or None when serialized/live worker state is needed."""
    if ordering and any(field not in _SQL_FIELDS for field, _ in ordering):
        return None
    try:
        # Worker objects can carry unsaved values (or clean-but-older values).
        # Snapshot weak mappings before inspecting them; any concurrent mapping
        # mutation safely chooses the existing request-local Python sort path.
        seasons = tuple(series.episodes.items())
        if any(tuple(episodes.values()) for number, episodes in seasons if season is None or season == number):
            return None
    except RuntimeError:
        return None
    fields = [_SQL_FIELDS[field] + (' DESC' if reverse else ' ASC') for field, reverse in ordering or []]
    # Python's stable sorting starts from season/episode order. Explicit rowid
    # retains the prior tie order even after adding indexes.
    return ', '.join(fields + ['season ASC', 'episode ASC', 'rowid ASC'])
