# -*- coding: utf-8 -*-
"""Serve the legacy ``api.imdbws.com`` resources from IMDb's GraphQL API.

The signed iOS web service stopped issuing credentials in December 2026.
Every function here fetches from GraphQL and rebuilds the dictionary the old
endpoint of the same path used to return, so the client and facade keep their
interface. Fields the GraphQL API does not offer are returned as ``None``.
"""
from __future__ import absolute_import, unicode_literals

import re

from .exceptions import ImdbAPIError

PAGE_SIZE = 250  # the largest page the API serves
MAX_PAGES = 40

TITLE_BASE = '''
fragment TitleBase on Title {
  id
  titleText { text }
  originalTitleText { text }
  titleType { id canHaveEpisodes }
  releaseYear { year endYear }
  runtime { seconds }
  primaryImage { id url width height }
  series {
    series {
      id
      titleText { text }
      titleType { id }
      releaseYear { year endYear }
      primaryImage { id url width height }
    }
    episodeNumber { episodeNumber seasonNumber }
    nextEpisode { id }
    previousEpisode { id }
  }
}
'''

NAME_BASE = '''
fragment NameBase on Name {
  id
  nameText { text }
  primaryImage { id url width height }
  akas(first: 20) { edges { node { text } } }
}
'''

CREDIT = '''
  category { id }
  name { id nameText { text } primaryImage { id url width height } }
  attributes { text }
  ... on Cast { characters { name } }
  ... on Crew { jobs { text } }
'''

IMAGE = '''
  id url width height type copyright createdBy
  caption { plainText }
  source { text }
  names { id nameText { text } }
  titles { id titleText { text } titleType { id } releaseYear { year } }
'''

VIDEO = '''
  id
  name { value }
  description { value }
  runtime { value }
  contentType { displayName { value } }
  thumbnail { url width height }
  primaryTitle { id titleText { text } }
  playbackURLs { url videoMimeType videoDefinition }
'''

NEWS = '''
  id externalUrl date byline
  articleTitle { plainText }
  text { plainText }
  source { homepage { label url } }
  image { id url width height }
'''

AWARD = '''
  id isWinner
  award {
    id text year
    category { text }
    notes { plainText }
    eventEdition { year instanceWithinYear event { id text } }
  }
  awardedEntities {
    ... on AwardedNames {
      names { id nameText { text } }
      secondaryAwardTitles { title { id titleText { text } } }
    }
    ... on AwardedTitles {
      titles { id titleText { text } }
      secondaryAwardNames { name { id nameText { text } } }
    }
  }
'''

TITLE_CORE = '''
query TitleCore($id: ID!) {
  title(id: $id) {
    ...TitleBase
    ratingsSummary { aggregateRating voteCount topRanking { rank } }
    canRate { isRatable }
    metacritic { url metascore { score reviewCount } }
    certificate { rating ratingReason country { id } ratingsBody { id } }
    genres { genres { text } }
    plot { id plotText { plainText } }
    plots(first: 50) {
      total
      edges { node { id plotType author plotText { plainText } } }
    }
    spokenLanguages { spokenLanguages { id } }
    countriesOfOrigin { countries { id } }
    akas(first: 10) { total edges { node { text } } }
    runtimes(first: 20) {
      edges { node { seconds attributes { text } country { id } } }
    }
    productionStatus { currentProductionStage { id text } }
    principalCredits { category { id } credits { %(credit)s } }
    directors: credits(first: 50, filter: {categories: ["director"]}) {
      edges { node { %(credit)s } }
    }
    writers: credits(first: 50, filter: {categories: ["writer"]}) {
      edges { node { %(credit)s } }
    }
    latestTrailer { %(video)s }
    videoStrip(first: 0) { total }
    images(first: 6) { total edges { node { %(image)s } } }
    prestigiousAwardSummary { wins nominations award { text } }
    wins: awardNominations(first: 0, filter: {wins: WINS_ONLY}) { total }
    nominations: awardNominations(first: 0) { total }
    moreLikeThisTitles(first: 12) { edges { node { ...TitleBase } } }
    soundtrack(first: 50) {
      total
      edges { node { id text comments { plainText } } }
    }
    filmingLocations(first: 50) {
      total
      edges {
        node {
          id text
          displayableProperty { qualifiersInMarkdownList { plainText } }
        }
      }
    }
    reviews(first: 0) { total }
    crazyCredits(first: 1) { total edges { node { text { plainText } } } }
    alternateVersions(first: 0) { total }
    episodes { seasons { number } episodes(first: 0) { total } }
    productionBudget { budget { amount currency } }
    domestic: lifetimeGross(boxOfficeArea: DOMESTIC) {
      total { amount currency }
    }
    international: lifetimeGross(boxOfficeArea: INTERNATIONAL) {
      total { amount currency }
    }
    worldwide: lifetimeGross(boxOfficeArea: WORLDWIDE) {
      total { amount currency }
    }
    openingWeekendGross(boxOfficeArea: DOMESTIC) {
      gross { total { amount currency } }
      weekendEndDate
      theaterCount
    }
    technicalSpecifications {
      aspectRatios { items { aspectRatio attributes { text } } }
      cameras { items { camera attributes { text } } }
      colorations { items { text attributes { text } } }
      soundMixes { items { text attributes { text } } }
      laboratories { items { laboratory attributes { text } } }
      negativeFormats { items { negativeFormat attributes { text } } }
      printedFormats { items { printedFormat attributes { text } } }
      processes { items { process attributes { text } } }
      filmLengths { items { filmLength numReels } }
    }
  }
}
''' % {'credit': CREDIT, 'video': VIDEO, 'image': IMAGE} + TITLE_BASE

NAME_CORE = '''
query NameCore($id: ID!) {
  name(id: $id) {
    ...NameBase
    birthDate { dateComponents { day month year } }
    deathDate { dateComponents { day month year } }
    birthLocation { text }
    deathLocation { text }
    deathCause { text }
    birthName { text }
    height { measurement { value unit } }
    nickNames { text }
    bios(first: 20) {
      edges { node { id text { plainText } author { plainText } } }
    }
    primaryProfessions { category { id } }
    actress: credits(first: 0, filter: {categories: ["actress"]}) { total }
    actor: credits(first: 0, filter: {categories: ["actor"]}) { total }
    knownFor(first: 10) {
      edges {
        node {
          title { ...TitleBase }
          summary {
            principalCategory { id }
            principalCharacters { name }
            principalJobs { text }
            yearRange { year endYear }
          }
        }
      }
    }
    trivia(first: 5) { edges { node { id text { plainText } } } }
    quotes(first: 5) { edges { node { id text { plainText } } } }
    trademarks(first: 20) { edges { node { text { plainText } } } }
    spouses {
      spouse { name { id nameText { text } } asMarkdown { plainText } }
      timeRange {
        fromDate { dateComponents { day month year } }
        toDate { dateComponents { day month year } }
      }
      attributes { text }
      current
    }
    videos(first: 0) { total }
  }
}
''' + NAME_BASE + TITLE_BASE

CONNECTION = '''
query %(operation)s($id: ID!, $first: Int!, $after: %(cursor)s) {
  %(root)s(id: $id) {
    ...%(base)s
    %(open)s
    conn: %(field)s(first: $first, after: $after%(arguments)s) {
      total
      pageInfo { hasNextPage endCursor }
      edges { node { %(node)s } }
    }
    %(close)s
  }
}
'''

CHART = '''
query Chart($first: Int!) {
  chartTitles(first: $first, chart: {chartType: %s}) {
    edges { currentRank node { ...TitleBase } }
  }
}
''' + TITLE_BASE

POPULAR_TITLES = '''
query PopularTitles($first: Int!) {
  advancedTitleSearch(
    first: $first, sort: {sortBy: POPULARITY, sortOrder: ASC}
  ) {
    edges { node { title { ...TitleBase } } }
  }
}
''' + TITLE_BASE

METACRITIC = '''
query Metacritic($id: ID!) {
  title(id: $id) {
    ...TitleBase
    metacritic {
      url
      metascore { score reviewCount }
      reviews(first: 250) {
        edges { node { reviewer score site url quote { value } } }
      }
    }
  }
}
''' + TITLE_BASE

WATCH_OPTIONS = '''
query WatchOptions($id: ID!) {
  title(id: $id) {
    ...TitleBase
    watchOptionsByCategory {
      categorizedWatchOptionsList {
        categoryName { value }
        watchOptions {
          title { value }
          description { value }
          shortDescription { value }
          link(platform: WEB)
          provider { id name { value } }
        }
      }
    }
  }
}
''' + TITLE_BASE


def dig(data, *path):
    """Follow ``path`` through nested dicts, ``None`` if a step is missing."""
    for key in path:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def nodes(connection):
    return [edge['node'] for edge in (dig(connection, 'edges') or ()) if dig(edge, 'node')]


def texts(items, key='text'):
    return [item[key] for item in (items or ()) if dig(item, key)]


def compact(data):
    """Drop ``None`` values, the old API left absent fields out."""
    return {key: value for key, value in data.items() if value is not None}


def title_path(imdb_id):
    return '/title/{0}/'.format(imdb_id)


def name_path(imdb_id):
    return '/name/{0}/'.format(imdb_id)


def partial_date(components):
    """``YYYY``, ``YYYY-MM`` or ``YYYY-MM-DD`` from date components."""
    if not components or not components.get('year'):
        return None
    date = '{0:04d}'.format(components['year'])
    if components.get('month'):
        date += '-{0:02d}'.format(components['month'])
        if components.get('day'):
            date += '-{0:02d}'.format(components['day'])
    return date


def legacy_name_text(name):
    first, _, last = (name or '').rpartition(' ')
    return '{0}, {1}'.format(last, first) if first else name


def image(data, owner_path=None):
    if not data or not data.get('url'):
        return None
    image_id = data.get('id')
    if image_id and owner_path:
        image_id = '{0}images/{1}'.format(owner_path, image_id)
    return compact(
        {
            'id': image_id,
            'url': data['url'],
            'height': data.get('height'),
            'width': data.get('width'),
        }
    )


def title_base(title):
    """The ``base`` title dictionary shared by most title resources."""
    path = title_path(title['id'])
    type_id = dig(title, 'titleType', 'id')
    runtime = dig(title, 'runtime', 'seconds')
    base = {
        '@type': 'imdb.api.title.title',
        'id': path,
        'image': image(title.get('primaryImage'), path),
        'runningTimeInMinutes': runtime // 60 if runtime is not None else None,
        'title': dig(title, 'titleText', 'text'),
        'titleType': type_id,
        'year': dig(title, 'releaseYear', 'year'),
    }
    if dig(title, 'titleType', 'canHaveEpisodes'):
        base['seriesStartYear'] = dig(title, 'releaseYear', 'year')
        base['seriesEndYear'] = dig(title, 'releaseYear', 'endYear')
    series = title.get('series')
    if series:
        parent = series.get('series') or {}
        base['episode'] = dig(series, 'episodeNumber', 'episodeNumber')
        base['season'] = dig(series, 'episodeNumber', 'seasonNumber')
        base['nextEpisode'] = _optional_title_path(series, 'nextEpisode')
        base['previousEpisode'] = _optional_title_path(
            series, 'previousEpisode'
        )
        if parent.get('id'):
            parent_path = title_path(parent['id'])
            base['parentTitle'] = compact(
                {
                    '@type': 'imdb.api.title.base',
                    'id': parent_path,
                    'image': image(parent.get('primaryImage'), parent_path),
                    'title': dig(parent, 'titleText', 'text'),
                    'titleType': dig(parent, 'titleType', 'id'),
                    'year': dig(parent, 'releaseYear', 'year'),
                }
            )
    return compact(base)


def _optional_title_path(series, key):
    imdb_id = dig(series, key, 'id')
    return title_path(imdb_id) if imdb_id else None


def title_summary(title, resource_type, **extra):
    """Resource carrying the short title fields at its top level."""
    base = title_base(title)
    resource = {'@type': 'imdb.api.title.{0}'.format(resource_type)}
    for key in ('id', 'title', 'titleType', 'year'):
        if key in base:
            resource[key] = base[key]
    resource.update(extra)
    return resource


def name_summary(name):
    path = name_path(name['id'])
    text = dig(name, 'nameText', 'text')
    return compact(
        {
            'id': path,
            'name': text,
            'legacyNameText': legacy_name_text(text),
            'image': image(name.get('primaryImage'), path),
        }
    )


def credit(data, with_job=True):
    """A person credited on a title."""
    name = dig(data, 'name') or {}
    if not name.get('id'):
        return None
    item = name_summary(name)
    item['category'] = dig(data, 'category', 'id')
    characters = texts(data.get('characters'), 'name')
    if characters:
        item['characters'] = characters
    attributes = texts(data.get('attributes'))
    if attributes:
        item['attr'] = attributes
    jobs = texts(data.get('jobs'))
    if with_job and jobs:
        item['job'] = jobs[0]
    return item


def credits(items, with_job=True):
    converted = (credit(item, with_job=with_job) for item in items or ())
    return [item for item in converted if item]


def video(data):
    if not dig(data, 'id'):
        return None
    return compact(
        {
            'id': '/videoV2/{0}'.format(data['id']),
            'contentType': dig(data, 'contentType', 'displayName', 'value'),
            'description': dig(data, 'description', 'value'),
            'durationSeconds': dig(data, 'runtime', 'value'),
            'title': dig(data, 'name', 'value'),
            'image': image(data.get('thumbnail')),
            'primaryTitle': compact(
                {
                    'id': _optional_title_path(data, 'primaryTitle'),
                    'title': dig(data, 'primaryTitle', 'titleText', 'text'),
                }
            )
            or None,
            'encodings': [
                compact(
                    {
                        'play': encoding.get('url'),
                        'mimeType': encoding.get('videoMimeType'),
                        'definition': encoding.get('videoDefinition'),
                    }
                )
                for encoding in data.get('playbackURLs') or () if encoding
            ],
        }
    )


def full_image(data, owner_path):
    item = image(data, owner_path)
    if not item:
        return None
    item.update(
        compact(
            {
                'caption': dig(data, 'caption', 'plainText'),
                'type': data.get('type'),
                'languages': texts(data.get('languages'), 'id') or None,
                'copyright': data.get('copyright'),
                'createdBy': data.get('createdBy'),
                'source': dig(data, 'source', 'text'),
            }
        )
    )
    item['relatedNames'] = [
        name_summary(name) for name in data.get('names') or () if dig(name, 'id')
    ]
    item['relatedTitles'] = [
        compact(
            {
                'id': title_path(title['id']),
                'title': dig(title, 'titleText', 'text'),
                'titleType': dig(title, 'titleType', 'id'),
                'year': dig(title, 'releaseYear', 'year'),
            }
        )
        for title in data.get('titles') or () if dig(title, 'id')
    ]
    return item


def news_item(data):
    return compact(
        {
            'id': '/news/{0}'.format(data['id']),
            'head': dig(data, 'articleTitle', 'plainText'),
            'body': dig(data, 'text', 'plainText'),
            'link': data.get('externalUrl'),
            'publishDateTime': data.get('date'),
            'byline': data.get('byline'),
            'image': image(data.get('image')),
            'source': compact(
                {
                    'label': dig(data, 'source', 'homepage', 'label'),
                    'link': dig(data, 'source', 'homepage', 'url'),
                }
            )
            or None,
        }
    )


def award(data):
    details = data.get('award') or {}
    edition = details.get('eventEdition') or {}
    entities = data.get('awardedEntities') or {}
    titles = list(entities.get('titles') or ())
    titles += [
        item['title']
        for item in entities.get('secondaryAwardTitles') or ()
        if item.get('title')
    ]
    names = list(entities.get('names') or ())
    names += [
        item['name']
        for item in entities.get('secondaryAwardNames') or ()
        if item.get('name')
    ]
    return compact(
        {
            'awardNominationId': '/awards/{0}'.format(data['id']),
            'awardName': details.get('text'),
            'category': dig(details, 'category', 'text'),
            'year': details.get('year') or edition.get('year'),
            'isWinner': bool(data.get('isWinner')),
            'eventName': dig(edition, 'event', 'text'),
            'eventId': dig(edition, 'event', 'id'),
            'instanceWithinYear': edition.get('instanceWithinYear'),
            'notes': dig(details, 'notes', 'plainText'),
            'nominations': {
                'titles': [
                    compact(
                        {
                            'id': title_path(title['id']),
                            'title': dig(title, 'titleText', 'text'),
                        }
                    )
                    for title in titles
                ],
                'names': [name_summary(name) for name in names],
            },
        }
    )


def votes(data):
    score = data.get('interestScore') or {}
    voted = score.get('usersVoted')
    interested = score.get('usersInterested')
    if voted is None or interested is None:
        return None
    return {'up': interested, 'down': voted - interested}


class Fetcher(object):
    """Builds legacy resources for one client."""

    def __init__(self, client):
        self._client = client

    # -- transport ---------------------------------------------------------

    def _root(self, data, root, imdb_id):
        node = (data or {}).get(root)
        missing = 'titleType' if root == 'title' else 'nameText'
        if not node or not node.get(missing):
            # Unknown ids come back as an object with every field null.
            raise LookupError('Resource {0} not found'.format(imdb_id))
        if root == 'title' and not re.fullmatch(r'tt[0-9]+', node.get('id') or ''):
            raise ImdbAPIError('Missing IMDb title identity')
        return node

    def title_core(self, imdb_id):
        data = self._client._graphql_cached(TITLE_CORE, {'id': imdb_id})
        return self._root(data, 'title', imdb_id)

    def name_core(self, imdb_id):
        data = self._client._graphql_cached(NAME_CORE, {'id': imdb_id})
        return self._root(data, 'name', imdb_id)

    def connection(
        self,
        root,
        imdb_id,
        field,
        node,
        arguments='',
        limit=None,
        wrap=None,
        cursor='ID',
    ):
        """Return ``(root node, items, total)`` following every page."""
        query = CONNECTION % {
            'operation': root.title() + field[0].upper() + field[1:],
            'root': root,
            'base': 'TitleBase' if root == 'title' else 'NameBase',
            'open': '{0} {{'.format(wrap) if wrap else '',
            'close': '}' if wrap else '',
            'field': field,
            'arguments': ', ' + arguments if arguments else '',
            'node': node,
            'cursor': cursor,
        } + (TITLE_BASE if root == 'title' or '...TitleBase' in node else '')
        if root == 'name':
            query += NAME_BASE
        items = []
        first_page = None
        after = None
        for _ in range(MAX_PAGES):
            size = PAGE_SIZE
            if limit is not None:
                size = min(PAGE_SIZE, limit - len(items))
            data = self._client._graphql(
                query, {'id': imdb_id, 'first': size, 'after': after}
            )
            page = self._root(data, root, imdb_id)
            first_page = first_page or page
            conn = dig(page, wrap, 'conn') if wrap else page.get('conn')
            # Missing or truncated listings must not masquerade as successful empties.
            if not isinstance(dig(conn, 'edges'), list):
                raise ImdbAPIError('Missing IMDb {0} listing'.format(field))
            page_items = nodes(conn)
            if field in ('episodes', 'companyCredits') and len(page_items) != len(conn['edges']):
                raise ImdbAPIError('Incomplete IMDb {0} listing'.format(field))
            items.extend(page_items)
            after = dig(conn, 'pageInfo', 'endCursor')
            done = limit is not None and len(items) >= limit
            if done or not dig(conn, 'pageInfo', 'hasNextPage') or not after:
                break
        first_conn = dig(first_page, wrap, 'conn') if wrap else first_page['conn']
        total = dig(first_conn, 'total')
        if field in ('episodes', 'companyCredits') and (
            dig(conn, 'pageInfo', 'hasNextPage') or (total is not None and len(items) < total)
        ):
            raise ImdbAPIError('Incomplete IMDb {0} listing'.format(field))
        return first_page, items, len(items) if total is None else total

    # -- routing -----------------------------------------------------------

    def fetch(self, path, params=None):
        params = params or {}
        if path.endswith('title-auxiliary-v31.jstl/render'):
            return self.title_auxiliary_template(params['tconst'])
        if path.endswith('tv-episodes-v2.jstl/render'):
            return self.episodes_detailed(params)
        if path.endswith('top-crew.jstl/render'):
            return self.top_crew(params['tconst'])
        match = re.match(r'^/(title|name|chart)/([^/]+)(?:/([^/]+))?/?$', path)
        if not match:
            raise LookupError('Resource {0} not found'.format(path))
        kind, imdb_id, resource = match.groups()
        if kind == 'chart':
            return {'resource': self.chart(imdb_id)}
        builder = getattr(
            self, '{0}_{1}'.format(kind, resource or ''), None
        )
        if builder is None:
            raise LookupError('Resource {0} not found'.format(path))
        return {'resource': builder(imdb_id)}

    # -- charts ------------------------------------------------------------

    def chart(self, name):
        if name == 'titlemeter':
            data = self._client._graphql(POPULAR_TITLES, {'first': 100})
            titles = [
                node['title']
                for node in nodes(data.get('advancedTitleSearch'))
            ]
        else:
            chart_type = {
                'moviemeter': 'MOST_POPULAR_MOVIES',
                'tvmeter': 'MOST_POPULAR_TV_SHOWS',
            }.get(name)
            if not chart_type:
                raise LookupError('Resource /chart/{0} not found'.format(name))
            data = self._client._graphql(CHART % chart_type, {'first': 100})
            titles = nodes(data.get('chartTitles'))
        ranks = []
        for rank, title in enumerate(titles, start=1):
            if not title.get('id'):
                continue
            base = title_base(title)
            base.pop('@type')
            base['currentRank'] = rank
            ranks.append(base)
        return {
            '@type': 'imdb.api.chart.ranks',
            'id': '/chart/{0}'.format(name),
            'ranks': ranks,
        }

    # -- title resources built from the core query -------------------------

    def _plot(self, title):
        outline = None
        summaries = []
        path = title_path(title['id'])
        for plot in nodes(title.get('plots')):
            text = dig(plot, 'plotText', 'plainText')
            if text is None:
                continue
            item = compact(
                {
                    'id': '{0}plot/{1}'.format(path, plot['id']) if plot.get('id') else None,
                    'text': text,
                    'author': plot.get('author'),
                }
            )
            if plot.get('plotType') == 'OUTLINE' and outline is None:
                outline = item
            elif plot.get('plotType') == 'SUMMARY':
                summaries.append(item)
        if outline is None and dig(title, 'plot', 'plotText', 'plainText') is not None:
            plot = title['plot']
            outline = {'text': plot['plotText']['plainText']}
            if plot.get('id'):
                outline['id'] = '{0}plot/{1}'.format(path, plot['id'])
        return compact(
            {
                '@type': 'imdb.api.title.plots',
                'outline': outline,
                'summaries': summaries,
                'totalSummaries': len(summaries),
            }
        )

    def _top_rank(self, title):
        rank = dig(title, 'ratingsSummary', 'topRanking', 'rank')
        if not rank:
            return None
        series = dig(title, 'titleType', 'canHaveEpisodes')
        return {'rank': rank, 'rankType': 'topTv' if series else 'topMovies'}

    def _ratings(self, title):
        summary = title.get('ratingsSummary') or {}
        top_rank = self._top_rank(title)
        resource = title_summary(
            title,
            'ratings',
            canRate=bool(dig(title, 'canRate', 'isRatable')),
            otherRanks=[top_rank] if top_rank else [],
            ratingCount=summary.get('voteCount'),
            topRank=top_rank['rank'] if top_rank else None,
            bottomRank=None,
        )
        if summary.get('aggregateRating') is not None:
            resource['rating'] = summary['aggregateRating']
        return resource

    def _metacritic(self, title):
        metacritic = title.get('metacritic') or {}
        return {
            '@type': 'imdb.api.title.metacritic.score',
            'metaScore': dig(metacritic, 'metascore', 'score'),
            'metacriticUrl': metacritic.get('url'),
            'reviewCount': dig(metacritic, 'metascore', 'reviewCount') or 0,
            'userRatingCount': None,
            'userScore': None,
        }

    def _locations(self, title):
        return [
            compact(
                {
                    'id': '{0}filminglocations/{1}'.format(
                        title_path(title['id']), location.get('id')
                    ),
                    'location': location.get('text'),
                    'extras': texts(
                        dig(
                            location,
                            'displayableProperty',
                            'qualifiersInMarkdownList',
                        ),
                        'plainText',
                    )
                    or None,
                }
            )
            for location in nodes(title.get('filmingLocations'))
        ]

    def _soundtracks(self, items):
        return [
            compact(
                {
                    'id': '/soundtrack/{0}'.format(item['id']),
                    'name': item.get('text'),
                    'comment': ' '.join(
                        texts(item.get('comments'), 'plainText')
                    )
                    or None,
                }
            )
            for item in items if item.get('id')
        ]

    def _similarities(self, title):
        return [
            title_base(similar)
            for similar in nodes(title.get('moreLikeThisTitles')) if similar.get('id')
        ]

    def _principals(self, title, with_job=True):
        principals = []
        for group in title.get('principalCredits') or ():
            if dig(group, 'category', 'id') != 'cast':
                continue
            for item in credits(group.get('credits'), with_job=with_job):
                # Cast credits are categorised as actor, actress or self.
                item['category'] = item.get('category') or 'actor'
                principals.append(item)
        return principals

    def _running_times(self, title):
        return [
            compact(
                {
                    'timeMinutes': runtime['seconds'] // 60,
                    'attributes': texts(runtime.get('attributes')) or None,
                    'country': dig(runtime, 'country', 'id'),
                }
            )
            for runtime in nodes(title.get('runtimes'))
            if runtime.get('seconds')
        ]

    def _awards_summary(self, title):
        wins = dig(title, 'wins', 'total') or 0
        nominations = (dig(title, 'nominations', 'total') or 0) - wins
        summary = {
            'otherWinsCount': wins,
            'otherNominationsCount': max(nominations, 0),
        }
        prestigious = title.get('prestigiousAwardSummary')
        if prestigious:
            summary['highlighted'] = {
                'awardName': dig(prestigious, 'award', 'text'),
                'count': prestigious.get('wins')
                or prestigious.get('nominations'),
                'isWinner': bool(prestigious.get('wins')),
            }
            won = prestigious.get('wins') or 0
            nominated = prestigious.get('nominations') or 0
            summary['otherWinsCount'] = max(wins - won, 0)
            summary['otherNominationsCount'] = max(nominations - nominated, 0)
        return {'awardsSummary': summary}

    def title_auxiliary(self, imdb_id):
        title = self.title_core(imdb_id)
        return {
            '@type': 'imdb.api.title.auxiliary',
            'base': title_base(title),
            'filmingLocations': self._locations(title),
            'metacriticScore': self._metacritic(title),
            'plot': self._plot(title),
            'ratings': self._ratings(title),
            'similarities': self._similarities(title),
            'soundtrack': self._soundtracks(nodes(title.get('soundtrack'))),
        }

    def title_auxiliary_template(self, imdb_id):
        title = self.title_core(imdb_id)
        base = title_base(title)
        base.pop('@type')
        crew = self.top_crew(imdb_id, title=title)
        certificate = title.get('certificate')
        summary = title.get('ratingsSummary') or {}
        seasons = [
            int(season['number'])
            for season in dig(title, 'episodes', 'seasons') or ()
            if str(dig(season, 'number') or '').isdigit()
        ]
        path = title_path(title['id'])
        crazy_credits = nodes(title.get('crazyCredits'))
        resource = {
            'certificate': compact(
                {
                    'certificate': certificate.get('rating'),
                    'ratingReason': certificate.get('ratingReason'),
                    'ratingsBody': dig(certificate, 'ratingsBody', 'id'),
                    'country': dig(certificate, 'country', 'id'),
                }
            )
            if certificate
            else None,
            'filmingLocations': self._locations(title),
            'metacriticInfo': self._metacritic(title),
            'plot': self._plot(title),
            'principals': self._principals(title, with_job=False),
            'rating': summary.get('aggregateRating'),
            'numberOfVotes': summary.get('voteCount') or 0,
            'canRate': bool(dig(title, 'canRate', 'isRatable')),
            'topRank': self._top_rank(title),
            'userRating': None,
            'alternateTitlesSample': texts(nodes(title.get('akas'))),
            'alternateTitlesCount': dig(title, 'akas', 'total'),
            'hasAlternateVersions': bool(
                dig(title, 'alternateVersions', 'total')
            ),
            'originalTitle': dig(title, 'originalTitleText', 'text'),
            'runningTimes': self._running_times(title),
            'spokenLanguages': texts(
                dig(title, 'spokenLanguages', 'spokenLanguages'), 'id'
            ),
            'origins': texts(
                dig(title, 'countriesOfOrigin', 'countries'), 'id'
            ),
            'similaritiesCount': len(nodes(title.get('moreLikeThisTitles'))),
            'releaseDetails': None,
            'soundtracks': self._soundtracks(nodes(title.get('soundtrack'))),
            'genres': texts(dig(title, 'genres', 'genres')),
            'reviewsTeaser': None,
            'reviewsCount': dig(title, 'reviews', 'total') or 0,
            'hasContentGuide': None,
            'hasSynopsis': any(
                plot.get('plotType') == 'SYNOPSIS'
                for plot in nodes(title.get('plots'))
            ),
            'hasCriticsReviews': bool(
                dig(title, 'metacritic', 'metascore', 'reviewCount')
            ),
            'criticsReviewers': [],
            'crazyCreditsTeaser': dig(
                crazy_credits[0] if crazy_credits else None,
                'text',
                'plainText',
            ),
            'awards': self._awards_summary(title),
            'photos': {
                'images': [
                    item
                    for item in (
                        full_image(data, path)
                        for data in nodes(title.get('images'))
                    )
                    if item
                ],
                'totalImageCount': dig(title, 'images', 'total') or 0,
            },
            'heroImages': [],
            'seasonsInfo': [{'season': season} for season in seasons],
            'productionStatus': compact(
                {
                    'status': dig(
                        title, 'productionStatus', 'currentProductionStage',
                        'id',
                    ),
                }
            )
            or None,
            'directors': crew['directors'],
            'writers': crew['writers'],
            'videos': compact(
                {
                    'totalVideoCount': dig(title, 'videoStrip', 'total') or 0,
                    'mainTrailer': video(title.get('latestTrailer')),
                }
            ),
            'adWidgets': None,
        }
        resource.update(base)
        # The old template always sent these, even without a value.
        for key in ('image', 'runningTimeInMinutes', 'year'):
            resource.setdefault(key, None)
        if resource['image'] is None:
            # The facade treats a missing key as "no image".
            del resource['image']
        return resource

    def top_crew(self, imdb_id, title=None):
        title = title or self.title_core(imdb_id)
        writers = credits(nodes(title.get('writers')))
        creators = []
        for group in title.get('principalCredits') or ():
            if dig(group, 'category', 'id') != 'creator':
                continue
            for item in credits(group.get('credits')):
                item['category'] = 'writer'
                item['job'] = 'creator'
                creators.append(item)
        creator_ids = {creator['id'] for creator in creators}
        writers = creators + [
            writer for writer in writers if writer['id'] not in creator_ids
        ]
        return {
            'directors': credits(nodes(title.get('directors'))),
            'writers': writers,
        }

    def title_principals(self, imdb_id):
        title = self.title_core(imdb_id)
        return {
            '@type': 'imdb.api.title.principals',
            'id': title_path(title['id']),
            'principals': self._principals(title),
        }

    def title_genres(self, imdb_id):
        title = self.title_core(imdb_id)
        genres = dig(title, 'genres', 'genres')
        if genres:
            # A list of null entries is not an explicit empty list.
            genres = texts(genres) or None
        return title_summary(title, 'genres', genres=genres)

    def title_ratings(self, imdb_id):
        return self._ratings(self.title_core(imdb_id))

    def title_plot(self, imdb_id):
        return self._plot(self.title_core(imdb_id))

    def title_plotsynopsis(self, imdb_id):
        title = self.title_core(imdb_id)
        path = title_path(title['id'])
        return title_summary(
            title,
            'plotsynopsis',
            plotSynopses=[
                {
                    'id': '{0}plotsynopsis/{1}'.format(path, plot['id']),
                    'text': dig(plot, 'plotText', 'plainText'),
                }
                for plot in nodes(title.get('plots'))
                if plot.get('plotType') == 'SYNOPSIS'
            ],
        )

    def title_similarities(self, imdb_id):
        title = self.title_core(imdb_id)
        return {
            '@type': 'imdb.api.title.similarities',
            'base': title_base(title),
            'id': title_path(title['id']),
            'similarities': self._similarities(title),
        }

    def title_business(self, imdb_id):
        title = self.title_core(imdb_id)
        aggregations = []
        for key, area in (
            ('worldwide', 'World-wide'),
            ('domestic', 'Domestic'),
            ('international', 'International'),
        ):
            total = dig(title, key, 'total')
            if total:
                aggregations.append(
                    {'area': area, 'areaName': area, 'total': total}
                )
        domestic = dig(title, 'domestic', 'total')
        opening = title.get('openingWeekendGross') or {}
        opening_total = dig(opening, 'gross', 'total')
        resource = title_summary(
            title,
            'business',
            gross={
                'aggregations': aggregations,
                'regional': [
                    {
                        'region': 'XNDOM',
                        'regionName': 'Domestic',
                        'total': domestic,
                    }
                ]
                if domestic
                else [],
            },
            openingWeekendGross={
                'regional': [
                    compact(
                        {
                            'region': 'XNDOM',
                            'regionName': 'Domestic',
                            'total': opening_total,
                            'weekendEndDate': opening.get('weekendEndDate'),
                            'theaterCount': opening.get('theaterCount'),
                        }
                    )
                ]
                if opening_total
                else [],
            },
        )
        budget = dig(title, 'productionBudget', 'budget')
        if budget:
            resource['budget'] = budget
        return resource

    def title_technical(self, imdb_id):
        title = self.title_core(imdb_id)
        specs = title.get('technicalSpecifications') or {}

        def items(group, key):
            return [
                compact(
                    {
                        'value': item.get(key),
                        'attributes': texts(item.get('attributes')) or None,
                    }
                )
                for item in dig(specs, group, 'items') or ()
            ]

        return title_summary(
            title,
            'technical',
            aspectRatios=items('aspectRatios', 'aspectRatio'),
            cameras=items('cameras', 'camera'),
            colorations=items('colorations', 'text'),
            soundMixes=items('soundMixes', 'text'),
            laboratories=items('laboratories', 'laboratory'),
            negativeFormats=items('negativeFormats', 'negativeFormat'),
            printedFormats=items('printedFormats', 'printedFormat'),
            processes=items('processes', 'process'),
            filmLengths=[
                compact(
                    {
                        'lengthMeters': item.get('filmLength'),
                        'numReels': item.get('numReels'),
                    }
                )
                for item in dig(specs, 'filmLengths', 'items') or ()
            ],
        )

    # -- title resources with their own queries ----------------------------

    def title_fullcredits(self, imdb_id):
        title, items, total = self.connection(
            'title', imdb_id, 'credits', CREDIT
        )
        grouped = {}
        for item in credits(items):
            category = item['category']
            if category in ('actor', 'actress', 'self'):
                category = 'cast'
            grouped.setdefault(category, []).append(item)
        return {
            '@type': 'imdb.api.title.fullcredits',
            'base': title_base(title),
            'id': title_path(title['id']),
            'creditsSummary': {
                'totalCredits': total,
                'categories': {
                    category: len(members)
                    for category, members in grouped.items()
                },
            },
            'credits': grouped,
        }

    def title_releases(self, imdb_id):
        title, items, _ = self.connection(
            'title',
            imdb_id,
            'releaseDates',
            'day month year country { id } attributes { text }',
        )
        releases = []
        for item in items:
            date = partial_date(item)
            region = dig(item, 'country', 'id')
            if not date:
                continue
            attributes = texts(item.get('attributes'))
            releases.append(
                compact(
                    {
                        'date': date,
                        'region': region,
                        'premiere': 'premiere' in attributes,
                        'wide': not attributes,
                        'attributes': attributes or None,
                    }
                )
            )
        if not releases:
            # The old API answered 404 for titles without release dates.
            raise LookupError('Resource {0} not found'.format(imdb_id))
        return title_summary(title, 'releases', releases=releases)

    def _spoiler_split(self, imdb_id, field, resource, node):
        title, items, _ = self.connection('title', imdb_id, field, node)
        path = title_path(title['id'])
        groups = {'spoilt': [], 'unspoilt': []}
        for item in items:
            key = 'spoilt' if item.get('isSpoiler') else 'unspoilt'
            groups[key].append(
                compact(
                    {
                        'id': '{0}{1}/{2}'.format(path, resource, item['id']),
                        'text': dig(item, 'text', 'plainText'),
                        'category': dig(item, 'category', 'id'),
                        'interestingVotes': votes(item),
                    }
                )
            )
        return title_summary(title, resource, **groups)

    def title_trivia(self, imdb_id):
        return self._spoiler_split(
            imdb_id,
            'trivia',
            'trivia',
            'id isSpoiler text { plainText } category { id } '
            'interestScore { usersVoted usersInterested }',
        )

    def title_goofs(self, imdb_id):
        return self._spoiler_split(
            imdb_id,
            'goofs',
            'goofs',
            'id isSpoiler text { plainText } category { id } '
            'interestScore { usersVoted usersInterested }',
        )

    def title_quotes(self, imdb_id):
        title, items, _ = self.connection(
            'title',
            imdb_id,
            'quotes',
            'id isSpoiler interestScore { usersVoted usersInterested } '
            'lines { text stageDirection characters { character '
            'name { id } } }',
        )
        path = title_path(title['id'])
        quotes = []
        for item in items:
            lines = []
            for line in item.get('lines') or ():
                characters = [
                    compact(
                        {
                            'character': character.get('character'),
                            'nameId': name_path(character['name']['id'])
                            if dig(character, 'name', 'id')
                            else None,
                        }
                    )
                    for character in line.get('characters') or ()
                ]
                lines.append(
                    compact(
                        {
                            'text': line.get('text'),
                            'stageDirection': line.get('stageDirection'),
                            'characters': characters or None,
                        }
                    )
                )
            quotes.append(
                compact(
                    {
                        'id': '{0}quotes/{1}'.format(path, item['id']),
                        'spoiler': bool(item.get('isSpoiler')),
                        'interestingVotes': votes(item),
                        'lines': lines,
                    }
                )
            )
        return title_summary(title, 'quotes', quotes=quotes)

    def title_soundtracks(self, imdb_id):
        title, items, _ = self.connection(
            'title', imdb_id, 'soundtrack', 'id text comments { plainText }'
        )
        return title_summary(
            title, 'soundtracks', soundtracks=self._soundtracks(items)
        )

    def title_connections(self, imdb_id):
        title, items, _ = self.connection(
            'title',
            imdb_id,
            'connections',
            'associatedTitle { ...TitleBase } category { id text } '
            'description { plainText }',
        )
        connections = []
        for item in items:
            if not dig(item, 'associatedTitle', 'id'):
                continue
            connection = title_base(item['associatedTitle'])
            connection.pop('@type')
            connection.update(
                compact(
                    {
                        'type': dig(item, 'category', 'id'),
                        'typeText': dig(item, 'category', 'text'),
                        'text': dig(item, 'description', 'plainText'),
                    }
                )
            )
            connections.append(connection)
        return {
            '@type': 'imdb.api.title.connections',
            'base': title_base(title),
            'connections': connections,
        }

    def title_taglines(self, imdb_id):
        title, items, _ = self.connection(
            'title', imdb_id, 'taglines', 'text'
        )
        return title_summary(title, 'taglines', taglines=texts(items))

    def title_keywords(self, imdb_id):
        title, items, _ = self.connection(
            'title', imdb_id, 'keywords', 'text'
        )
        return title_summary(title, 'keywords', keywords=texts(items))

    def title_companies(self, imdb_id):
        title, items, _ = self.connection(
            'title',
            imdb_id,
            'companyCredits',
            'company { id companyText { text } } category { id } '
            'countries { id } yearsInvolved { year endYear } '
            'attributes { text }',
        )
        grouped = {}
        for item in items:
            category = dig(item, 'category', 'id') or 'other'
            grouped.setdefault(category, []).append(
                compact(
                    {
                        'company': compact(
                            {
                                'id': '/company/{0}/'.format(
                                    dig(item, 'company', 'id')
                                ),
                                'name': dig(
                                    item, 'company', 'companyText', 'text'
                                ),
                            }
                        ),
                        'attributes': texts(item.get('attributes')) or None,
                        'regions': texts(item.get('countries'), 'id') or None,
                        'startYear': dig(item, 'yearsInvolved', 'year'),
                        'endYear': dig(item, 'yearsInvolved', 'endYear'),
                    }
                )
            )
        return title_summary(title, 'companies', **grouped)

    def title_awards(self, imdb_id):
        title, items, _ = self.connection(
            'title', imdb_id, 'awardNominations', AWARD
        )
        return {
            '@type': 'imdb.api.title.awards',
            'awards': [award(item) for item in items],
            'id': title_path(title['id']),
        }

    def title_certificates(self, imdb_id):
        title, items, _ = self.connection(
            'title',
            imdb_id,
            'certificates',
            'rating ratingReason country { id } attributes { text } '
            'ratingsBody { id }',
        )
        certificates = {}
        for item in items:
            country = dig(item, 'country', 'id')
            if not country:
                continue
            certificates.setdefault(country, []).append(
                compact(
                    {
                        'certificate': item.get('rating'),
                        'country': country,
                        'attributes': texts(item.get('attributes')) or None,
                        'ratingReason': item.get('ratingReason'),
                        'ratingsBody': dig(item, 'ratingsBody', 'id'),
                    }
                )
            )
        return title_summary(title, 'certificates', certificates=certificates)

    def title_filminglocations(self, imdb_id):
        title, items, _ = self.connection(
            'title',
            imdb_id,
            'filmingLocations',
            'id text displayableProperty { qualifiersInMarkdownList '
            '{ plainText } }',
        )
        return title_summary(
            title,
            'filminglocations',
            locations=self._locations(
                {'id': title['id'], 'filmingLocations': _edges(items)}
            ),
        )

    def title_crazycredits(self, imdb_id):
        title, items, _ = self.connection(
            'title',
            imdb_id,
            'crazyCredits',
            'id text { plainText } '
            'interestScore { usersVoted usersInterested }',
        )
        path = title_path(title['id'])
        return title_summary(
            title,
            'crazycredits',
            crazycredits=[
                compact(
                    {
                        'id': '{0}crazycredits/{1}'.format(path, item['id']),
                        'text': dig(item, 'text', 'plainText'),
                        'interestingVotes': votes(item),
                    }
                )
                for item in items
            ],
        )

    def title_versions(self, imdb_id):
        title, akas, _ = self.connection(
            'title',
            imdb_id,
            'akas',
            'text country { id } language { id } attributes { text }',
        )
        _, versions, _ = self.connection(
            'title', imdb_id, 'alternateVersions', 'text { plainText }'
        )
        core = self.title_core(imdb_id)
        specs = core.get('technicalSpecifications') or {}
        colorations = texts(dig(specs, 'colorations', 'items'))
        sound_mixes = texts(dig(specs, 'soundMixes', 'items'))
        return title_summary(
            title,
            'versions',
            alternateTitles=[
                compact(
                    {
                        'title': aka.get('text'),
                        'region': dig(aka, 'country', 'id'),
                        'language': dig(aka, 'language', 'id'),
                        'attributes': texts(aka.get('attributes')) or None,
                    }
                )
                for aka in akas
            ],
            alternateVersions=[
                dig(version, 'text', 'plainText') for version in versions
            ],
            colorations=sorted(set(colorations)),
            defaultTitle=dig(core, 'titleText', 'text'),
            silent='Silent' in sound_mixes,
            spokenLanguages=texts(
                dig(core, 'spokenLanguages', 'spokenLanguages'), 'id'
            ),
            originalTitle=dig(core, 'originalTitleText', 'text'),
            origins=texts(dig(core, 'countriesOfOrigin', 'countries'), 'id'),
            runningTimes=self._running_times(core),
        )

    def title_userreviews(self, imdb_id):
        title, items, total = self.connection(
            'title',
            imdb_id,
            'reviews',
            'id authorRating submissionDate spoiler '
            'author { nickName userId } '
            'helpfulness { upVotes downVotes } '
            'summary { originalText } '
            'text { originalText { plainText } }',
            limit=25,
        )
        path = title_path(title['id'])
        return {
            '@type': 'imdb.api.title.userreviews',
            'base': title_base(title),
            'paginationKey': None,
            'reviews': [
                compact(
                    {
                        'id': '{0}userreviews/{1}'.format(path, item['id']),
                        'author': compact(
                            {
                                'displayName': dig(item, 'author', 'nickName'),
                                'userId': '/user/{0}/'.format(
                                    dig(item, 'author', 'userId')
                                ),
                            }
                        ),
                        'authorRating': item.get('authorRating'),
                        'interestingVotes': {
                            'up': dig(item, 'helpfulness', 'upVotes') or 0,
                            'down': dig(item, 'helpfulness', 'downVotes')
                            or 0,
                        },
                        'reviewTitle': dig(item, 'summary', 'originalText'),
                        'reviewText': dig(
                            item, 'text', 'originalText', 'plainText'
                        ),
                        'spoiler': bool(item.get('spoiler')),
                        'submissionDate': item.get('submissionDate'),
                        'titleId': path,
                    }
                )
                for item in items
            ],
            'totalReviews': total,
        }

    def title_metacritic(self, imdb_id):
        data = self._client._graphql(METACRITIC, {'id': imdb_id})
        title = self._root(data, 'title', imdb_id)
        score = self._metacritic(title)
        return {
            '@type': 'imdb.api.title.metacritic',
            'id': title_path(title['id']),
            'metaScore': score['metaScore'],
            'metacriticUrl': score['metacriticUrl'],
            'reviewCount': score['reviewCount'],
            'userRatingCount': None,
            'userScore': None,
            'reviews': [
                compact(
                    {
                        'quote': dig(review, 'quote', 'value'),
                        'reviewer': review.get('reviewer'),
                        'reviewSite': review.get('site'),
                        'reviewUrl': review.get('url'),
                        'score': review.get('score'),
                    }
                )
                for review in nodes(dig(title, 'metacritic', 'reviews'))
            ],
            'title': dig(title, 'titleText', 'text'),
        }

    def title_images(self, imdb_id):
        title, items, total = self.connection(
            'title', imdb_id, 'images', IMAGE + ' languages { id }', limit=PAGE_SIZE
        )
        return self._images(title_path(title['id']), items, total, 'title')

    def _images(self, path, items, total, kind):
        images = (full_image(item, path) for item in items)
        return {
            '@type': 'imdb.api.{0}.images'.format(kind),
            'images': [item for item in images if item],
            'totalImageCount': total,
        }

    def _videos(self, items):
        videos = [video(item) for item in items]
        counts = {}
        for item in videos:
            content_type = item.get('contentType') or 'Other'
            counts[content_type] = counts.get(content_type, 0) + 1
        return videos, [
            {'contentType': content_type, 'count': count}
            for content_type, count in sorted(counts.items())
        ]

    def title_videos(self, imdb_id):
        title, items, total = self.connection(
            'title', imdb_id, 'videoStrip', VIDEO, limit=100
        )
        videos, counts = self._videos(items)
        base = title_base(title)
        return {
            '@type': 'imdb.api.title.videos',
            'id': base['id'],
            'image': base.get('image'),
            'size': total,
            'title': base.get('title'),
            'titleType': base.get('titleType'),
            'videoCounts': counts,
            'videos': videos,
            'year': base.get('year'),
        }

    def title_news(self, imdb_id):
        title, items, total = self.connection(
            'title', imdb_id, 'news', NEWS, limit=100, cursor='String'
        )
        return title_summary(
            title,
            'news',
            items=[news_item(item) for item in items],
            label=dig(title, 'titleText', 'text'),
            total=total,
        )

    def title_watchoptions(self, imdb_id):
        data = self._client._graphql(WATCH_OPTIONS, {'id': imdb_id})
        title = self._root(data, 'title', imdb_id)
        groups = []
        categories = dig(
            title, 'watchOptionsByCategory', 'categorizedWatchOptionsList'
        )
        for category in categories or ():
            options = []
            for option in category.get('watchOptions') or ():
                provider_id = dig(option, 'provider', 'id') or ''
                options.append(
                    compact(
                        {
                            'primaryText': dig(
                                option, 'provider', 'name', 'value'
                            )
                            or dig(option, 'title', 'value'),
                            'secondaryText': dig(
                                option, 'description', 'value'
                            ),
                            'link': {'uri': option.get('link')},
                            'provider': {
                                'providerId': provider_id.rsplit('.', 1)[-1],
                            },
                        }
                    )
                )
            groups.append(
                {
                    'displayName': dig(category, 'categoryName', 'value'),
                    'watchOptions': options,
                }
            )
        return title_summary(title, 'watchoptions', optionGroups=groups)

    # -- episodes ----------------------------------------------------------

    EPISODE = '''
      ...TitleBase
      releaseDate { day month year }
      plot { plotText { plainText } }
      ratingsSummary { aggregateRating voteCount }
    '''

    def _series(self, imdb_id):
        title = self.title_core(imdb_id)
        if not dig(title, 'titleType', 'canHaveEpisodes'):
            raise LookupError('Resource {0} not found'.format(imdb_id))
        return title

    def title_episodes(self, imdb_id):
        series = self._series(imdb_id)
        _, items, _ = self.connection(
            'title', imdb_id, 'episodes', '...TitleBase', wrap='episodes'
        )
        # A confirmed empty listing is valid for Medusa's updater.
        seasons = {}
        for item in items:
            if not re.fullmatch(r'tt[0-9]+', item.get('id') or ''):
                raise ImdbAPIError('Missing IMDb episode identity')
            base = title_base(item)
            episode = compact(
                {
                    'id': base['id'],
                    'episode': base.get('episode'),
                    'season': base.get('season'),
                    'title': base.get('title'),
                    'image': base.get('image'),
                    'titleType': base.get('titleType'),
                    'year': base.get('year'),
                }
            )
            seasons.setdefault(base.get('season'), []).append(episode)
        numbered = sorted(key for key in seasons if key is not None)
        resource = [
            {'season': season, 'episodes': seasons[season]}
            for season in numbered
        ]
        if None in seasons:
            resource.append({'episodes': seasons[None]})
        return {
            '@type': 'imdb.api.title.episodes',
            'base': title_base(series),
            'id': title_path(series['id']),
            'seasons': resource,
        }

    def episodes_detailed(self, params):
        imdb_id = params['tconst']
        series = self._series(imdb_id)
        season = int(params['season']) + 1  # the old API was zero indexed
        start = int(params.get('start') or 0)
        end = int(params['end']) if params.get('end') is not None else None
        _, items, total = self.connection(
            'title',
            imdb_id,
            'episodes',
            self.EPISODE,
            arguments='filter: {{includeSeasons: ["{0}"]}}'.format(season),
            wrap='episodes',
        )
        path_region = params.get('region') or self._client.region
        episodes = []
        for item in items[start:end]:
            base = title_base(item)
            base.pop('@type')
            summary = item.get('ratingsSummary') or {}
            base.update(
                compact(
                    {
                        'releaseDate': partial_date(item.get('releaseDate')),
                        'plot': dig(item, 'plot', 'plotText', 'plainText'),
                        'rating': summary.get('aggregateRating'),
                        'ratingCount': summary.get('voteCount'),
                    }
                )
            )
            episodes.append(base)
        return {
            'allSeasons': [
                int(item['number'])
                for item in dig(series, 'episodes', 'seasons') or ()
                if str(dig(item, 'number') or '').isdigit()
            ],
            'end': end,
            'episodes': episodes,
            'region': path_region,
            'season': season - 1,
            'seriesTitle': dig(series, 'titleText', 'text'),
            'start': start,
            'totalEpisodes': total,
        }

    # -- names -------------------------------------------------------------

    def _gender(self, name):
        professions = {
            dig(item, 'category', 'id')
            for item in name.get('primaryProfessions') or ()
        }
        actress = dig(name, 'actress', 'total') or 'actress' in professions
        actor = dig(name, 'actor', 'total') or 'actor' in professions
        if actress and not actor:
            return 'female'
        if actor and not actress:
            return 'male'
        # GraphQL has no gender field, fall back on the biography's pronouns.
        text = ' '.join(
            dig(bio, 'text', 'plainText') or ''
            for bio in nodes(name.get('bios'))
        ).lower()
        female = len(re.findall(r'\b(?:she|her)\b', text))
        male = len(re.findall(r'\b(?:he|his|him)\b', text))
        if female > male:
            return 'female'
        if male > female:
            return 'male'
        return None

    def _name_base(self, name):
        path = name_path(name['id'])
        base = name_summary(name)
        height = dig(name, 'height', 'measurement') or {}
        centimeters = None
        if height.get('value') and height.get('unit') == 'CENTIMETER':
            centimeters = height['value']
        spouses = []
        for item in name.get('spouses') or ():
            spouse_id = dig(item, 'spouse', 'name', 'id')
            spouses.append(
                compact(
                    {
                        'id': name_path(spouse_id) if spouse_id else None,
                        'name': dig(
                            item, 'spouse', 'name', 'nameText', 'text'
                        )
                        or dig(item, 'spouse', 'asMarkdown', 'plainText'),
                        'fromDate': partial_date(
                            dig(
                                item, 'timeRange', 'fromDate',
                                'dateComponents',
                            )
                        ),
                        'toDate': partial_date(
                            dig(item, 'timeRange', 'toDate', 'dateComponents')
                        ),
                        'attributes': ' '.join(
                            '({0})'.format(text)
                            for text in texts(item.get('attributes'))
                        )
                        or None,
                        'current': item.get('current'),
                    }
                )
            )
        bios = [
            compact(
                {
                    'id': '{0}bio/{1}'.format(path, bio['id']),
                    'text': dig(bio, 'text', 'plainText'),
                    'author': dig(bio, 'author', 'plainText'),
                    'language': 'en',
                }
            )
            for bio in nodes(name.get('bios'))
            if dig(bio, 'text', 'plainText')
        ]
        base.update(
            compact(
                {
                    '@type': 'imdb.api.name.base',
                    'akas': texts(nodes(name.get('akas'))) or None,
                    'birthDate': partial_date(
                        dig(name, 'birthDate', 'dateComponents')
                    ),
                    'birthPlace': dig(name, 'birthLocation', 'text'),
                    'deathDate': partial_date(
                        dig(name, 'deathDate', 'dateComponents')
                    ),
                    'deathPlace': dig(name, 'deathLocation', 'text'),
                    'deathCause': dig(name, 'deathCause', 'text'),
                    'gender': self._gender(name),
                    'heightCentimeters': centimeters,
                    'nicknames': texts(name.get('nickNames')) or None,
                    'realName': dig(name, 'birthName', 'text'),
                    'spouses': spouses or None,
                    'trademarks': [
                        dig(item, 'text', 'plainText')
                        for item in nodes(name.get('trademarks'))
                    ]
                    or None,
                    'miniBios': bios or None,
                }
            )
        )
        return base

    def _known_for(self, name):
        known_for = []
        for item in nodes(name.get('knownFor')):
            if not dig(item, 'title', 'id'):
                continue
            base = title_base(item['title'])
            base.pop('@type')
            summary = item.get('summary') or {}
            years = summary.get('yearRange') or {}
            base['summary'] = compact(
                {
                    'category': dig(summary, 'principalCategory', 'id'),
                    'characters': texts(
                        summary.get('principalCharacters'), 'name'
                    )
                    or None,
                    'jobs': texts(summary.get('principalJobs')) or None,
                    'displayYear': str(years['year'])
                    if years.get('year')
                    else None,
                }
            )
            known_for.append(base)
        return known_for

    def _name_texts(self, path, resource, items):
        return [
            {
                'id': '{0}{1}/{2}'.format(path, resource, item['id']),
                'text': dig(item, 'text', 'plainText'),
            }
            for item in items
        ]

    def name_fulldetails(self, imdb_id):
        name = self.name_core(imdb_id)
        path = name_path(name['id'])
        return {
            '@type': 'imdb.api.name.fulldetails',
            'base': self._name_base(name),
            'id': path,
            'jobs': [
                dig(item, 'category', 'id')
                for item in name.get('primaryProfessions') or ()
                if dig(item, 'category', 'id')
            ],
            'knownFor': self._known_for(name),
            'quotes': self._name_texts(
                path, 'quotes', nodes(name.get('quotes'))
            ),
            'trivia': self._name_texts(
                path, 'trivia', nodes(name.get('trivia'))
            ),
        }

    def name_knownfor(self, imdb_id):
        name = self.name_core(imdb_id)
        resource = name_summary(name)
        resource['@type'] = 'imdb.api.name.knownfor'
        resource['knownFor'] = self._known_for(name)
        return resource

    def name_bio(self, imdb_id):
        resource = self._name_base(self.name_core(imdb_id))
        resource['@type'] = 'imdb.api.name.bio'
        return resource

    def name_filmography(self, imdb_id):
        _, items, _ = self.connection(
            'name',
            imdb_id,
            'credits',
            'category { id } attributes { text } '
            'title { ...TitleBase productionStatus '
            '{ currentProductionStage { id } } } '
            '... on Cast { characters { name } } '
            '... on Crew { jobs { text } }',
        )
        filmography = []
        for item in items:
            if not dig(item, 'title', 'id'):
                continue
            base = title_base(item['title'])
            base.pop('@type')
            jobs = texts(item.get('jobs'))
            base.update(
                compact(
                    {
                        'category': dig(item, 'category', 'id'),
                        'characters': texts(item.get('characters'), 'name')
                        or None,
                        'job': jobs[0] if jobs else None,
                        'attr': texts(item.get('attributes')) or None,
                        'status': dig(
                            item, 'title', 'productionStatus',
                            'currentProductionStage', 'id',
                        ),
                    }
                )
            )
            filmography.append(base)
        return {
            '@type': 'imdb.api.name.filmography',
            'filmography': filmography,
        }

    def name_awards(self, imdb_id):
        name, items, _ = self.connection(
            'name', imdb_id, 'awardNominations', AWARD
        )
        resource = name_summary(name)
        resource['@type'] = 'imdb.api.name.awards'
        resource['awards'] = [award(item) for item in items]
        return resource

    def _name_text_resource(self, imdb_id, field):
        name, items, _ = self.connection(
            'name', imdb_id, field, 'id text { plainText }'
        )
        resource = name_summary(name)
        resource['@type'] = 'imdb.api.name.{0}'.format(field)
        resource[field] = self._name_texts(resource['id'], field, items)
        return resource

    def name_trivia(self, imdb_id):
        return self._name_text_resource(imdb_id, 'trivia')

    def name_quotes(self, imdb_id):
        return self._name_text_resource(imdb_id, 'quotes')

    def name_news(self, imdb_id):
        name, items, total = self.connection(
            'name', imdb_id, 'news', NEWS, limit=100, cursor='String'
        )
        resource = name_summary(name)
        resource.update(
            {
                '@type': 'imdb.api.name.news',
                'items': [news_item(item) for item in items],
                'label': dig(name, 'nameText', 'text'),
                'total': total,
            }
        )
        return resource

    def name_images(self, imdb_id):
        name, items, total = self.connection(
            'name', imdb_id, 'images', IMAGE, limit=PAGE_SIZE
        )
        return self._images(name_path(name['id']), items, total, 'name')

    def name_videos(self, imdb_id):
        name, items, total = self.connection(
            'name', imdb_id, 'videos', VIDEO, limit=100
        )
        videos, counts = self._videos(items)
        summary = name_summary(name)
        return {
            '@type': 'imdb.api.name.videos',
            'akas': texts(nodes(name.get('akas'))),
            'disambiguation': None,
            'id': summary['id'],
            'image': summary.get('image'),
            'legacyNameText': summary.get('legacyNameText'),
            'name': summary.get('name'),
            'size': total,
            'videoCounts': counts,
            'videos': videos,
        }


def _edges(items):
    return {'edges': [{'node': item} for item in items]}
