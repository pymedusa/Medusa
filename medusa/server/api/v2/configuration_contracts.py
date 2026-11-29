"""Documentation-only contracts for configuration sections and partial updates.

Response fields follow DataGenerator's wire names. PATCH fields are derived from
its existing descriptor registry, so adding a writable setting also documents
it without reading the setting value or running a configuration generator.
"""
import inspect
from typing import Annotated, Any, Union

from pydantic import BaseModel, ConfigDict, Field, JsonValue, create_model

from medusa.server.api.v2.base import EnumField
from medusa.server.api.v2.config import ConfigHandler


class ConfigurationObject(BaseModel):
    """Keep provider extensions while describing stable fields."""

    model_config = ConfigDict(extra='allow')


class ConfigurationError(BaseModel):
    error: str


class ConfigurationChoice(BaseModel):
    value: int
    key: str | None
    name: str


class ClientStatusChoice(BaseModel):
    value: int
    name: str


class NamedLanguage(BaseModel):
    id: str
    name: str


class AvailableTheme(BaseModel):
    name: str
    version: str
    author: str


class MetadataProviderConfiguration(ConfigurationObject):
    id: str
    name: str
    showMetadata: bool
    episodeMetadata: bool
    fanart: bool
    poster: bool
    banner: bool
    episodeThumbnails: bool
    seasonPosters: bool
    seasonBanners: bool
    seasonAllPoster: bool
    seasonAllBanner: bool
    overwriteNfo: bool
    example: dict[str, str]


class MetadataProviderPatch(ConfigurationObject):
    """Provider name selects the target; flags are converted with int(value)."""

    name: str
    # Factories make flags omittable without publishing a null/false API default.
    # These documentation models are never used to apply configuration changes.
    showMetadata: bool | int | str = Field(default_factory=bool)
    episodeMetadata: bool | int | str = Field(default_factory=bool)
    fanart: bool | int | str = Field(default_factory=bool)
    poster: bool | int | str = Field(default_factory=bool)
    banner: bool | int | str = Field(default_factory=bool)
    episodeThumbnails: bool | int | str = Field(default_factory=bool)
    seasonPosters: bool | int | str = Field(default_factory=bool)
    seasonBanners: bool | int | str = Field(default_factory=bool)
    seasonAllPoster: bool | int | str = Field(default_factory=bool)
    seasonAllBanner: bool | int | str = Field(default_factory=bool)
    overwriteNfo: bool | int | str = Field(default_factory=bool)


class SchedulerConfiguration(ConfigurationObject):
    key: str
    name: str
    isAlive: bool | None = None
    isEnabled: bool | str | None = None
    isActive: bool | None = None
    startTime: str | None = None
    cycleTime: int | None = None
    nextRun: int | None = None
    lastRun: str | None = None
    isSilent: bool | None = None
    queueLength: int | None = None


class ConfiguredShowQueueItem(ConfigurationObject):
    showSlug: str | None
    showTitle: str | None
    showDir: str | None
    inProgress: bool
    priority: str | int
    added: str
    actionId: int
    queueType: str


class IndexerApiParameters(BaseModel):
    language: str
    useZip: bool


class ConfiguredIndexer(ConfigurationObject):
    enabled: bool
    id: int
    name: str
    apiParams: IndexerApiParameters
    xemOrigin: str | None
    icon: str | None
    scene_loc: str | None
    baseUrl: str | None
    showUrl: str | None
    mappedTo: str | None
    identifier: str | None


class DiskLocation(ConfigurationObject):
    type: str
    location: str
    freeSpace: str | int | bool


class ConfiguredDiskSpace(BaseModel):
    tvDownloadDir: DiskLocation
    rootDir: list[DiskLocation]


# These are wire fields, not values from a user's configuration. The flattened
# notation keeps large setting groups reviewable without duplicating model code.
RESPONSE_FIELDS = {
    'anime': {
        'anidb.enabled': bool,
        'anidb.username': str | None,
        'anidb.password': str | None,
        'anidb.useMylist': bool,
        'autoAnimeToList': bool,
        'showlistDefaultAnime': list[JsonValue] | None,
    },
    'clients': {
        'torrents.authType': str | None,
        'torrents.dir': str | None,
        'torrents.enabled': bool,
        'torrents.highBandwidth': bool,
        'torrents.host': str | None,
        'torrents.label': str | None,
        'torrents.labelAnime': str | None,
        'torrents.method': str | None,
        'torrents.saveMagnetFile': bool,
        'torrents.path': str | None,
        'torrents.paused': bool,
        'torrents.stopped': bool,
        'torrents.rpcUrl': str | None,
        'torrents.seedLocation': str | None,
        'torrents.seedTime': int | None,
        'torrents.username': str | None,
        'torrents.password': str | None,
        'torrents.verifySSL': bool,
        'rss.max_items': int | None,
        'rss.dir': str | None,
        'nzb.enabled': bool,
        'nzb.dir': str | None,
        'nzb.method': str | None,
        'nzb.nzbget.category': str | None,
        'nzb.nzbget.categoryAnime': str | None,
        'nzb.nzbget.categoryAnimeBacklog': str | None,
        'nzb.nzbget.categoryBacklog': str | None,
        'nzb.nzbget.host': str | None,
        'nzb.nzbget.priority': int,
        'nzb.nzbget.useHttps': bool,
        'nzb.nzbget.username': str | None,
        'nzb.nzbget.password': str | None,
        'nzb.sabnzbd.category': str | None,
        'nzb.sabnzbd.categoryAnime': str | None,
        'nzb.sabnzbd.categoryAnimeBacklog': str | None,
        'nzb.sabnzbd.categoryBacklog': str | None,
        'nzb.sabnzbd.forced': bool,
        'nzb.sabnzbd.host': str | None,
        'nzb.sabnzbd.username': str | None,
        'nzb.sabnzbd.password': str | None,
        'nzb.sabnzbd.apiKey': str | None,
    },
    'consts': {
        'qualities.values': list[ConfigurationChoice],
        'qualities.anySets': list[ConfigurationChoice],
        'qualities.presets': list[ConfigurationChoice],
        'statuses': list[ConfigurationChoice],
        'clientStatuses': list[ClientStatusChoice],
    },
    'indexers': {
        'indexers': dict[str, ConfiguredIndexer],
        'main.validLanguages': list[str],
        'main.langabbvToId': dict[str, int],
        'main.externalMappings': dict[str, str],
        'main.traktIndexers': dict[str, int],
        'main.statusMap': dict[str, list[str]],
    },
    'layout': {
        'schedule': str | None,
        'history': str | None,
        'historyLimit': str | int | None,
        'home': str | None,
        'show.specials': bool,
        'show.showListOrder': list[JsonValue] | None,
        'show.pagination.enable': bool,
        'wide': bool,
        'posterSortdir': int,
        'themeName': str | None,
        'splitHomeInTabs': bool,
        'animeSplitHome': bool,
        'fanartBackground': bool,
        'fanartBackgroundOpacity': float,
        'timezoneDisplay': str | None,
        'dateStyle': str | None,
        'timeStyle': str | None,
        'trimZero': bool,
        'sortArticle': bool,
        'fuzzyDating': bool,
        'posterSortby': str | None,
        'comingEps.displayPaused': bool,
        'comingEps.sort': str | None,
        'comingEps.missedRange': int,
        'comingEps.layout': str | None,
        'backlogOverview.status': str | None,
        'backlogOverview.period': str | None,
        'selectedRootIndex': int,
    },
    'main': {
        'themeName': str | None,
        'anonRedirect': str | None,
        'rootDirs': list[JsonValue] | None,
        'wikiUrl': str | None,
        'donationsUrl': str | None,
        'sourceUrl': str | None,
        'namingForceFolders': bool,
        'recentShows': list[JsonValue] | None,
        'addTitleWithYear': bool,
        'brokenProviders': list[JsonValue],
        'randomShowSlug': str | None,
        'showDefaults.status': int | None,
        'showDefaults.statusAfter': int | None,
        'showDefaults.quality': int | None,
        'showDefaults.subtitles': bool,
        'showDefaults.seasonFolders': bool,
        'showDefaults.anime': bool,
        'showDefaults.scene': bool,
        'showDefaults.showLists': list[JsonValue],
        'logs.debug': bool,
        'logs.dbDebug': bool,
        'logs.loggingLevels': dict[str, int],
        'logs.numErrors': int,
        'logs.numWarnings': int,
        'logs.actualLogDir': str | None,
        'logs.nr': int,
        'logs.size': float,
        'logs.subliminalLog': bool,
        'logs.privacyLevel': str | None,
        'logs.custom': dict[str, JsonValue] | list[JsonValue],
        'launchBrowser': bool,
        'defaultPage': str | None,
        'trashRemoveShow': bool,
        'trashRotateLogs': bool,
        'indexerDefaultLanguage': str | None,
        'showUpdateHour': int,
        'recommendedShowUpdateHour': int,
        'indexerTimeout': int,
        'indexerDefault': int | None,
        'plexFallBack.enable': bool,
        'plexFallBack.notifications': bool,
        'plexFallBack.timeout': int,
        'recommended.cache.shows': bool,
        'recommended.cache.trakt': bool,
        'recommended.cache.imdb': bool,
        'recommended.cache.anidb': bool,
        'recommended.cache.anilist': bool,
        'recommended.cache.purgeAfterDays': int,
        'recommended.trakt.selectedLists': list[JsonValue] | None,
        'recommended.trakt.availableLists': list[str],
        'versionNotify': bool,
        'autoUpdate': bool,
        'updateFrequency': int,
        'notifyOnUpdate': bool,
        'availableThemes': list[AvailableTheme],
        'timePresets': list[str],
        'datePresets': list[str],
        'webInterface.apiKey': str | None,
        'webInterface.log': bool,
        'webInterface.username': str | None,
        'webInterface.password': str | None,
        'webInterface.port': int,
        'webInterface.host': str | None,
        'webInterface.unixSocket': str | None,
        'webInterface.notifyOnLogin': bool,
        'webInterface.ipv6': bool,
        'webInterface.httpsEnable': bool,
        'webInterface.httpsCert': str | None,
        'webInterface.httpsKey': str | None,
        'webInterface.handleReverseProxy': bool,
        'backup.cacheDb': bool,
        'backup.cacheFiles': bool,
        'webRoot': str | None,
        'cpuPreset': str | None,
        'sslVerify': bool,
        'sslCaBundle': str | None,
        'noRestart': bool,
        'encryptionVersion': bool,
        'calendarUnprotected': bool,
        'calendarIcons': bool,
        'proxySetting': str | None,
        'proxyProviders': bool,
        'proxyIndexers': bool,
        'proxyClients': bool,
        'proxyOthers': bool,
        'skipRemovedFiles': bool,
        'epDefaultDeletedStatus': int | None,
        'developer': bool,
        'experimental': bool,
        'git.token': str | None,
        'git.remote': str | None,
        'git.path': str | None,
        'git.org': str | None,
        'git.reset': bool,
        'git.resetBranches': list[JsonValue] | None,
        'git.url': str | None,
        'backlogOverview.status': str | None,
        'backlogOverview.period': str | None,
        'providers.prowlarr.url': str | None,
        'providers.prowlarr.apikey': str | None,
    },
    'metadata': {
        'metadataProviders': dict[str, MetadataProviderConfiguration],
    },
    'notifiers': {
        'kodi.enabled': bool,
        'kodi.alwaysOn': bool,
        'kodi.notifyOnSnatch': bool,
        'kodi.notifyOnDownload': bool,
        'kodi.notifyOnSubtitleDownload': bool,
        'kodi.update.library': bool,
        'kodi.update.full': bool,
        'kodi.update.onlyFirst': bool,
        'kodi.host': list[JsonValue] | None,
        'kodi.username': str | None,
        'kodi.password': str | None,
        'kodi.libraryCleanPending': bool,
        'kodi.cleanLibrary': bool,
        'plex.server.enabled': bool,
        'plex.server.updateLibrary': bool,
        'plex.server.host': list[JsonValue] | None,
        'plex.server.https': bool,
        'plex.server.username': str | None,
        'plex.server.password': str | None,
        'plex.server.token': str | None,
        'plex.client.enabled': bool,
        'plex.client.username': str | None,
        'plex.client.host': list[JsonValue] | None,
        'plex.client.notifyOnSnatch': bool,
        'plex.client.notifyOnDownload': bool,
        'plex.client.notifyOnSubtitleDownload': bool,
        'emby.enabled': bool,
        'emby.host': str | None,
        'emby.apiKey': str | None,
        'nmj.enabled': bool,
        'nmj.host': str | None,
        'nmj.database': str | None,
        'nmj.mount': str | None,
        'nmjv2.enabled': bool,
        'nmjv2.host': str | None,
        'nmjv2.dbloc': str | None,
        'nmjv2.database': str | None,
        'synologyIndex.enabled': bool,
        'synology.enabled': bool,
        'synology.notifyOnSnatch': bool,
        'synology.notifyOnDownload': bool,
        'synology.notifyOnSubtitleDownload': bool,
        'pyTivo.enabled': bool,
        'pyTivo.host': str | None,
        'pyTivo.name': str | None,
        'pyTivo.shareName': str | None,
        'growl.enabled': bool,
        'growl.host': str | None,
        'growl.password': str | None,
        'growl.notifyOnSnatch': bool,
        'growl.notifyOnDownload': bool,
        'growl.notifyOnSubtitleDownload': bool,
        'prowl.enabled': bool,
        'prowl.api': list[JsonValue] | None,
        'prowl.messageTitle': str | None,
        'prowl.priority': int,
        'prowl.notifyOnSnatch': bool,
        'prowl.notifyOnDownload': bool,
        'prowl.notifyOnSubtitleDownload': bool,
        'libnotify.enabled': bool,
        'libnotify.notifyOnSnatch': bool,
        'libnotify.notifyOnDownload': bool,
        'libnotify.notifyOnSubtitleDownload': bool,
        'pushover.enabled': bool,
        'pushover.apiKey': str | None,
        'pushover.userKey': str | None,
        'pushover.device': list[JsonValue] | None,
        'pushover.sound': str | None,
        'pushover.priority': int,
        'pushover.notifyOnSnatch': bool,
        'pushover.notifyOnDownload': bool,
        'pushover.notifyOnSubtitleDownload': bool,
        'boxcar2.enabled': bool,
        'boxcar2.notifyOnSnatch': bool,
        'boxcar2.notifyOnDownload': bool,
        'boxcar2.notifyOnSubtitleDownload': bool,
        'boxcar2.accessToken': str | None,
        'pushalot.enabled': bool,
        'pushalot.notifyOnSnatch': bool,
        'pushalot.notifyOnDownload': bool,
        'pushalot.notifyOnSubtitleDownload': bool,
        'pushalot.authToken': str | None,
        'pushbullet.enabled': bool,
        'pushbullet.notifyOnSnatch': bool,
        'pushbullet.notifyOnDownload': bool,
        'pushbullet.notifyOnSubtitleDownload': bool,
        'pushbullet.api': str | None,
        'pushbullet.device': str | None,
        'join.enabled': bool,
        'join.notifyOnSnatch': bool,
        'join.notifyOnDownload': bool,
        'join.notifyOnSubtitleDownload': bool,
        'join.api': str | None,
        'join.device': str | None,
        'freemobile.enabled': bool,
        'freemobile.notifyOnSnatch': bool,
        'freemobile.notifyOnDownload': bool,
        'freemobile.notifyOnSubtitleDownload': bool,
        'freemobile.api': str | None,
        'freemobile.id': str | None,
        'telegram.enabled': bool,
        'telegram.notifyOnSnatch': bool,
        'telegram.notifyOnDownload': bool,
        'telegram.notifyOnSubtitleDownload': bool,
        'telegram.api': str | None,
        'telegram.id': str | None,
        'discord.enabled': bool,
        'discord.notifyOnSnatch': bool,
        'discord.notifyOnDownload': bool,
        'discord.notifyOnSubtitleDownload': bool,
        'discord.webhook': str | None,
        'discord.tts': bool,
        'discord.overrideAvatar': bool,
        'discord.name': str | None,
        'twitter.enabled': bool,
        'twitter.notifyOnSnatch': bool,
        'twitter.notifyOnDownload': bool,
        'twitter.notifyOnSubtitleDownload': bool,
        'twitter.dmto': str | None,
        'twitter.prefix': str | None,
        'twitter.directMessage': bool,
        'trakt.enabled': bool,
        'trakt.pinUrl': str | None,
        'trakt.username': str | None,
        'trakt.accessToken': str | None,
        'trakt.timeout': int,
        'trakt.defaultIndexer': int,
        'trakt.sync': bool,
        'trakt.syncRemove': bool,
        'trakt.syncWatchlist': bool,
        'trakt.syncToWatchlist': bool,
        'trakt.methodAdd': int,
        'trakt.removeWatchlist': bool,
        'trakt.removeSerieslist': bool,
        'trakt.removeShowFromApplication': bool,
        'trakt.startPaused': bool,
        'trakt.blacklistName': str | None,
        'email.enabled': bool,
        'email.notifyOnSnatch': bool,
        'email.notifyOnDownload': bool,
        'email.notifyOnSubtitleDownload': bool,
        'email.host': str | None,
        'email.port': int | None,
        'email.from': str | None,
        'email.tls': bool,
        'email.username': str | None,
        'email.password': str | None,
        'email.addressList': list[JsonValue] | None,
        'email.subject': str | None,
        'slack.enabled': bool,
        'slack.notifyOnSnatch': bool,
        'slack.notifyOnDownload': bool,
        'slack.notifyOnSubtitleDownload': bool,
        'slack.webhook': str | None,
    },
    'postprocessing': {
        'naming.pattern': str | None,
        'naming.multiEp': int,
        'naming.patternAirByDate': str | None,
        'naming.patternSports': str | None,
        'naming.patternAnime': str | None,
        'naming.enableCustomNamingAirByDate': bool,
        'naming.enableCustomNamingSports': bool,
        'naming.enableCustomNamingAnime': bool,
        'naming.animeMultiEp': int,
        'naming.animeNamingType': int,
        'naming.stripYear': bool,
        'showDownloadDir': str | None,
        'defaultClientPath': str | None,
        'processAutomatically': bool,
        'postponeIfSyncFiles': bool,
        'postponeIfNoSubs': bool,
        'renameEpisodes': bool,
        'createMissingShowDirs': bool,
        'addShowsWithoutDir': bool,
        'moveAssociatedFiles': bool,
        'nfoRename': bool,
        'airdateEpisodes': bool,
        'unpack': bool,
        'deleteRarContent': bool,
        'noDelete': bool,
        'processMethod': str | None,
        'specificProcessMethod': bool,
        'processMethodTorrent': str | None,
        'processMethodNzb': str | None,
        'reflinkAvailable': bool,
        'autoPostprocessorFrequency': int,
        'syncFiles': list[JsonValue] | None,
        'fileTimestampTimezone': str | None,
        'allowedExtensions': list[JsonValue] | None,
        'extraScripts': list[JsonValue] | None,
        'extraScriptsUrl': str,
        'multiEpStrings': dict[str, str],
        'downloadHandler.enabled': bool,
        'downloadHandler.frequency': int,
        'downloadHandler.minFrequency': int,
        'downloadHandler.torrentSeedRatio': float,
        'downloadHandler.torrentSeedAction': str | None,
        'ffmpeg.checkStreams': bool,
        'ffmpeg.path': str | None,
    },
    'search': {
        'general.randomizeProviders': bool,
        'general.downloadPropers': bool,
        'general.checkPropersInterval': str | None,
        'general.propersSearchDays': int,
        'general.backlogDays': int,
        'general.backlogFrequency': int,
        'general.minBacklogFrequency': int,
        'general.dailySearchFrequency': int,
        'general.minDailySearchFrequency': int,
        'general.usenetRetention': int,
        'general.trackersList': list[JsonValue] | None,
        'general.allowHighPriority': bool,
        'general.removeFromClient': bool,
        'general.cacheTrimming': bool,
        'general.maxCacheAge': int,
        'general.failedDownloads.enabled': bool,
        'general.failedDownloads.deleteFailed': bool,
        'filters.ignored': list[JsonValue] | None,
        'filters.undesired': list[JsonValue] | None,
        'filters.preferred': list[JsonValue] | None,
        'filters.required': list[JsonValue] | None,
        'filters.ignoredSubsList': list[JsonValue] | None,
        'filters.ignoreUnknownSubs': bool,
    },
    'subtitles': {
        'enabled': bool,
        'languages': list[JsonValue] | None,
        'wantedLanguages': list[NamedLanguage],
        'codeFilter': list[NamedLanguage],
        'services': list[JsonValue] | None,
        'stopAtFirst': bool,
        'eraseCache': bool,
        'location': str | None,
        'finderFrequency': int,
        'perfectMatch': bool,
        'logHistory': bool,
        'multiLanguage': bool,
        'keepOnlyWanted': bool,
        'ignoreEmbeddedSubs': bool,
        'acceptUnknownEmbeddedSubs': bool,
        'hearingImpaired': bool,
        'preScripts': list[JsonValue] | None,
        'extraScripts': list[JsonValue] | None,
        'wikiUrl': str | None,
        'providerLogins.addic7ed.user': str | None,
        'providerLogins.addic7ed.pass': str | None,
        'providerLogins.legendastv.user': str | None,
        'providerLogins.legendastv.pass': str | None,
        'providerLogins.opensubtitles.user': str | None,
        'providerLogins.opensubtitles.pass': str | None,
    },
    'system': {
        'configLoaded': bool,
        'memoryUsage': str,
        'memoryPeak': str,
        'schedulers': list[SchedulerConfiguration],
        'showQueue': list[ConfiguredShowQueueItem],
        'postProcessQueue': list[dict[str, JsonValue]],
        'diskSpace': ConfiguredDiskSpace,
        'branch': str | None,
        'commitHash': str | None,
        'release': str | None,
        'sslVersion': str | None,
        'pythonVersion': str,
        'databaseVersion.major': int,
        'databaseVersion.minor': int,
        'os': str,
        'pid': int,
        'locale': str,
        'localUser': str,
        'timezone': str | None,
        'programDir': str,
        'dataDir': str,
        'configFile': str,
        'dbPath': str,
        'cacheDir': str,
        'logDir': str | None,
        'appArgs': list[str],
        'webRoot': str | None,
        'runsInDocker': bool,
        'gitRemoteBranches': list[str],
        'cpuPresets': dict[str, int],
        'newestVersionMessage': str | None,
        'news.lastRead': str | None,
        'news.latest': str | None,
        'news.unread': int,
        'ffprobeVersion': str,
    },
}


def _nested_model(name: str, fields: dict[str, Any], *, partial: bool = False) -> type[BaseModel]:
    """Build nested schemas from reviewed dotted paths, without consulting settings."""
    tree: dict[str, Any] = {}
    for path, annotation in fields.items():
        node = tree
        parts = path.split('.')
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = annotation

    def build(model_name, node):
        definitions = {}
        for key, value in node.items():
            annotation = build(model_name + key[:1].upper() + key[1:], value) if isinstance(value, dict) else value
            # None is only an omitted-field default; null is not silently added
            # to the advertised type of every partial-update setting.
            definitions[key] = (annotation, Field(default=None) if partial else Field())
        return create_model(model_name, __base__=ConfigurationObject, **definitions)

    return build(name, tree)


def _patch_annotation(descriptor):
    """Describe accepted primitive types, not the converted storage value."""
    kind = descriptor.attr_type
    if isinstance(descriptor, EnumField):
        values = inspect.getclosurevars(descriptor.validator).nonlocals['enums']
        return Annotated[kind, Field(json_schema_extra={'enum': list(values)})]
    if kind is list:
        return list[JsonValue]
    if kind is dict:
        return dict[str, JsonValue]
    if isinstance(kind, tuple):
        return Union[kind]
    return kind


PATCH_FIELDS = {path: _patch_annotation(descriptor) for path, descriptor in ConfigHandler.patches.items()}
PATCH_FIELDS['metadata.metadataProviders'] = dict[str, MetadataProviderPatch]
ConfigurationPatch = _nested_model('ConfigurationPatch', PATCH_FIELDS, partial=True)
SECTION_MODELS = {
    section: _nested_model('Configuration' + section.title(), fields)
    for section, fields in RESPONSE_FIELDS.items()
}
AllConfiguration = _nested_model('AllConfiguration', SECTION_MODELS)
ConfigurationSection = Union[tuple(SECTION_MODELS.values())]


def _error(description):
    return {'model': ConfigurationError, 'description': description}


CONTRACTS = {
    ('ConfigHandler', 'GET', 0): {
        'operation_id': 'getConfiguration',
        'responses': {200: {'model': AllConfiguration, 'description': 'All named configuration sections.'}},
    },
    ('ConfigHandler', 'GET', 1): {
        'operation_id': 'getConfigurationSection',
        'responses': {
            200: {'model': ConfigurationSection, 'description': 'Section selected by identifier: ' + ', '.join(SECTION_MODELS) + '.'},
            404: _error('Unknown configuration section.'),
        },
    },
    ('ConfigHandler', 'GET', 2): {
        'operation_id': 'getConfigurationField',
        'responses': {
            200: {'model': JsonValue, 'description': 'One top-level section field selected by path_param; type depends on the selected field.'},
            400: _error('Unknown field within the section.'),
            404: _error('Unknown configuration section.'),
        },
    },
    ('ConfigHandler', 'PATCH', 0): {
        'operation_id': 'patchConfigurationWithoutSection',
        'body_model': ConfigurationPatch,
        'responses': {400: _error('A configuration identifier is required.')},
    },
}
for _count, _name in ((1, 'patchConfiguration'), (2, 'patchConfigurationAtField')):
    CONTRACTS[('ConfigHandler', 'PATCH', _count)] = {
        'operation_id': _name,
        'body_model': ConfigurationPatch,
        'responses': {
            200: {'model': ConfigurationPatch, 'description': 'Only accepted settings are returned. Updates target main; path_param is ignored.'},
            400: _error('Invalid listener configuration.'),
            404: _error('Only the main configuration section is writable.'),
        },
    }
