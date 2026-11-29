"""Request-local projections for series lists without populating worker caches."""
from collections import defaultdict
from typing import Any

from medusa import db
from medusa.helpers.utils import dict_to_array
from medusa.scene_numbering import numbering_tuple_to_dict, xem_refresh


def _identity(show):
    return show.indexer, show.series_id


def _select(database, shows, table, identifier, columns, condition='', order='', group=''):
    """Restrict each read to requested identities and SQLite-safe parameter batches."""
    groups = defaultdict(list)
    for show in shows:
        groups[show.indexer].append(show.series_id)
    for indexer, identifiers in groups.items():
        identifiers = list(dict.fromkeys(identifiers))
        for start in range(0, len(identifiers), 500):
            chunk = identifiers[start:start + 500]
            query = ('SELECT indexer, ' + identifier + ', ' + columns + ' FROM ' + table
                     + ' WHERE indexer = ? AND ' + identifier + ' IN (' + ','.join('?' for _ in chunk) + ')')
            if condition:
                query += ' AND ' + condition
            if group:
                query += ' GROUP BY ' + group
            if order:
                query += ' ORDER BY ' + order
            yield from database.select(query, [indexer] + chunk)


def _mappings(database, shows, table, identifier, absolute=False):
    """Preserve mapping order and the legacy last-row precedence for duplicate keys."""
    grouped = defaultdict(dict)
    columns = 'absolute_number, scene_absolute_number' if absolute else 'season, episode, scene_season, scene_episode'
    condition = 'scene_absolute_number != 0' if absolute else '(scene_season or scene_episode) != 0'
    order = 'absolute_number' if absolute else 'season, episode'
    for row in _select(database, shows, table, identifier, columns, condition, order):
        target = grouped[(int(row['indexer']), int(row[identifier]))]
        if absolute:
            target[int(row['absolute_number'])] = int(row['scene_absolute_number'])
        else:
            target[(int(row['season']), int(row['episode']))] = (int(row['scene_season']), int(row['scene_episode']))
    return grouped


def _templates(database, shows):
    """Batch template reads, repairing deferred defaults only when necessary."""
    aliases = defaultdict(set)
    for row in _select(database, shows, 'scene_exceptions', 'series_id', 'title'):
        aliases[(int(row['indexer']), int(row['series_id']))].add(row['title'])
    names = {_identity(show): show.name for show in shows}
    grouped = defaultdict(list)
    deferred = {_identity(show): show for show in shows if getattr(show, '_search_templates_deferred', False)}
    persisted = defaultdict(list)
    columns = 'search_template_id, title, template, season, enabled, `default`, season_search'
    for row in _select(database, shows, 'search_templates', 'series_id', columns, order='search_template_id'):
        key = int(row['indexer']), int(row['series_id'])
        if key in deferred:
            persisted[key].append(row)
        title = row['title']
        # Equivalent to NOT COALESCE(the legacy cleanup DELETE predicate, 0),
        # including nullable aliases/titles and nonstandard default values.
        if (row['default'] == 1 and title is not None and names[key] is not None
                and title != names[key] and None not in aliases[key] and title not in aliases[key]):
            continue
        grouped[key].append({
            'id': row['search_template_id'], 'title': title, 'template': row['template'],
            'season': row['season'], 'enabled': bool(row['enabled']), 'default': bool(row['default']),
            'seasonSearch': bool(row['season_search']),
        })
    for key, show in deferred.items():
        repaired = show.projected_search_templates(persisted[key], database)
        if repaired is not None:
            grouped[key] = repaired
    return grouped


def build_series_projections(shows, detailed=False):
    """Batch database-only serialization fields for precisely the selected shows."""
    if not shows:
        return {}
    database = db.DBConnection()
    xem = _mappings(database, shows, 'tv_episodes', 'showid')
    result: dict[tuple[int, int], dict[str, Any]] = {_identity(show): {'xemNumbering': numbering_tuple_to_dict(xem[_identity(show)])} for show in shows}
    if not detailed:
        return result

    seasons = defaultdict(dict)
    sizes = defaultdict(int)
    for row in _select(database, shows, 'tv_episodes', 'showid',
                       'season, COUNT(*) AS episode_count, COALESCE(SUM(file_size), 0) AS size', order='season',
                       group='indexer, showid, season'):
        seasons[(int(row['indexer']), int(row['showid']))][int(row['season'])] = row['episode_count']
        sizes[(int(row['indexer']), int(row['showid']))] += int(row['size'])
    absolute = _mappings(database, shows, 'scene_numbering', 'indexer_id', absolute=True)
    templates = _templates(database, shows)
    scene_shows = [show for show in shows if show.is_scene]
    scene = _mappings(database, scene_shows, 'scene_numbering', 'indexer_id')
    # Detailed scene views already refresh XEM; preserve that behavior once per
    # show, after the ordinary mapping read and before its absolute mapping read.
    for show in scene_shows:
        xem_refresh(show)
    xem_absolute = _mappings(database, scene_shows, 'tv_episodes', 'showid', absolute=True)
    for show in shows:
        key = _identity(show)
        result[key].update({
            'size': sizes[key],
            'seasonCount': dict_to_array(seasons[key], key='season', value='episodeCount'),
            'sceneAbsoluteNumbering': dict_to_array(absolute[key], key='absolute', value='sceneAbsolute'),
            'sceneNumbering': numbering_tuple_to_dict(scene[key]),
            'xemAbsoluteNumbering': dict_to_array(xem_absolute[key], key='absolute', value='sceneAbsolute'),
            'searchTemplates': templates[key],
        })
    return result
