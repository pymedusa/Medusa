"""Bounded database batches for restoring the live show library."""
from collections import defaultdict


def series_restore_batches(database, batch_size=500):
    """Yield show rows and their first IMDb records without retaining all rows.

    The cursor follows the original table order, including duplicate identities.
    Each duplicate receives its identity's first stored row, just as a separate
    Series database lookup did, even when that first row is in an earlier batch.
    """
    last_rowid = None
    while True:
        after = '' if last_rowid is None else 'WHERE pending.rowid > ? '
        params = [batch_size] if last_rowid is None else [last_rowid, batch_size]
        rows = database.select(
            'SELECT pending.rowid AS restore_rowid, pending.location AS restore_location, stored.* '
            'FROM tv_shows pending JOIN tv_shows stored ON stored.rowid = '
            '(SELECT MIN(original.rowid) FROM tv_shows original '
            'WHERE original.indexer IS pending.indexer AND original.indexer_id IS pending.indexer_id) '
            + after + 'ORDER BY pending.rowid LIMIT ?', params)
        if not rows:
            return
        identities = defaultdict(list)
        for row in rows:
            identities[row['indexer']].append(row['indexer_id'])
        imdb = {}
        for indexer, identifiers in identities.items():
            identifiers = list(dict.fromkeys(identifiers))
            placeholders = ','.join('?' for _ in identifiers)
            # MIN(rowid) preserves duplicate precedence while bounding the
            # number of hydrated rows, even in a damaged duplicate-heavy DB.
            for row in database.select(
                    'SELECT * FROM imdb_info WHERE rowid IN '
                    '(SELECT MIN(rowid) FROM imdb_info WHERE indexer = ? AND indexer_id IN ('
                    + placeholders + ') GROUP BY indexer, indexer_id)', [indexer] + identifiers):
                imdb[(row['indexer'], row['indexer_id'])] = (row,)
        last_rowid = rows[-1]['restore_rowid']
        yield rows, imdb
