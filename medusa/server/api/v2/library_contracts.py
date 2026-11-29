"""OpenAPI-only library contracts; runtime controllers retain their wire behavior.

Projection flags omit fields rather than inserting nulls. Models intentionally
allow provider extensions; selected-field endpoints return JSON values rather
than pretending every response is a complete show or episode.
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue


class LibraryModel(BaseModel):
    model_config = ConfigDict(extra='allow')


class EpisodeRelease(LibraryModel):
    name: str
    group: str
    proper: bool | int
    version: int


class EpisodeCoordinates(LibraryModel):
    season: int | None
    episode: int | None
    absoluteNumber: int | None = None


class EpisodeFile(LibraryModel):
    location: str
    name: str
    size: int | None = None
    properPath: str | None = None


class EpisodeContent(LibraryModel):
    hasNfo: bool | int
    hasTbn: bool | int


class SubtitleSearchStatistics(LibraryModel):
    last: str
    count: int


class EpisodeStatisticsResponse(LibraryModel):
    subtitleSearch: SubtitleSearchStatistics


class EpisodeResponse(LibraryModel):
    identifier: str
    id: dict[str, int]
    slug: str
    showSlug: str
    season: int
    episode: int
    absoluteNumber: int | None = None
    airDate: str | None
    title: str
    description: str
    subtitles: list[str] | str
    status: str
    watched: bool
    quality: int
    release: EpisodeRelease
    scene: EpisodeCoordinates
    file: EpisodeFile
    content: EpisodeContent
    statistics: EpisodeStatisticsResponse | None = None
    wantedQualities: list[int] | None = None
    related: list['EpisodeResponse'] | None = None


class SeriesQualities(LibraryModel):
    allowed: list[int]
    preferred: list[int]
    combined: int | None = None


class SeriesAlias(LibraryModel):
    season: int
    title: str
    custom: bool | int


class SearchTemplate(LibraryModel):
    id: int | None
    title: str
    template: str
    season: int
    enabled: bool | int
    default: bool | int
    seasonSearch: bool | int


class SeriesReleaseSettings(LibraryModel):
    ignoredWords: list[str]
    requiredWords: list[str]
    ignoredWordsExclude: bool
    requiredWordsExclude: bool
    blacklist: list[str] | None = None
    whitelist: list[str] | None = None


class SeriesConfiguration(LibraryModel):
    location: str
    rootDir: str
    locationValid: bool
    qualities: SeriesQualities
    paused: bool
    airByDate: bool
    subtitlesEnabled: bool
    dvdOrder: bool
    seasonFolders: bool
    anime: bool
    scene: bool
    sports: bool
    templates: bool
    defaultEpisodeStatus: str
    aliases: list[SeriesAlias]
    release: SeriesReleaseSettings
    airdateOffset: int
    showLists: list[str]
    searchTemplates: list[SearchTemplate] | None = None


class SeriesYear(LibraryModel):
    start: int | str | None
    end: int | None = None


class SeriesArtwork(LibraryModel):
    poster: str | None
    banner: str | None


class SeriesNumbering(LibraryModel):
    source: EpisodeCoordinates
    destination: EpisodeCoordinates


class AbsoluteNumbering(LibraryModel):
    absolute: int
    sceneAbsolute: int | None


class SeasonCount(LibraryModel):
    season: int
    episodeCount: int


class SeriesSeason(LibraryModel):
    season: int
    episodes: list[EpisodeResponse]


class ShowQueueStatus(LibraryModel):
    action: str
    active: bool
    message: str


class ImdbRating(LibraryModel):
    rating: float | str
    votes: int | str


class SeriesRating(LibraryModel):
    imdb: ImdbRating | None = None


class SeriesResponse(LibraryModel):
    id: dict[str, int | str | None] = Field(description='Indexer ID plus slug and optional Trakt ID.')
    externals: dict[str, int | str | None]
    title: str
    name: str
    indexer: str
    network: str
    type: str
    status: str
    airs: str
    airsFormatValid: bool
    language: str
    showType: str
    imdbInfo: dict[str, JsonValue] = Field(description='IMDb metadata fields as stored, converted to camelCase.')
    year: SeriesYear
    prevAirDate: str | None
    nextAirDate: str | None
    lastUpdate: str
    runtime: int | str
    genres: list[str]
    rating: SeriesRating
    classification: str | None
    cache: SeriesArtwork
    countries: list[str]
    countryCodes: list[str]
    plot: str
    config: SeriesConfiguration
    xemNumbering: list[SeriesNumbering]
    sceneAbsoluteNumbering: list[AbsoluteNumbering]
    xemAbsoluteNumbering: list[AbsoluteNumbering]
    sceneNumbering: list[SeriesNumbering]
    size: int | None = None
    showQueueStatus: list[ShowQueueStatus] | None = None
    seasonCount: list[SeasonCount] | None = None
    episodeCount: int | None = None
    seasons: list[SeriesSeason] | None = None


class EmptyQueuedShow(BaseModel):
    """A show-add queue item has not constructed its Series yet."""

    model_config = ConfigDict(extra='forbid')


class ShowQueueResponse(LibraryModel):
    identifier: str
    name: str
    priority: int
    actionId: int
    queueTime: str
    success: bool | None
    inProgress: bool
    startTime: str | None
    updateTime: str
    show: SeriesResponse | EmptyQueuedShow


class EpisodePatch(LibraryModel):
    status: int | None = None
    quality: int | None = None
    watched: bool | None = None


class EpisodePatchStatus(LibraryModel):
    status: int


class SeriesReleasePatch(LibraryModel):
    requiredWords: list[str] | None = None
    ignoredWords: list[str] | None = None
    blacklist: list[str] | None = None
    whitelist: list[str] | None = None
    requiredWordsExclude: bool | None = None
    ignoredWordsExclude: bool | None = None


class SeriesQualitiesPatch(LibraryModel):
    allowed: list[int] | None = None
    preferred: list[int] | None = None
    combined: int | None = None


class SeriesConfigPatch(LibraryModel):
    aliases: list[SeriesAlias] | None = None
    defaultEpisodeStatus: str | None = None
    dvdOrder: bool | None = None
    seasonFolders: bool | None = None
    anime: bool | None = None
    scene: bool | None = None
    sports: bool | None = None
    paused: bool | None = None
    location: str | None = None
    airByDate: bool | None = None
    subtitlesEnabled: bool | None = None
    release: SeriesReleasePatch | None = None
    qualities: SeriesQualitiesPatch | None = None
    airdateOffset: int | None = None
    showLists: list[str] | None = None
    templates: bool | None = None
    searchTemplates: list[SearchTemplate] | None = None


class SeriesPatch(LibraryModel):
    id: dict[str, int] | None = None
    language: str | None = None
    config: SeriesConfigPatch | None = None


class SeriesCreateOptions(LibraryModel):
    status: int | None = None
    statusAfter: int | None = None
    quality: SeriesQualitiesPatch | None = None
    seasonFolders: bool | None = None
    language: str | None = None
    subtitles: bool | None = None
    anime: bool | None = None
    scene: bool | None = None
    paused: bool | None = None
    release: SeriesReleasePatch | None = None
    rootDir: str | None = None
    showDir: str | None = None
    showLists: list[str] | str | None = None


class CreateSeriesBody(LibraryModel):
    id: dict[str, int] = Field(description='Exactly one indexer slug mapped to its numeric show ID.')
    options: SeriesCreateOptions | None = None


class SeriesOperationBody(LibraryModel):
    type: Literal['ARCHIVE_EPISODES', 'TEST_RENAME', 'RENAME_EPISODES', 'UPDATE_KODI']
    season: int | None = None
    episodes: list[str] | None = None


class RenamePreview(EpisodeResponse):
    selected: bool


class RootDirectoryChange(LibraryModel):
    old: str
    new: str


class MassEditOptions(LibraryModel):
    paused: bool | None
    defaultEpisodeStatus: int | str | None
    anime: bool | None
    sports: bool | None
    scene: bool | None
    airByDate: bool | None
    seasonFolders: bool | None
    subtitles: bool | None
    qualities: SeriesQualities
    language: str | None
    languageKeep: bool
    rootDirs: list[RootDirectoryChange]
    dvdOrder: bool | None = None


class MassEditBody(LibraryModel):
    shows: list[str] = Field(default_factory=list)
    options: MassEditOptions


class MassEditResult(LibraryModel):
    errors: int


class MassOperationTotals(LibraryModel):
    update: int
    rescan: int
    rename: int
    subtitle: int
    delete: int
    remove: int
    image: int


class MassOperationResult(LibraryModel):
    shows: dict[str, list[str]]
    totals: MassOperationTotals


class AliasResponse(LibraryModel):
    id: int
    series: str
    name: str
    season: int | None
    type: Literal['local'] | None


class CreateAliasBody(LibraryModel):
    series: str
    name: str
    type: Literal['local']
    season: int | None = None


class UpdateAliasBody(CreateAliasBody):
    id: int
    type: str = Field(description="Required truthy marker; updates always store a local alias.")


class CreatedAliasResponse(CreateAliasBody):
    id: int


class AliasSourceResponse(LibraryModel):
    id: Literal['local', 'xem', 'anidb']
    lastRefresh: int | None


class AliasRefreshResult(LibraryModel):
    type: Literal['REFRESH']
    creation: str


class HistoryProvider(LibraryModel):
    id: str | None = None
    name: str | None = None
    imageName: str | None = None


class EpisodeHistoryResponse(LibraryModel):
    id: int
    series: str
    status: int
    statusName: str | None
    actionDate: str
    quality: int
    resource: str
    size: int | None
    properTags: str | None
    season: int
    episode: int
    manuallySearched: bool
    infoHash: str | None
    provider: HistoryProvider
    release_name: str | None
    releaseGroup: str | None
    fileName: str | None
    subtitleLanguage: str | None


def query(name, kind, description, default=None, **schema):
    """Document handler parsing without adding new runtime coercion rules."""
    value = {'type': kind, **schema}
    if default is not None:
        value['default'] = default
    return {'name': name, 'in': 'query', 'required': False, 'description': description, 'schema': value}


PAGINATION_HEADERS = {
    name: {'description': description, 'schema': {'type': 'integer'}}
    for name, description in {
        'X-Pagination-Page': 'Current page (one-based).',
        'X-Pagination-Limit': 'Requested page size.',
        'X-Pagination-Count': 'Total matching records.',
        'X-Pagination-Total': 'Total pages.',
    }.items()
}
PAGINATION_HEADERS['Link'] = {'description': 'Pagination links with next/last/first/previous relations.', 'schema': {'type': 'string'}}


def page_queries(sort):
    return [query('page', 'integer', 'One-based page number.', 1, minimum=1),
            query('limit', 'integer', 'Maximum records per page.', 20, minimum=1, maximum=1000),
            query('sort', 'string', 'Comma-separated fields; prefix a field with - for descending order.', sort)]


def contract(name, responses, queries=(), body=None):
    result = {'operation_id': name, 'responses': responses}
    if queries:
        result['openapi_extra'] = {'parameters': list(queries)}
    if body is not None:
        result['body_model'] = body
    return result


def ok(model, description='Successful response.', paginated=False):
    result = {'model': model, 'description': description}
    if paginated:
        result['headers'] = PAGINATION_HEADERS
    return result


CONTRACTS = {}
for count, suffix in enumerate(('List', '', 'Field')):
    queries = [query('paused', 'boolean', 'Filter shows by paused state.'),
               query('detailed', 'boolean', 'Include sizes, queue state, search templates and season counts.', False),
               query('episodes', 'boolean', 'Include all seasons and their episodes.', False)]
    if count == 0:
        queries += page_queries('title')
    CONTRACTS['SeriesHandler', 'GET', count] = contract('getSeries' + suffix, {
        200: ok(list[SeriesResponse] if count == 0 else SeriesResponse if count == 1 else JsonValue,
                'A selected top-level field; null-valued fields produce an empty body.' if count == 2 else 'Show information.', count == 0)}, queries)
    CONTRACTS['SeriesHandler', 'POST', count] = contract('createSeries' + ('WithSlug' if count == 1 else 'WithField' if count == 2 else ''),
        {201: ok(ShowQueueResponse, 'Queued show addition.')} if count == 0 else {400: {'description': 'A series slug cannot be specified when adding.'}}, body=CreateSeriesBody)
    CONTRACTS['SeriesHandler', 'PATCH', count] = contract('updateSeries' + ('Collection' if count == 0 else 'WithField' if count == 2 else ''),
        {200: ok(SeriesPatch, 'Only accepted patch fields are returned.')} if count else {405: {'description': 'Bulk series patch is not supported.'}}, body=SeriesPatch)
    CONTRACTS['SeriesHandler', 'DELETE', count] = contract('deleteSeries' + ('Collection' if count == 0 else 'WithField' if count == 2 else ''),
        {204: {'description': 'Series removed; no response body.'}} if count else {405: {'description': 'Bulk series deletion is not supported.'}},
        [query('remove-files', 'boolean', 'Also remove media files.')])

for count, suffix in enumerate(('List', '', 'Field')):
    queries = [query('detailed', 'boolean', 'Include subtitle-search statistics, wanted qualities and related episodes.', count != 0)]
    if count == 0:
        queries += [query('season', 'integer', 'Restrict to this season.')] + page_queries('airDate')
    CONTRACTS['EpisodeHandler', 'GET', count] = contract('getEpisodes' + suffix, {
        200: ok(list[EpisodeResponse] if count == 0 else EpisodeResponse if count == 1 else JsonValue,
                'Selected field or provider-dependent metadata object; null fields have an empty body.' if count == 2 else 'Episode information.', count == 0)}, queries)
    CONTRACTS['EpisodeHandler', 'PATCH', count] = contract('updateEpisodes' + ('Bulk' if count == 0 else 'WithField' if count == 2 else ''),
        {207: ok(dict[str, EpisodePatchStatus], 'Episode slug to per-episode HTTP status.')} if count == 0 else {200: ok(EpisodePatch, 'Accepted patch fields only.')},
        body=dict[str, EpisodePatch] if count == 0 else EpisodePatch)
    CONTRACTS['EpisodeHandler', 'DELETE', count] = contract('deleteEpisode' + ('Collection' if count == 0 else 'WithField' if count == 2 else ''),
        {204: {'description': 'Episode deleted; no response body.'}} if count else {400: {'description': 'An episode slug is required.'}})
    CONTRACTS['EpisodeHistoryHandler', 'GET', count] = contract('getEpisodeHistory' + ('WithoutEpisode' if count == 0 else 'WithField' if count == 2 else ''),
        {200: ok(list[EpisodeHistoryResponse], 'History list; path_param is accepted but ignored.')} if count else {400: {'description': 'An episode slug is required.'}})

CONTRACTS['SeriesOperationHandler', 'POST', 0] = contract('runSeriesOperation', {
    200: ok(list[RenamePreview], 'TEST_RENAME returns detailed episodes with selected=false.'),
    201: {'description': 'Operation completed; no response body.'},
    204: {'description': 'No episodes needed archiving; no response body.'}}, body=SeriesOperationBody)
CONTRACTS['SeriesMassEdit', 'POST', 0] = contract('massEditSeries', {201: ok(MassEditResult)}, body=MassEditBody)
CONTRACTS['SeriesMassOperation', 'POST', 0] = contract('massUpdateSeries', {201: ok(MassOperationResult)})
CONTRACTS['SeriesChangeIndexer', 'POST', 0] = contract('changeSeriesIndexer', {201: ok(ShowQueueResponse)})
for count in (0, 1):
    CONTRACTS['SeriesAssetHandler', 'GET', count] = contract('getSeriesAsset' if count else 'getSeriesBanner', {
        200: {'description': 'Artwork bytes. Missing assets return 404 rather than a fallback.',
              'headers': {'Cache-Control': {'schema': {'type': 'string'}, 'description': 'max-age=86400'}},
              'content': {'image/*': {'schema': {'type': 'string', 'format': 'binary'}}}}})

for count, suffix in enumerate(('List', '', 'Field')):
    alias_queries = page_queries('id') + [
        query('series', 'string', 'Series slug.'), query('season', 'integer', 'Season number.'),
        query('type', 'string', 'Only local is supported.', enum=['local']),
        query('episodetemplate', 'string', 'Legacy filter applied to both episode_search_template and season_search_template.')]
    CONTRACTS['AliasHandler', 'GET', count] = contract('getAliases' + suffix, {
        200: ok(list[AliasResponse] if count == 0 else AliasResponse if count == 1 else JsonValue, paginated=count == 0)}, alias_queries if count == 0 else ())
    CONTRACTS['AliasHandler', 'POST', count] = contract('createAlias' + ('WithId' if count == 1 else 'WithField' if count == 2 else ''),
        {201: ok(CreatedAliasResponse, 'Submitted fields with the new id.')} if count == 0 else {400: {'description': 'Alias id must not be specified.'}}, body=CreateAliasBody)
    CONTRACTS['AliasHandler', 'PUT', count] = contract('replaceAlias' + ('Collection' if count == 0 else 'WithField' if count == 2 else ''),
        {204: {'description': 'Alias updated; no response body.'}} if count else {404: {'description': 'An alias id is required.'}}, body=UpdateAliasBody)
    CONTRACTS['AliasHandler', 'DELETE', count] = contract('deleteAlias' + ('Collection' if count == 0 else 'WithField' if count == 2 else ''),
        {204: {'description': 'Alias removed; no response body.'}} if count else {400: {'description': 'An alias id is required.'}})
    CONTRACTS['AliasSourceHandler', 'GET', count] = contract('getAliasSources' + suffix, {
        200: ok(list[AliasSourceResponse] if count == 0 else AliasSourceResponse if count == 1 else JsonValue, paginated=count == 0)},
        page_queries('id') if count == 0 else ())
CONTRACTS['AliasSourceOperationHandler', 'POST', 0] = contract('refreshAliasSource', {201: ok(AliasRefreshResult)})
