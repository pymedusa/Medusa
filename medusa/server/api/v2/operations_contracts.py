"""OpenAPI-only contracts for activity, discovery and operational resources.

These models document the existing wire representation. They are deliberately
not installed as runtime response validators: several controllers return streams,
empty bodies, or resource-dependent documents and preserve legacy coercions.
"""
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from medusa.server.api.v2.models import LogRequest
from medusa.server.api.v2.response_models import OverallStatistics


class OperationalDocument(BaseModel):
    """Retain provider/resource extension fields without inventing their types."""
    model_config = ConfigDict(extra='allow')


class OperationalError(BaseModel):
    error: str | dict[str, Any]


class ProviderIdentity(OperationalDocument):
    id: str | None = None
    name: str | None = None
    imageName: str | None = None


class HistoryEvent(OperationalDocument):
    id: int
    series: str | None
    status: int
    statusName: str | None
    actionDate: str
    quality: int
    resource: str
    size: int | float | None
    properTags: str | None
    season: int
    episode: int
    manuallySearched: bool
    infoHash: str | None
    provider: ProviderIdentity
    releaseGroup: str | None
    fileName: str | None
    subtitleLanguage: str | None
    showSlug: str | None
    showTitle: str | None
    # Compact child rows use release_name, while detailed rows use releaseName.
    releaseName: str | None = None
    release_name: str | None = None
    episodeTitle: str | None = None
    providerType: str | None = None
    clientStatus: dict[str, Any] | None = None
    partOfBatch: bool | None = None


class CompactHistory(OperationalDocument):
    actionDate: str
    showSlug: str
    episodeTitle: str
    quality: int
    rows: list[HistoryEvent]


class RawHistoryRow(OperationalDocument):
    """last returns an unprojected database row, not a HistoryEvent."""
    date: str
    action: int
    showid: int | None = None
    indexer_id: int | None = None
    season: int | None = None
    episode: int | None = None
    resource: str | None = None


class ShowStatisticsRow(BaseModel):
    indexerId: int
    seriesId: int
    epSnatched: int
    epDownloaded: int
    epTotal: int
    epAirsNext: str | None
    epAirsPrev: str | None
    seriesSize: int | None
    airs: str | None
    network: str | None


class PerShowStatistics(BaseModel):
    stats: list[ShowStatisticsRow]
    maxDownloadCount: int


class ScheduledEpisode(OperationalDocument):
    airdate: str | int
    airs: str | None
    localAirTime: str | None
    epName: str | None
    epPlot: str | None
    season: int
    episode: int
    episodeSlug: str
    indexerId: int
    indexer: int
    network: str | None
    paused: bool | int
    quality: int
    showSlug: str
    showName: str
    showStatus: str | None
    tvdbid: int | None
    weekday: int | str
    runtime: str | int | None
    externals: dict[str, Any]


class QueueSnapshot(OperationalDocument):
    identifier: str
    name: str
    priority: int
    actionId: int
    queueTime: str
    success: bool | None
    inProgress: bool
    startTime: str | None
    updateTime: str
    config: dict[str, Any] | None = None
    output: list[Any] | str | None = None


class PostProcessRequest(OperationalDocument):
    proc_dir: str = Field(description='Directory to process; an empty value produces a 400 response.')
    resource: str = ''
    process_method: str | None = Field(default=None, description='Omission uses the configured processing method.')
    force: bool = False
    is_priority: bool = False
    delete_on: bool = False
    failed: bool = False
    proc_type: str = ''
    ignore_subs: bool = False


class PostProcessCreated(BaseModel):
    status: str
    message: str
    queueItem: QueueSnapshot


class SearchOptions(OperationalDocument):
    paused: bool = False


class SearchRequest(OperationalDocument):
    showSlug: str | None = None
    episodes: list[str] | None = None
    season: list[str] | None = Field(default=None, description='Season slugs, e.g. s01; the wire key is singular season.')
    options: SearchOptions | None = None


class SearchShowIdentity(OperationalDocument):
    indexer: int
    series_id: int
    slug: str


class SearchEpisodeIdentity(OperationalDocument):
    episode: int
    season: int
    slug: str
    indexerid: int
    status: str
    quality_name: str
    quality_style: str
    overview: str


class SearchProgress(BaseModel):
    status: str | int
    queuetime: str
    starttime: str | None


class SearchResult(OperationalDocument):
    show: SearchShowIdentity
    episode: SearchEpisodeIdentity
    search: SearchProgress


class SearchResults(BaseModel):
    results: list[SearchResult]


class RecommendedShow(OperationalDocument):
    source: int | str
    seriesId: int | str
    title: str
    cacheSubfolder: str
    rating: float | None
    votes: int | None
    imageHref: str | None
    imageSrc: str | None
    externals: dict[str, Any]
    isAnime: bool
    showInLibrary: str | None
    # The serializer currently assigns a one-element tuple, encoded as an array.
    trakt: list[dict[str, bool]]
    subcat: str | None
    genres: list[str] | str | None
    plot: str | None


class RemovedRecommendations(BaseModel):
    removedFromMedusa: list[Any]
    blacklistEnabled: bool | None


class LogEntry(OperationalDocument):
    timestamp: str
    level: str
    commit: str | None
    thread: str
    message: str
    threadId: int | str | None = None
    extra: Any = None
    traceback: list[str] | None = None


class GuessResult(BaseModel):
    error: str | None
    parse: dict[str, Any]
    vanillaGuessit: dict[str, Any]
    show: dict[str, Any] | None


class ProviderDocument(OperationalDocument):
    id: str
    name: str
    imageName: str
    config: dict[str, Any] = Field(description='Provider-specific settings, including authentication and search options.')
    type: str
    subType: str | None
    url: str


class ProviderCacheResult(OperationalDocument):
    identifier: str | int
    release: str
    season: int
    episodes: list[int]
    seasonPack: bool
    indexer: int
    seriesId: int
    showSlug: str | None
    url: str
    time: str
    quality: int
    releaseGroup: str | None
    dateAdded: str
    version: int | None
    seeders: int | None
    size: int | float | None
    leechers: int | None
    pubdate: str | None
    provider: ProviderIdentity


class ProviderOrderRequest(OperationalDocument):
    providers: list[dict[str, Any]]


class ProviderOperationRequest(OperationalDocument):
    type: str | None = None
    name: str | None = None
    url: str | None = None
    apikey: str | None = None
    id: str | int | None = None
    subtype: str | None = None


class EpisodeSelection(BaseModel):
    slug: str
    episodes: list[str] = Field(default_factory=list)


class InternalActionRequest(OperationalDocument):
    """Fields depend on the resource path; unrelated fields are ignored."""
    status: int | None = None
    language: str | None = None
    shows: list[EpisodeSelection] | None = None
    remove: list[int] | None = None


def parameter(name, kind='string', description='', default=None, required=False, **schema):
    """Build a wire query declaration without adding request coercion."""
    schema = {'type': kind, **schema}
    if default is not None:
        schema['default'] = default
    return {'name': name, 'in': 'query', 'required': required, 'schema': schema, 'description': description}


def pagination(default=20):
    return [parameter('page', 'integer', default=1, minimum=1),
            parameter('limit', 'integer', default=default, minimum=1, maximum=1000)]


PAGINATION_HEADERS = {
    name: {'schema': {'type': 'integer'}, 'description': description}
    for name, description in {
        'X-Pagination-Page': 'Current page.', 'X-Pagination-Limit': 'Page size.',
        'X-Pagination-Count': 'Total matching rows or groups, when known.',
        'X-Pagination-Total': 'Total pages, when known.',
    }.items()
}
PAGINATION_HEADERS['Link'] = {'schema': {'type': 'string'}, 'description': 'Available pagination links.'}


def response(model=None, description='Successful response', paged=False):
    result: dict[str, Any] = {'description': description}
    if model is not None:
        result['model'] = model
    if paged:
        result['headers'] = PAGINATION_HEADERS
    return result


def contract(name, responses, queries=(), body=None, optional=False, description=None):
    result = {'operation_id': name, 'responses': responses}
    if queries:
        result['openapi_extra'] = {'parameters': list(queries)}
    if body is not None:
        result['body_model'] = body
        result['body_optional'] = optional
    if description:
        result['description'] = description
    return result


ERRORS = {400: response(OperationalError, 'Invalid request'), 404: response(OperationalError, 'Resource not found')}
CONTRACTS = {}

for count, suffix in enumerate(('', 'ForSeries', 'ForSeriesPath')):
    CONTRACTS['HistoryHandler', 'GET', count] = contract('getHistory' + suffix,
        {200: response(list[HistoryEvent] | list[CompactHistory] | RawHistoryRow, paged=True), **ERRORS},
        pagination(50) + [
            parameter('compact', description='Any non-empty value enables compact groups; omit to disable.'),
            parameter('last', description='Any non-empty value returns the latest raw database row; omit to disable.'),
            parameter('total', 'integer', description='Maximum source rows considered.'),
            parameter('sort', description='JSON-encoded array, e.g. [{"field":"date","type":"desc"}].'),
            parameter('filter', description='JSON object with columnFilters; size uses an operator and MiB, e.g. "> 100".'),
        ])
    CONTRACTS['HistoryHandler', 'DELETE', count] = contract('deleteHistory' + suffix,
        {204: response(description='History row removed; empty body'), **ERRORS},
        description='Delete by numeric history row id in series_slug (not a series slug). The optional trailing path is ignored.')

CONTRACTS['StatsHandler', 'GET', 0] = contract('StatsHandler_get_0', {200: response(OverallStatistics)})
CONTRACTS['StatsHandler', 'GET', 1] = contract('getStatistics',
    {200: response(OverallStatistics | PerShowStatistics), **ERRORS},
    [parameter('showslug', description='Optional series filter when identifier is show.')],
    description='identifier=overall returns library totals; identifier=show returns per-show statistics.')
CONTRACTS['ScheduleHandler', 'GET', 0] = contract('getSchedule',
    {200: response(dict[str, list[ScheduledEpisode]])},
    [parameter('sort', default='desc'),
     {**parameter('category[]', 'array', items={'type': 'string'}, default=['missed']), 'style': 'form', 'explode': True},
     parameter('paused', description='Case-insensitive true or 1 includes paused shows.', default='false')])

for count, suffix in enumerate(('', 'ForIdentifier')):
    CONTRACTS['SearchHandler', 'GET', count] = contract('getSearchStatus' + suffix,
        {200: response(SearchResults), **ERRORS})
    CONTRACTS['SearchHandler', 'PUT', count] = contract('startSearch' + suffix,
        {202: response(str, 'Search accepted; JSON-encoded message'), **ERRORS}, body=SearchRequest, optional=True,
        description='identifier selects daily, backlog, proper, subtitles, failed or manual search. Body requirements depend on search type.')
    CONTRACTS['PostProcessHandler', 'GET', count] = contract('getPostProcessing' + suffix,
        {200: response(QueueSnapshot | list[QueueSnapshot], 'A single object when exactly one item matches; otherwise an array.')})
    CONTRACTS['PostProcessHandler', 'POST', count] = contract('startPostProcessing' + suffix,
        {201: response(PostProcessCreated), 400: ERRORS[400]}, body=PostProcessRequest)
    CONTRACTS['LogHandler', 'GET', count] = contract('getLogs' + suffix,
        {200: {**response(list[LogEntry] | list[dict[str, Any]], paged=True),
               'content': {'text/plain': {'schema': {'type': 'string'}}}}, 400: ERRORS[400]},
        pagination() + [parameter('level', default='INFO'), parameter('thread', default=''),
                        parameter('period', default='all'), parameter('query', default=''), parameter('raw', 'boolean', default=False)],
        description='raw=true returns text/plain. identifier=reporter returns stored warning/error records.')
    CONTRACTS['LogHandler', 'POST', count] = contract('createLog' + suffix,
        {201: response(description='Log recorded; empty body'), 400: ERRORS[400]}, body=LogRequest)
    internal_queries = [parameter(name, description='Used by the corresponding internal resource.')
                        for name in ('rootDirs', 'query', 'indexerId', 'language', 'showdir', 'rootdir', 'title', 'status', 'period', 'limit')]
    for method in ('GET', 'POST'):
        CONTRACTS['InternalHandler', method, count] = contract(
            ('getInternalResource' if method == 'GET' else 'runInternalResource') + suffix,
            {200: response(dict[str, Any] | list[dict[str, Any]] | str,
                           'Resource-dependent JSON object/array/string, or empty body for actions.'), **ERRORS},
            internal_queries, body=InternalActionRequest if method == 'POST' else None, optional=True,
            description='Legacy resource dispatcher. Shape depends on resource (existingSeries, searchIndexersForShowName, '
                        'getEpisodeBacklog, getEpisodeStatus, updateEpisodeStatus, getFailed, removeFailed, getSubtitleMissed, '
                        'searchMissingSubtitles, getNews, getChangelog, deleteSceneExceptions).')

for count, suffix in enumerate(('', 'ForSource', 'ForSourceResource')):
    CONTRACTS['RecommendedHandler', 'GET', count] = contract('getRecommendations' + suffix,
        {200: response(list[RecommendedShow] | dict[str, list[str | None]] | RemovedRecommendations, paged=True), 400: ERRORS[400]},
        pagination() + [parameter('sort', default='-rating')],
        description='Source recommendations; categories returns a source-to-category map; trakt/removed returns blacklist information.')
    CONTRACTS['RecommendedHandler', 'POST', count] = contract('refreshRecommendations' + suffix,
        {202: response(str, 'JSON-encoded scheduling message'), 400: ERRORS[400], 409: response(OperationalError, 'Refresh already queued')})
    CONTRACTS['ProvidersHandler', 'GET', count] = contract('getProviders' + suffix,
        {200: response(list[ProviderDocument] | ProviderDocument | list[ProviderCacheResult], paged=True), 404: ERRORS[404]},
        pagination(50) + [parameter('showslug'), parameter('season'), parameter('episode')])
    CONTRACTS['ProvidersHandler', 'PATCH', count] = contract('updateProvider' + suffix,
        {200: response(description='Provider settings saved; empty body'), 400: ERRORS[400]}, body=dict[str, Any],
        description='Provider-specific settings dictionary; supported fields depend on the provider implementation.')
    CONTRACTS['ProvidersHandler', 'POST', count] = contract('createOrOperateProvider' + suffix,
        {200: response(str | list[dict[str, Any]]), 201: response(dict[str, Any] | str), **ERRORS,
         500: response(OperationalError, 'Provider operation failed')},
        body=ProviderOrderRequest if count == 0 else ProviderOperationRequest,
        description='Base route accepts an object containing provider order entries. Subtype routes create providers; operation routes test connectivity or fetch capabilities/indexers.')
    CONTRACTS['ProvidersHandler', 'DELETE', count] = contract('deleteProvider' + suffix,
        {204: response(description='Provider deleted; empty body'), **ERRORS})
    CONTRACTS['NotificationsHandler', 'POST', count] = contract('updateNotificationLibrary' + suffix,
        {201: response(description='Library update requested; empty body'), **ERRORS},
        [parameter('showslug', description='Optional Emby series filter.')])

CONTRACTS['GuessitHandler', 'GET', 0] = contract('guessRelease',
    {200: response(GuessResult), 400: ERRORS[400]},
    [parameter('release', description='Release filename to parse.', required=True)])
