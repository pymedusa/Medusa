# coding=utf-8
"""Map TheTVDB v4 records onto Medusa's stable TVDB indexer interface."""

import datetime
import time

from babelfish import Language

from medusa import app
from medusa.helper.metadata import needs_metadata
from medusa.indexers.base import Actor, Actors, BaseIndexer, ShowContainer
from medusa.indexers.exceptions import IndexerUnavailable
from medusa.indexers.imdb.api import ImdbIdentifier
from medusa.indexers.tvdbv4.client import TVDBClient
from medusa.show.show import Show


class TVDBv4(BaseIndexer):
    """Use API v4 while retaining indexer ID 1 and existing TVDB record IDs."""

    def __init__(self, *args, **kwargs):
        """Initialize the adapter and its shared authenticated client."""
        super().__init__(*args, **kwargs)
        self.client = TVDBClient.for_session(self.config['session'])
        self._series_records = {}

    @staticmethod
    def _language(language):
        return Language.fromalpha2(language or 'en').alpha3

    @staticmethod
    def _timestamp(value):
        if not value:
            return 0
        if isinstance(value, (int, float)) or str(value).isdigit():
            return int(value)
        try:
            parsed = datetime.datetime.fromisoformat(value.replace('Z', '+00:00'))
            return int(parsed.replace(tzinfo=parsed.tzinfo or datetime.timezone.utc).timestamp())
        except (ValueError, TypeError):
            raise IndexerUnavailable('TheTVDB v4 returned an invalid update timestamp') from None

    @staticmethod
    def _records(value):
        if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
            raise IndexerUnavailable('TheTVDB v4 returned an invalid record list')
        return value

    @staticmethod
    def _record(value):
        if not isinstance(value, dict) or not value.get('id'):
            raise IndexerUnavailable('TheTVDB v4 returned an invalid record')
        return value

    @classmethod
    def _translated(cls, record, field, language):
        translations = (record.get('translations') or {}).get(field + 'Translations') or []
        for candidate in (cls._language(language), 'eng'):
            for translation in translations:
                if translation.get('language') == candidate and translation.get(field):
                    return translation[field]
        return record.get(field) or ''

    @staticmethod
    def _externals(remote_ids):
        result = {}
        for remote in remote_ids or []:
            source = (remote.get('sourceName') or '').casefold()
            value = remote.get('id')
            if not value:
                continue
            if source == 'imdb':
                result['imdb_id'] = ImdbIdentifier(value).series_id
            elif source in ('themoviedb.com', 'themoviedb', 'tmdb') and str(value).isdigit():
                result['tmdb_id'] = int(value)
            elif source == 'tv maze' and str(value).isdigit():
                result['tvmaze_id'] = int(value)
        return result

    def search(self, series):
        """Search the authenticated v4 API and select translated titles."""
        results = self._records(self.client.get('/search', query=series, type='series')['data'])
        language = self._language(self.config['language'])
        mapped = []
        for record in results:
            identifier = record.get('tvdb_id')
            name = (record.get('translations') or {}).get(language) or record.get('name')
            if not name or not str(identifier).isdigit():
                continue
            mapped.append({
                'id': int(identifier), 'seriesname': name,
                'firstaired': (record.get('first_air_time') or record.get('year') or '').split('T')[0],
                'overview': (record.get('overviews') or {}).get(language) or record.get('overview') or '',
                'aliases': '|'.join(record.get('aliases') or []),
                'network': record.get('network') or '',
                'poster_thumb': record.get('thumbnail') or record.get('image_url') or '',
                'externals': self._externals(record.get('remote_ids')),
            })
        return mapped or None

    def _series(self, tvdb_id):
        if tvdb_id not in self._series_records:
            self._series_records[tvdb_id] = self._record(
                self.client.get('/series/{0}/extended'.format(tvdb_id), meta='translations')['data'])
        return self._series_records[tvdb_id]

    def _get_show_by_id(self, tvdb_id, request_language='en'):
        record = self._series(tvdb_id)
        name = self._translated(record, 'name', request_language)
        if not name:
            raise IndexerUnavailable('TheTVDB v4 returned a series without a title')
        network = record.get('latestNetwork') or record.get('originalNetwork') or {}
        ratings = record.get('contentRatings') or []
        rating = next((r for r in ratings if r.get('country') == 'usa'), ratings[0] if ratings else {})
        externals = self._externals(record.get('remoteIds'))
        return {'series': {
            'id': record['id'], 'seriesname': name,
            'overview': self._translated(record, 'overview', request_language),
            'firstaired': record.get('firstAired'),
            'lastupdated': self._timestamp(record.get('lastUpdated')),
            'status': (record.get('status') or {}).get('name'),
            'runtime': record.get('averageRuntime'), 'network': network.get('name'),
            'networkid': network.get('id'), 'country': record.get('originalCountry'),
            'airs_time': record.get('airsTime'),
            'airs_dayofweek': '|'.join(day.title() for day, airs in (record.get('airsDays') or {}).items() if airs),
            'genre': '|'.join(g['name'] for g in record.get('genres') or [] if g.get('name')),
            'aliases': '|'.join(a['name'] for a in record.get('aliases') or [] if a.get('name')),
            'contentrating': rating.get('name'), 'poster': record.get('image'),
            'imdb_id': externals.get('imdb_id'), 'externals': externals,
        }}

    def _episode_records(self, tvdb_id, order):
        path = '/series/{0}/episodes/{1}/{2}'.format(tvdb_id, order, self._language(self.config['language']))
        result = []
        for data in self.client.pages(path):
            if not isinstance(data, dict) or 'episodes' not in data:
                raise IndexerUnavailable('TheTVDB v4 returned invalid episode data')
            result.extend(self._records(data['episodes']))
        return result

    def _query_series(self, tvdb_id, specials=False, aired_season=None, full_info=False):
        """Retrieve every page before exposing episodes, including season zero."""
        episodes = self._episode_records(tvdb_id, 'official')
        dvd = {}
        if self.config['dvdorder']:
            dvd = {ep['id']: ep for ep in self._episode_records(tvdb_id, 'dvd')}
        seasons = aired_season if isinstance(aired_season, list) else [aired_season]
        existing = []
        if full_info:
            series = Show.find_by_id(app.showList, 1, tvdb_id)
            if series:
                existing = series.get_all_episodes(season=aired_season, has_location=True)
        result = []
        for episode in episodes:
            self._record(episode)
            selected_season = episode.get('seasonNumber')
            if self.config['dvdorder']:
                selected_season = dvd.get(episode['id'], {}).get('seasonNumber', 0)
            if aired_season is not None and seasons and selected_season not in seasons:
                continue
            if any(ep.indexerid == episode['id'] and needs_metadata(ep) for ep in existing):
                extended = self._record(self.client.get('/episodes/{0}/extended'.format(episode['id']), meta='translations')['data'])
                # Extended episode records use the default numbering, not necessarily aired numbering.
                episode = dict(episode, **{k: v for k, v in extended.items() if k not in ('seasonNumber', 'number')})
                episode['name'] = self._translated(extended, 'name', self.config['language'])
                episode['overview'] = self._translated(extended, 'overview', self.config['language'])
            mapped = {
                'id': episode['id'], 'seasonnumber': episode.get('seasonNumber'), 'episodenumber': episode.get('number'),
                'episodename': episode.get('name') or '', 'overview': episode.get('overview') or '',
                'firstaired': episode.get('aired'), 'filename': episode.get('image'),
                'absolute_number': episode.get('absoluteNumber'), 'lastupdated': self._timestamp(episode.get('lastUpdated')),
                'runtime': episode.get('runtime'),
            }
            characters = episode.get('characters') or []
            for role, key in [('Director', 'director'), ('Writer', 'writer'), ('Guest Star', 'gueststars')]:
                mapped[key] = '|'.join(c['personName'] for c in characters if c.get('peopleType') == role and c.get('personName'))
            if episode['id'] in dvd:
                mapped['dvd_season'] = dvd[episode['id']].get('seasonNumber')
                mapped['dvd_episodenumber'] = dvd[episode['id']].get('number')
            result.append(mapped)
        return {'episode': result}

    def _get_episodes(self, tvdb_id, specials=False, aired_season=None):
        episodes = self._query_series(tvdb_id, specials, aired_season, full_info=True)['episode']
        for episode in episodes:
            season, number = episode.get('seasonnumber'), episode.get('episodenumber')
            if self.config['dvdorder']:
                dvd_number = episode.get('dvd_episodenumber')
                if dvd_number is None:
                    if app.TVDB_DVD_ORDER_EP_IGNORE:
                        continue
                    season = 0
                else:
                    season, number = episode.get('dvd_season') or 0, dvd_number
            if season is None or number in (None, 0):
                continue
            for key, value in episode.items():
                self._set_item(tvdb_id, int(float(season)), int(float(number)), key, value)

    def _parse_actors(self, tvdb_id):
        actors = Actors()
        for character in self._series(tvdb_id).get('characters') or []:
            if character.get('peopleType') != 'Actor' or not character.get('personName'):
                continue
            actor = Actor()
            actor.update(id=character.get('peopleId'), name=character['personName'], role=character.get('name'),
                         image=character.get('personImgURL') or character.get('image'), sortorder=character.get('sort') or 0)
            actors.append(actor)
        self._set_show_data(tvdb_id, '_actors', actors)

    def _parse_images(self, tvdb_id):
        """Preserve Medusa's artwork structure, resolving season IDs to numbers."""
        record = self._series(tvdb_id)
        types = {r['id']: r for r in self._records(self.client.get('/artwork/types')['data'])}
        order = 'dvd' if self.config['dvdorder'] else 'official'
        seasons = {s['id']: s['number'] for s in record.get('seasons') or [] if (s.get('type') or {}).get('type') == order}
        images = {}
        for art in record.get('artworks') or []:
            info = types.get(art.get('type'), {})
            name = (info.get('name') or '').lower()
            category = next((key for key in ('poster', 'banner', 'background') if key in name), None)
            if not category or not art.get('image'):
                continue
            image_type = {'background': 'fanart'}.get(category, category)
            season = None
            if art.get('seasonId'):
                season = seasons.get(art['seasonId'])
                if season is None or category == 'background':
                    continue
                image_type = 'season' if category == 'poster' else 'seasonwide'
            requested = self.config['image_type']
            if requested and image_type != requested and requested != image_type + '_thumb':
                continue
            language = art.get('language')
            if language and language not in (self._language(self.config['language']), 'eng'):
                continue
            width = art.get('width') or info.get('width') or 1
            height = art.get('height') or info.get('height') or 1
            resolution = '{0}x{1}'.format(width, height)
            bucket = images.setdefault(image_type, {}).setdefault(resolution, {})
            if season is not None:
                bucket = bucket.setdefault(season, {})
            bucket[art['id']] = {'_bannerpath': art['image'], '_thumbnailpath': art.get('thumbnail') or art['image'],
                                 'rating': art.get('score') or 0, 'ratingcount': 1, 'language': language,
                                 'bannertype': image_type, 'bannertype2': resolution}
        self._save_images(tvdb_id, images)
        for image_type in ('poster', 'banner'):
            selected = getattr(self.shows[tvdb_id], image_type, None)
            for bucket in images.get(image_type, {}).values():
                for art in bucket.values():
                    if art['_bannerpath'] == selected:
                        self._set_show_data(tvdb_id, image_type + '_thumb', art['_thumbnailpath'])
        self._set_show_data(tvdb_id, '_banners', images)

    def _get_show_data(self, tvdb_id, language):
        # Publish only complete results: a failed later page must be retried,
        # not treated as a cached show with missing episodes on the next access.
        cached_shows = self.shows
        self.shows = ShowContainer()
        try:
            for key, value in self._get_show_by_id(tvdb_id, request_language=self.config['language'] or language)['series'].items():
                self._set_show_data(tvdb_id, key, value)
            if self.config['episodes_enabled']:
                self._get_episodes(tvdb_id, aired_season=self.config['limit_seasons'])
            if self.config['banners_enabled']:
                self._parse_images(tvdb_id)
            if self.config['actors_enabled']:
                self._parse_actors(tvdb_id)
            show = self.shows[tvdb_id]
        finally:
            self.shows = cached_shows
        self.shows[tvdb_id] = show
        return True

    def get_last_updated_series(self, from_time, weeks=1, filter_show_list=None):
        """Read the complete v4 update feed; stale libraries require a full refresh."""
        if from_time < time.time() - 89 * 86400 and filter_show_list is not None:
            return [show.indexerid for show in filter_show_list]
        since = max(int(from_time), int(time.time() - 89 * 86400))
        updated = set()
        for entity, key in [('series', 'recordId'), ('episodes', 'seriesId')]:
            for data in self.client.pages('/updates', since=since, type=entity):
                updated.update(int(record[key]) for record in self._records(data) if record.get(key))
        if filter_show_list is not None:
            updated.intersection_update(show.indexerid for show in filter_show_list)
        return sorted(updated)

    def get_last_updated_seasons(self, show_list, from_time=None, weeks=1, *args, **kwargs):
        """Compare v4 episode timestamps using the numbering selected for the show."""
        updates = {}
        for show_id in show_list:
            episodes = self._query_series(show_id)['episode']
            key = 'dvd_season' if self.config['dvdorder'] else 'seasonnumber'
            updates[show_id] = sorted({ep[key] for ep in episodes if ep.get(key) is not None and ep['lastupdated'] > (from_time or 0)})
        return updates
