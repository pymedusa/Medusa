"""Resolve recommendation mappings and library membership once per fetch."""
from contextvars import ContextVar
from functools import wraps

from medusa import app, db
from medusa.indexers.utils import mappings, reverse_mappings


deferred_library_lookup = ContextVar('deferred_recommendation_library_lookup', default=False)


def _identity(source, identifier):
    """Match integer IDs returned by SQLite's numeric-affinity columns."""
    try:
        identifier = int(identifier)
    except (TypeError, ValueError):
        pass
    return source, identifier


class RecommendationLibraryLookup:
    """Hold bounded-query mapping results and one library identity index per pass."""

    def __init__(self, identities):
        """Read only requested external identities, including reverse mappings."""
        identities = list(dict.fromkeys(_identity(*identity) for identity in identities))
        self.externals = {key: {} for key in identities}
        self._library = {}
        for position, show in enumerate(app.showList):
            self._library.setdefault((show.indexer, show.series_id), (position, show))
        if not identities:
            return
        database = db.DBConnection()
        for start in range(0, len(identities), 100):
            keys = identities[start:start + 100]
            requested = set(keys)
            predicate = ' OR '.join(
                '((indexer = ? AND indexer_id = ?) OR (mindexer = ? AND mindexer_id = ?))' for _ in keys)
            rows = database.select(
                'SELECT indexer, indexer_id, mindexer, mindexer_id FROM indexer_mapping WHERE '
                + predicate + ' ORDER BY rowid',
                [value for key in keys for value in (*key, *key)])
            for row in rows:
                ends = {_identity(row['indexer'], row['indexer_id']),
                        _identity(row['mindexer'], row['mindexer_id'])}
                for key in ends & requested:
                    # SQL equality never matches a NULL endpoint, even if a
                    # different requested endpoint selected this same row.
                    if None in key:
                        continue
                    # Preserve load_externals_from_db's direction/overwrite rules.
                    target = 'mindexer' if row['indexer'] == key[0] else 'indexer'
                    name = mappings.get(row[target])
                    if name is not None:
                        self.externals[key][name] = row[target + '_id']

    def find(self, source, identifier):
        """Choose the first library show, matching the existing library-order rule."""
        candidates = []
        for name, external_id in self.externals.get(_identity(source, identifier), {}).items():
            candidate = self._library.get((reverse_mappings[name], external_id))
            if candidate is not None:
                candidates.append(candidate)
        return min(candidates, key=lambda candidate: candidate[0])[1] if candidates else None


def refresh_library_matches(shows):
    """Refresh cached recommendation objects without retaining a global snapshot."""
    lookup = RecommendationLibraryLookup((show.source, show.series_id) for show in shows)
    for show in shows:
        match = lookup.find(show.source, show.series_id)
        show.show_in_list = match.identifier.slug if match is not None else None


def batch_library_matches(function):
    """Defer constructor lookups until all recommendations from a fetch are known."""
    @wraps(function)
    def wrapped(*args, **kwargs):
        token = deferred_library_lookup.set(True)
        try:
            result = function(*args, **kwargs)
        finally:
            deferred_library_lookup.reset(token)
        from medusa.show.recommendations.recommended import RecommendedShow

        def recommendations(value):
            if isinstance(value, RecommendedShow):
                yield value
            elif isinstance(value, (tuple, list)):
                for child in value:
                    yield from recommendations(child)

        refresh_library_matches(list(recommendations(result)))
        return result
    return wrapped
