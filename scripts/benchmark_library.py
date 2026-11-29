#!/usr/bin/env python3
"""Run an isolated, offline Medusa UI benchmark with real SQLite/Series data.

Example (from the repository root):
    .venv/bin/python scripts/benchmark_library.py

The default library contains 1,000 paused shows and 20 skipped episodes per show.
No application schedulers or event workers are started. This helper never reads
an existing installation's config or database. Stop it with Ctrl-C; its marked
benchmark directory can be reused by the same command.
"""
from __future__ import annotations

import argparse
import fcntl
import gc
import html
import ipaddress
import json
import locale
import os
import re
import shutil
import signal
import sys
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKER = '.medusa-ui-benchmark.json'
STATE = 'benchmark-library-state.json'


def offline_only(event, args):
    """Prevent provider/metadata access even if a read endpoint tries it."""
    if event == 'socket.getaddrinfo':
        host = args[0]
    elif event == 'socket.connect' and isinstance(args[1], tuple):
        host = args[1][0]
    else:
        return
    try:
        local = ipaddress.ip_address(host).is_loopback
    except ValueError:
        local = host == 'localhost'
    if not local:
        raise OSError('External network access is disabled in the UI benchmark')


def initialize(directory, port):
    """Load isolated defaults and schemas without starting application workers."""
    sys.path.insert(0, str(ROOT))
    from medusa import app
    # Establish the normal domain import order before server imports.
    import medusa.tv  # noqa: F401
    from configobj import ConfigObj
    from medusa.__main__ import Application
    from medusa.databases.main_db import MainSanityCheck
    from medusa.themes import read_themes

    app.PROG_DIR = str(ROOT)
    app.DATA_DIR = str(directory)
    app.DATA_ROOT = str(ROOT / 'themes')
    app.CONFIG_FILE = str(directory / 'config.ini')
    app.PID = os.getpid()
    app.LOCALE = locale.getlocale()
    app.MY_ARGS = ['benchmark_library.py']
    app.AVAILABLE_THEMES = read_themes()
    app.CFG = ConfigObj(app.CONFIG_FILE, encoding='UTF-8', default_encoding='UTF-8')
    # Enforce offline defaults on every run, including reused benchmark configs.
    general = app.CFG.setdefault('General', {})
    general.update({
        'web_host': '127.0.0.1', 'web_port': port, 'web_root': '',
        'web_username': '', 'web_password': '', 'launch_browser': 0,
        'use_nzbs': 0, 'use_torrents': 0, 'use_download_handler': 0,
        'auto_update': 0, 'download_propers': 0, 'process_automatically': 0,
        'root_dirs': '', 'cache_dir': 'cache',
        'log_dir': 'Logs', 'git_reset': 0,
    })
    application = Application()
    app.instance = application
    # Keep the fixture's deliberately skipped future episodes and source show
    # statuses. Restore the normal application's repair hooks after startup.
    repairs = {name: getattr(MainSanityCheck, name) for name in
               ('fix_unaired_episodes', 'fix_indexer_show_statues')}
    try:
        for name in repairs:
            setattr(MainSanityCheck, name, lambda self: None)
        application.initialize(console_logging=False)
    finally:
        for name, repair in repairs.items():
            setattr(MainSanityCheck, name, repair)
    app.THEME_DATA_ROOT = str(ROOT / 'themes' / app.THEME_NAME)
    app.USE_NZBS = False
    app.USE_TORRENTS = False
    app.USE_DOWNLOAD_HANDLER = False
    app.PROCESS_AUTOMATICALLY = False
    app.USE_SUBTITLES = False
    app.USE_TRAKT = False
    app.DOWNLOAD_PROPERS = False
    app.ROOT_DIRS = [0, str(directory / 'shows')]
    for name, scheduler in vars(app).items():
        if name.endswith('_scheduler') and scheduler is not None:
            scheduler.enable = False
            scheduler.silent = True
            assert not scheduler.is_alive(), name
    # Deliberately never call Application.start(), start_threads(), or the event worker.
    return app, application


def seed(app, directory, count, episode_count, fixture=None, catalogue=None):
    """Populate real Series/episode records and verify all download work is disabled."""
    from medusa import db, image_cache, network_timezones
    from medusa.common import SKIPPED, SD
    from medusa.indexers.config import INDEXER_TVDBV2, INDEXER_TVMAZE
    from medusa.tv import Series

    database = db.DBConnection()
    allowed = {(INDEXER_TVDBV2, 900000000 + number) for number in range(1, count + 1)}
    fixtures = catalogue or ([fixture] if fixture else [])
    allowed.update((INDEXER_TVMAZE, item['show']['id']) for item in fixtures)
    existing = database.select('SELECT indexer, indexer_id FROM tv_shows')
    if any((row['indexer'], row['indexer_id']) not in allowed for row in existing):
        raise RuntimeError('Refusing to reseed shows outside this benchmark/explicit fixture; use a new --data-dir')
    app.showList = []
    network_timezones.network_dict = {f'Benchmark Network {n}': 'UTC' for n in range(1, 9)}
    posters = Path(app.CACHE_DIR) / 'images' / 'tvdb'
    posters.mkdir(parents=True, exist_ok=True)
    placeholder = ROOT / 'themes' / 'dark' / 'assets' / 'img' / 'poster-dark.jpg'
    for number in range(1, count + 1):
        show = Series(INDEXER_TVDBV2, 900000000 + number, lang='en', quality=SD)
        show.name = f'Benchmark Show {number:04d}'
        show.paused = 1
        show.default_ep_status = SKIPPED
        show.subtitles = 0
        show.scene = 0
        show.network = f'Benchmark Network {(number - 1) % 8 + 1}'
        show.genre = ('Drama|Mystery', 'Comedy|Family', 'Documentary', 'Science-Fiction|Adventure')[number % 4]
        show.classification = 'Scripted'
        show.runtime = 45
        show.status = 'Ended' if number % 3 == 0 else 'Continuing'
        show.start_year = 2000 + number % 25
        show.plot = f'Synthetic benchmark metadata for show {number:04d}. This show is paused and every episode is skipped.'
        show._location = str(directory / 'shows' / show.name)
        Path(show._location).mkdir(parents=True, exist_ok=True)
        show._show_lists = 'series'
        show._last_update_indexer = date.today().toordinal()
        show.save_to_db()
        app.showList.append(show)
        for kind in (image_cache.POSTER, image_cache.BANNER):
            target = Path(image_cache.get_path(kind, show))
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                shutil.copyfile(placeholder, target)
        if number % 250 == 0:
            print(f'Seeded {number}/{count} paused shows', flush=True)

    synthetic_shows = list(app.showList)
    real_shows = []
    for fixture in fixtures:
        metadata = fixture['show']
        real_show = Series(INDEXER_TVMAZE, metadata['id'], lang='en', quality=SD)
        real_show.name = metadata['name']
        real_show.paused = 1
        real_show.default_ep_status = SKIPPED
        real_show.subtitles = 0
        real_show.scene = 0
        network = metadata.get('network') or metadata.get('webChannel') or {}
        real_show.network = network.get('name', '')
        network_timezones.network_dict[real_show.network] = (network.get('country') or {}).get('timezone', 'UTC')
        real_show.genre = '|'.join(metadata.get('genres') or [])
        real_show.classification = metadata.get('type', '')
        real_show.runtime = metadata.get('runtime') or metadata.get('averageRuntime') or 0
        real_show.status = 'Continuing' if metadata.get('status') == 'Running' else metadata.get('status', 'Unknown')
        real_show.start_year = int((metadata.get('premiered') or '0000')[:4])
        real_show.plot = html.unescape(re.sub(r'<[^>]+>', '', metadata.get('summary') or ''))
        real_show.imdb_id = metadata['externals'].get('imdb') or ''
        real_show.airs = ', '.join(metadata.get('schedule', {}).get('days', []))
        real_show._location = str(directory / 'shows' / f'tvmaze-{metadata["id"]}')
        Path(real_show._location).mkdir(parents=True, exist_ok=True)
        real_show._show_lists = 'series'
        real_show._last_update_indexer = date.today().toordinal()
        real_show.save_to_db()
        real_show.externals = {'tvmaze_id': metadata['id'], 'tvdb_id': metadata['externals']['thetvdb'],
                               'imdb_id': real_show.imdb_id}
        real_show._save_externals_to_db()
        app.showList.append(real_show)
        real_shows.append((real_show, fixture))
        if len(real_shows) % 100 == 0:
            print(f'Seeded {len(real_shows)}/{len(fixtures)} real paused shows', flush=True)
        for kind in (image_cache.POSTER, image_cache.BANNER):
            target = Path(image_cache.get_path(kind, real_show))
            target.parent.mkdir(parents=True, exist_ok=True)
            label = 'poster' if kind == image_cache.POSTER else 'banner'
            asset = fixture['artwork'].get(label)
            if asset and asset['localPath'].resolve() != target.resolve():
                shutil.copyfile(asset['localPath'], target)

    columns = ['indexer', 'showid', 'indexerid', 'season', 'episode', 'name', 'description',
               'airdate', 'status', 'quality', 'location', 'file_size', 'subtitles',
               'subtitles_searchcount', 'subtitles_lastsearch', 'hasnfo', 'hastbn',
               'release_name', 'is_proper', 'absolute_number', 'version', 'release_group',
               'manually_searched', 'watched', 'scene_season', 'scene_episode', 'scene_absolute_number']
    rows = []
    for show in synthetic_shows:
        for episode in range(1, episode_count + 1):
            rows.append((show.indexer, show.series_id, show.series_id * 100 + episode,
                         (episode - 1) // 10 + 1, (episode - 1) % 10 + 1,
                         f'Benchmark Episode {episode:02d}', 'Synthetic episode; intentionally skipped.',
                         (date(2020, 1, 1) + timedelta(days=episode * 7)).toordinal(),
                         SKIPPED, 0, '', 0, '', 0, '0001-01-01 00:00:00', 0, 0, '', 0,
                         episode, -1, '', 0, 0, 0, 0, 0))
    for real_show, fixture in real_shows:
        for episode, (season, number) in zip(fixture['episodes'], fixture['episodeNumbers']):
            airdate = date.fromisoformat(episode['airdate']).toordinal() if episode.get('airdate') else 1
            summary = html.unescape(re.sub(r'<[^>]+>', '', episode.get('summary') or ''))
            rows.append((real_show.indexer, real_show.series_id, episode['id'], season, number,
                         episode['name'], summary, airdate, SKIPPED, 0, '', 0, '', 0,
                         '0001-01-01 00:00:00', 0, 0, '', 0, 0, -1, '', 0, 0, 0, 0, 0))
    with database.connection:
        database.connection.execute('DELETE FROM tv_episodes')
        database.connection.executemany(
            f'INSERT INTO tv_episodes ({",".join(columns)}) VALUES ({",".join("?" for _ in columns)})', rows)
    report = verify_library(app)
    report.update(
        realFixture={'slug': real_shows[0][0].slug, 'episodes': len(real_shows[0][1]['episodes'])} if len(real_shows) == 1 else None,
        realCatalogueShows=len(real_shows),
        genuineBanners=sum('banner' in item['artwork'] for item in fixtures),
    )
    return report


def verify_library(app):
    """Verify the database and workers before exposing a seeded or reused library."""
    from medusa import db
    from medusa.common import SKIPPED

    database = db.DBConnection()
    shows = database.select('SELECT COUNT(*) AS total FROM tv_shows')[0]['total']
    episodes = database.select('SELECT COUNT(*) AS total FROM tv_episodes')[0]['total']
    if not shows or shows != len(app.showList):
        raise RuntimeError('Benchmark library is empty or failed to load completely')
    if database.select('SELECT COUNT(*) AS total FROM tv_shows WHERE paused != 1')[0]['total']:
        raise RuntimeError('Benchmark library contains unpaused shows')
    if database.select('SELECT COUNT(*) AS total FROM tv_episodes WHERE status != ?', [SKIPPED])[0]['total']:
        raise RuntimeError('Benchmark library contains episodes that are not skipped')
    schedulers = [value for name, value in vars(app).items()
                  if name.endswith('_scheduler') and value is not None]
    running = sum(worker.is_alive() for worker in schedulers)
    queued = sum(len(getattr(worker.action, 'queue', [])) for worker in schedulers)
    if running or queued or app.events.is_alive():
        raise RuntimeError('Benchmark workers or queues are active')
    return {'shows': shows, 'pausedShows': sum(bool(show.paused) for show in app.showList),
            'episodes': episodes, 'skippedEpisodes': episodes, 'wantedEpisodes': 0,
            'queuedJobs': queued, 'schedulerThreadsStarted': running, 'externalNetwork': 'blocked'}


def source_spec(options):
    """Describe the requested seed so changed CLI options cannot silently reuse it."""
    if options.catalogue:
        return {'catalogue': str(options.catalogue.resolve())}
    return {'fixture': str(options.fixture.resolve()) if options.fixture else None,
            'shows': options.shows, 'episodesPerShow': options.episodes_per_show}


def legacy_timezones(options, identities, previous):
    """Upgrade old benchmarks once, reading at most one show's fixture at a time."""
    from medusa.indexers.config import INDEXER_TVDBV2, INDEXER_TVMAZE

    zones = {f'Benchmark Network {n}': 'UTC' for n in range(1, 9)}
    paths = []
    expected = []
    if options.catalogue:
        manifest = json.loads(options.catalogue.read_text())
        if manifest.get('version') != 1 or not manifest.get('complete') or manifest['shows'] != len(manifest['entries']):
            raise RuntimeError('Incomplete benchmark catalogue')
        for entry in manifest['entries']:
            path = (options.catalogue.resolve().parent / entry['file']).resolve()
            if options.catalogue.resolve().parent not in path.parents:
                raise RuntimeError('Catalogue record escapes benchmark directory')
            paths.append(path)
            expected.append([INDEXER_TVMAZE, entry['tvmazeId']])
    else:
        expected = [[INDEXER_TVDBV2, 900000000 + n] for n in range(1, options.shows + 1)]
        if options.fixture:
            paths.append(options.fixture.resolve())
        elif previous.get('realCatalogueShows'):
            raise RuntimeError('Pass the original --catalogue or --fixture when reusing this library')
    for path in paths:
        record = json.loads(path.read_text())
        metadata = record['show']
        if options.fixture:
            expected.append([INDEXER_TVMAZE, metadata['id']])
        network = metadata.get('network') or metadata.get('webChannel') or {}
        zones[network.get('name', '')] = (network.get('country') or {}).get('timezone', 'UTC')
        del record, metadata
    if sorted(expected) != identities:
        raise RuntimeError('Saved shows do not match the requested benchmark source; use --reseed to rebuild')
    if not options.catalogue:
        expected_episodes = options.shows * options.episodes_per_show + (previous.get('realFixture') or {}).get('episodes', 0)
        if previous['episodes'] != expected_episodes:
            raise RuntimeError('Saved episode count does not match the requested seed; use --reseed to rebuild')
    return zones


def reuse_library(app, application, directory, options):
    """Restore Series from SQLite without rebuilding episode rows or decoding the catalogue."""
    from medusa import db, network_timezones
    from medusa.indexers.config import INDEXER_TVMAZE

    previous = json.loads((directory / 'benchmark-report.json').read_text())
    identities = sorted([row['indexer'], row['indexer_id']] for row in
                        db.DBConnection().select('SELECT indexer, indexer_id FROM tv_shows'))
    state_path = directory / STATE
    if state_path.exists():
        state = json.loads(state_path.read_text())
        if state.get('version') != 1 or state.get('source') != source_spec(options) or state.get('identities') != identities:
            raise RuntimeError('Saved benchmark source changed; use --reseed to rebuild')
        network_timezones.network_dict = state['networkTimezones']
    else:
        network_timezones.network_dict = legacy_timezones(options, identities, previous)
    application.load_shows_from_db()
    # The fixture exposes its own TVmaze ID and empty external identifiers too;
    # the normal DB loader only returns nonempty cross-indexer mappings.
    for show in app.showList:
        if show.indexer == INDEXER_TVMAZE:
            show.externals.update(tvmaze_id=show.series_id)
            show.externals.setdefault('tvdb_id', None)
            show.externals.setdefault('imdb_id', show.imdb_id)
    report = verify_library(app)
    if any(report[key] != previous[key] for key in ('shows', 'episodes')):
        raise RuntimeError('Saved benchmark is incomplete; use --reseed to rebuild')
    for key in ('realFixture', 'realCatalogueShows', 'genuineBanners'):
        report[key] = previous.get(key)
    return report


def save_library_state(directory, options, report):
    """Persist lightweight startup metadata only after a successful verification."""
    from medusa import db, network_timezones

    state = {'version': 1, 'source': source_spec(options),
             'networkTimezones': network_timezones.network_dict,
             'identities': sorted([row['indexer'], row['indexer_id']] for row in
                                  db.DBConnection().select('SELECT indexer, indexer_id FROM tv_shows'))}
    for name, value in ((STATE, state), ('benchmark-report.json', report)):
        temporary = directory / (name + '.tmp')
        temporary.write_text(json.dumps(value, indent=2) + '\n')
        temporary.replace(directory / name)


# Only these existing, passive document routes are useful for UI inspection.
BENCHMARK_PAGES = {
    '/', '/home', '/home/displayShow', '/home/editShow', '/home/status',
    '/schedule', '/history', '/downloads', '/config', '/config/general',
    '/config/search', '/config/providers', '/config/postProcessing',
    '/config/subtitles', '/config/notifications', '/config/anime',
    '/config/backuprestore',
}
BENCHMARK_ASSETS = ('/react/', '/images/', '/cache/images/', '/css/', '/fonts/')
BENCHMARK_READ_API = re.compile(
    r'/api/v2/(?:'
    r'config(?:/\w+(?:/\w+)?)?'
    r'|stats(?:/(?:overall|show))?'
    r'|series(?:/\w+(?:/(?:'
    r'episodes(?:/s[0-9]+e[0-9]+(?:/\w+)?)?'
    r'|history(?:/\w+)?'
    r'|asset/(?:poster|banner|fanart|posterThumb|bannerThumb|network)'
    r'))?)?'
    r')'
)


def allows_benchmark_read(path):
    """Allow passive UI routes, static assets and explicit read API v2 resources."""
    path = path.rstrip('/') or '/'
    return (path in BENCHMARK_PAGES or path in ('/token', '/favicon.ico', '/openapi.json', '/docs',
                                             '/docs/oauth2-redirect', '/redoc')
            or path.startswith(BENCHMARK_ASSETS)
            or BENCHMARK_READ_API.fullmatch(path) is not None)


def serve(app, directory, port, report):
    """Serve the existing FastAPI/React application with benchmark-only write guards."""
    from fastapi.responses import JSONResponse
    from medusa.server.core import AppWebServer

    server = AppWebServer({'data_root': str(ROOT / 'themes'), 'port': port,
                           'host': '127.0.0.1', 'web_root': '', 'enable_https': False,
                           'https_cert': '', 'https_key': ''})

    @server.app.middleware('http')
    async def benchmark_read_only(request, call_next):
        if request.method not in ('GET', 'HEAD', 'OPTIONS'):
            # Layout switches are useful for comparing poster/banner/table rendering.
            if request.method == 'PATCH' and request.url.path.rstrip('/') == '/api/v2/config/main':
                payload = await request.json()
                if isinstance(payload, dict) and set(payload) == {'layout'}:
                    return await call_next(request)
            return JSONResponse({'error': 'Benchmark library is read-only; background jobs are disabled.'}, status_code=403)
        if not allows_benchmark_read(request.url.path):
            return JSONResponse({'error': 'This action is disabled in the read-only benchmark.'}, status_code=403)
        return await call_next(request)

    server.start()
    if not server.ready.wait(30) or server.startup_error:
        raise RuntimeError(f'Benchmark server did not start: {server.startup_error}')
    report.update(url=f'http://127.0.0.1:{port}/home/', pid=os.getpid(), dataDir=str(directory))
    (directory / 'benchmark-report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report), flush=True)
    stop = False

    def shutdown(_signum, _frame):
        nonlocal stop
        stop = True
    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    try:
        while not stop and server.is_alive():
            time.sleep(0.5)
    finally:
        server.shutDown()
        server.join(timeout=10)


def main():
    """Validate and reuse an isolated library, or seed it on its first run."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', type=Path, default=Path('/tmp/medusa-benchmark-1000'))
    parser.add_argument('--shows', type=int, default=1000)
    parser.add_argument('--episodes-per-show', type=int, default=20)
    parser.add_argument('--port', type=int, default=8083)
    parser.add_argument('--seed-only', action='store_true')
    parser.add_argument('--reseed', action='store_true', help='Explicitly rebuild an existing benchmark library')
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument('--fixture', type=Path, help='Explicit local TVmaze fixture.json downloaded by benchmark_fixture.py')
    sources.add_argument('--catalogue', type=Path, help='Real catalogue.json; replaces all synthetic shows/episodes')
    options = parser.parse_args()
    if options.shows < 1 or not 0 <= options.episodes_per_show <= 100:
        parser.error('Use at least one show and between 0 and 100 episodes per show')
    directory = options.data_dir.resolve()
    if options.catalogue and options.catalogue.resolve().parent != directory:
        parser.error('--data-dir must be the staged catalogue directory')
    if directory == ROOT or ROOT in directory.parents:
        parser.error('Benchmark data must live outside the repository/primary installation')
    if directory.exists() and any(directory.iterdir()) and not (directory / MARKER).exists():
        parser.error('Refusing to use an existing directory without a benchmark marker')
    if (directory / MARKER).exists():
        marker = json.loads((directory / MARKER).read_text())
        if marker.get('repository') != str(ROOT) or not (marker.get('isolatedBenchmarkOnly') or marker.get('syntheticBenchmarkOnly')):
            parser.error('Refusing a foreign benchmark directory')
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / '.benchmark.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error('This benchmark directory is already in use')
        (directory / MARKER).write_text(json.dumps({'isolatedBenchmarkOnly': True, 'repository': str(ROOT)}) + '\n')
        if (directory / STATE).exists() and not (directory / 'benchmark-report.json').exists() and not options.reseed:
            parser.error('Saved benchmark report is missing; use --reseed to rebuild')
        reuse = (directory / 'benchmark-report.json').exists() and not options.reseed
        if reuse and not (directory / 'main.db').exists():
            parser.error('Saved benchmark database is missing; use --reseed to rebuild')
        sys.addaudithook(offline_only)
        # Decode seed inputs only when actually rebuilding the benchmark.
        catalogue = fixture = None
        if not reuse:
            if options.catalogue:
                from benchmark_catalogue import load_catalogue
                catalogue = load_catalogue(options.catalogue)
            if options.fixture:
                from benchmark_fixture import load_fixture
                fixture = load_fixture(options.fixture)
        app, application = initialize(directory, options.port)
        if reuse:
            report = reuse_library(app, application, directory, options)
        else:
            report = seed(app, directory, 0 if catalogue else options.shows, options.episodes_per_show, fixture, catalogue)
        report['startupMode'] = 'reused' if reuse else 'seeded'
        save_library_state(directory, options, report)
        del catalogue, fixture
        gc.collect()
        if options.seed_only:
            print(json.dumps(report), flush=True)
        else:
            serve(app, directory, options.port, report)


if __name__ == '__main__':
    main()
