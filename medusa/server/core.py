# coding=utf-8

from __future__ import unicode_literals

import asyncio
import errno
import logging
import os
import socket
import stat
import threading
from posixpath import join

from medusa import app
from medusa.helpers import (
    create_https_certificates,
    generate_api_key,
)
from medusa.logger.adapters.style import BraceAdapter
from medusa.server.api.v1.core import get_api_v1
from medusa.server.api.v2.alias import AliasHandler
from medusa.server.api.v2.alias_source import (
    AliasSourceHandler,
    AliasSourceOperationHandler,
)
from medusa.server.api.v2.auth import AuthHandler
from medusa.server.api.v2.router import build_api_router
from medusa.server.api.v2.config import ConfigHandler
from medusa.server.api.v2.episode_history import EpisodeHistoryHandler
from medusa.server.api.v2.episodes import EpisodeHandler
from medusa.server.api.v2.guessit import GuessitHandler
from medusa.server.api.v2.history import HistoryHandler
from medusa.server.api.v2.internal import InternalHandler
from medusa.server.api.v2.log import LogHandler
from medusa.server.api.v2.notifications import NotificationsHandler
from medusa.server.api.v2.postprocess import PostProcessHandler
from medusa.server.api.v2.providers import ProvidersHandler
from medusa.server.api.v2.recommended import RecommendedHandler
from medusa.server.api.v2.schedule import ScheduleHandler
from medusa.server.api.v2.search import SearchHandler
from medusa.server.api.v2.series import SeriesHandler
from medusa.server.api.v2.series_asset import SeriesAssetHandler
from medusa.server.api.v2.series_change_indexer import SeriesChangeIndexer
from medusa.server.api.v2.series_legacy import SeriesLegacyHandler
from medusa.server.api.v2.series_mass_edit import SeriesMassEdit
from medusa.server.api.v2.series_mass_operation import SeriesMassOperation
from medusa.server.api.v2.series_operation import SeriesOperationHandler
from medusa.server.api.v2.stats import StatsHandler
from medusa.server.api.v2.system import SystemHandler
from medusa.server.web.router import build_web_router
from medusa.server.web.core.authentication import require_web_user
from medusa.ws.handler import websocket_ui
from medusa.server.proxy import UnixSocketProxyHeadersMiddleware
from medusa.server.frontend import render_frontend

from fastapi import Depends, FastAPI
from starlette.exceptions import HTTPException
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.cors import CORSMiddleware
from starlette.datastructures import MutableHeaders
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from starlette.staticfiles import StaticFiles
import uvicorn


log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())


def _remove_stale_unix_socket(path):
    """Remove an unused Unix socket without touching other filesystem entries."""
    try:
        path_stat = os.stat(path)
    except OSError as ex:
        if ex.errno == errno.ENOENT:
            return
        raise

    if not stat.S_ISSOCK(path_stat.st_mode):
        raise ValueError('File {0} exists and is not a socket'.format(path))

    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
        probe.settimeout(1)
        try:
            probe.connect(path)
        except OSError as ex:
            if ex.errno == errno.ENOENT:
                return
            if ex.errno != errno.ECONNREFUSED:
                raise
        else:
            raise OSError(errno.EADDRINUSE, 'Unix socket is already in use: {0}'.format(path))

    log.info('Removing stale unix socket: {path}', {'path': path})
    try:
        os.unlink(path)
    except OSError as ex:
        if ex.errno != errno.ENOENT:
            raise


def _bind_unix_socket(path):
    """Bind a Unix socket when supported by the current platform."""
    if not hasattr(socket, 'AF_UNIX'):
        raise RuntimeError('Unix sockets are not supported on this platform')

    _remove_stale_unix_socket(path)
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.bind(path)
        os.chmod(path, 0o660)
        sock.setblocking(False)
        sock.listen(128)
    except BaseException:
        sock.close()
        raise
    return sock


def _remove_owned_unix_socket(path, expected_stat):
    """Remove the socket path only when it still belongs to this process."""
    if expected_stat is None:
        return

    try:
        path_stat = os.stat(path)
    except OSError as ex:
        if ex.errno == errno.ENOENT:
            return
        raise

    if stat.S_ISSOCK(path_stat.st_mode) and os.path.samestat(path_stat, expected_stat):
        os.unlink(path)


def clean_url_path(*args, **kwargs):
    """Make sure we end with a clean route."""
    end_with_slash = kwargs.pop('end_with_slash', False)
    build_path = ''
    for arg in args:
        build_path = join(build_path.strip('/'), arg.strip('/'))

    build_path = '/' + build_path if build_path else ''

    if end_with_slash:
        build_path += '/'

    return build_path


class ApiServerHeaderMiddleware:
    """Attach version metadata to API success, validation, and auth responses."""

    def __init__(self, app, api_prefix):
        self.application = app
        self.api_prefix = api_prefix

    async def __call__(self, scope, receive, send):
        async def send_response(message):
            if (message['type'] == 'http.response.start' and app.APP_VERSION
                    and scope.get('path', '').startswith(self.api_prefix)):
                MutableHeaders(scope=message)['X-Medusa-Server'] = str(app.APP_VERSION)
            await send(message)
        await self.application(scope, receive, send_response)


def configure_api_middleware(application, api_prefix='/api/v2'):
    """Use standard ASGI middleware for cross-origin API clients."""
    application.add_middleware(
        CORSMiddleware, allow_origins=['*'],
        allow_methods=['GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'],
        allow_headers=['Origin', 'Accept', 'Authorization', 'Content-Type',
                       'X-Requested-With', 'X-CSRF-Token', 'X-Api-Key', 'X-Auth', 'X-Medusa-Server'],
        expose_headers=['X-Medusa-Server', 'X-Pagination-Page', 'X-Pagination-Limit',
                        'X-Pagination-Count', 'X-Pagination-Total', 'Link'],
    )
    application.add_middleware(ApiServerHeaderMiddleware, api_prefix=api_prefix)


def configure_api_errors(application):
    """Keep the API's established error envelope with native exceptions."""
    @application.exception_handler(HTTPException)
    async def http_error(request, exc):
        return JSONResponse({'error': exc.detail}, status_code=exc.status_code, headers=exc.headers)


def get_api_controllers():
    """Specific child resources precede parent resource path parameters."""
    return [
        PostProcessHandler,
        ProvidersHandler,
        EpisodeHistoryHandler,
        NotificationsHandler,
        ScheduleHandler,
        HistoryHandler,
        SearchHandler,
        GuessitHandler,
        EpisodeHandler,
        SeriesMassEdit,
        SeriesMassOperation,
        SeriesChangeIndexer,
        SeriesOperationHandler,
        SeriesAssetHandler,
        SeriesLegacyHandler,
        SeriesHandler,
        ConfigHandler,
        StatsHandler,
        InternalHandler,
        LogHandler,
        AliasSourceOperationHandler,
        AliasSourceHandler,
        AliasHandler,
        SystemHandler,
        AuthHandler,
        RecommendedHandler,
    ]


class ReadyServer(uvicorn.Server):
    """Publish readiness only after ASGI lifespan and listeners have started."""

    def __init__(self, config, ready):
        super().__init__(config)
        self.ready = ready

    async def startup(self, sockets=None):
        await super().startup(sockets=sockets)
        if self.started:
            self.ready.set()


class AppWebServer(threading.Thread):
    def __init__(self, options=None):
        threading.Thread.__init__(self)
        self.daemon = True
        self.alive = True
        self.name = 'FASTAPI'

        self.options = options or {}
        self.options.setdefault('port', 8081)
        self.options.setdefault('host', '0.0.0.0')
        self.options.setdefault('unix_socket', None)
        self.options.setdefault('log_dir', None)
        self.options.setdefault('username', '')
        self.options.setdefault('password', '')
        self.options.setdefault('web_root', '/')
        assert isinstance(self.options['port'], int)
        assert 'data_root' in self.options

        self.server = None
        self.io_loop = None
        self._unix_socket_stat = None
        self.ready = threading.Event()
        self.startup_error = None

        # video root
        if app.ROOT_DIRS:
            root_dirs = app.ROOT_DIRS
            self.video_root = root_dirs[int(root_dirs[0]) + 1]
        else:
            self.video_root = None

        # web root
        if self.options['web_root']:
            app.WEB_ROOT = self.options['web_root'] = clean_url_path(self.options['web_root'])

        # Configure root to selected theme.
        app.WEB_ROOT = self.options['theme_path'] = clean_url_path(app.WEB_ROOT)

        # Configure the directory to the theme's data root.
        app.THEME_DATA_ROOT = self.options['theme_data_root'] = os.path.join(self.options['data_root'], app.THEME_NAME)

        # api root
        if not app.API_KEY:
            app.API_KEY = generate_api_key()
        self.options['api_root'] = r'{root}/api/(?:v1/)?{key}'.format(root=app.WEB_ROOT, key=app.API_KEY)
        self.options['api_v2_root'] = r'{root}/api/v2'.format(root=app.WEB_ROOT)

        # websocket root
        self.options['web_socket'] = r'{root}/ws'.format(root=app.WEB_ROOT)

        # HTTPS setup
        self.enable_https = self.options['enable_https']
        self.https_cert = self.options['https_cert']
        self.https_key = self.options['https_key']

        if self.enable_https:
            # If either the HTTPS certificate or key do not exist, make some self-signed ones.
            if not (self.https_cert and os.path.exists(self.https_cert)) or not (
                    self.https_key and os.path.exists(self.https_key)):
                if not create_https_certificates(self.https_cert, self.https_key):
                    log.info('Unable to create CERT/KEY files, disabling HTTPS')
                    app.ENABLE_HTTPS = False
                    self.enable_https = False

            if not (os.path.exists(self.https_cert) and os.path.exists(self.https_key)):
                log.warning('Disabled HTTPS because of missing CERT and KEY files')
                app.ENABLE_HTTPS = False
                self.enable_https = False

        self.settings = {
            'cookie_secret': app.WEB_COOKIE_SECRET,
            'login_url': '{root}/login/'.format(root=self.options['theme_path']),
        }
        root = self.options['theme_path']
        self.app = FastAPI(title='Medusa', docs_url=root + '/docs',
                           redoc_url=root + '/redoc', openapi_url=root + '/openapi.json')
        self.app.state.settings = self.settings
        if app.HANDLE_REVERSE_PROXY and self.options.get('unix_socket'):
            self.app.add_middleware(UnixSocketProxyHeadersMiddleware)
        if app.WEB_USE_GZIP:
            self.app.add_middleware(GZipMiddleware, minimum_size=1024)

        configure_api_errors(self.app)
        configure_api_middleware(self.app, root + '/api/v2')

        # Register on the owning application so FastAPI does not retain another
        # full dependency graph for an included copy of every legacy URL.
        build_api_router(get_api_controllers(), root + '/api/v2', router=self.app)
        async def api_builder():
            return RedirectResponse(root + '/apibuilder/')

        self.app.add_api_route(root + '/api/builder', api_builder, methods=['GET'], include_in_schema=False)
        for path in ('/api/v1/{api_key}', '/api/{api_key}'):
            self.app.add_api_route(root + path, get_api_v1, methods=['GET'], tags=['API v1'])
            self.app.add_api_route(root + path + '/{command_path:path}', get_api_v1,
                                   methods=['GET'], include_in_schema=False)

        ws_path = root + '/ws/ui'
        self.app.add_api_websocket_route(ws_path, websocket_ui)
        self.app.add_api_websocket_route(ws_path + '/{path:path}', websocket_ui)

        self.app.mount(root + '/react', StaticFiles(directory=os.path.join(app.PROG_DIR, 'static', 'web'), check_dir=False), name='react-assets')

        self.static_mounts = []
        for url_path, directory in (
            ('images', 'assets/img'), ('css', 'assets/css'),
            ('js', 'assets/js'), ('fonts', 'assets/fonts'),
        ):
            static = StaticFiles(directory=os.path.join(app.THEME_DATA_ROOT, directory), check_dir=False)
            self.static_mounts.append((static, directory))
            self.app.mount(root + '/' + url_path, static, name=url_path.replace('/', '-'))
        self.app.mount(root + '/cache/images', StaticFiles(
            directory=os.path.join(app.CACHE_DIR, 'images'), check_dir=False), name='cached-images')
        if self.video_root:
            self.app.mount(root + '/videos', StaticFiles(directory=self.video_root, check_dir=False), name='videos')

        async def favicon():
            return FileResponse(os.path.join(app.THEME_DATA_ROOT, 'assets', 'img', 'ico', 'favicon.ico'))

        def legacy_frontend():
            return HTMLResponse(render_frontend())

        self.app.add_api_route(root + '/favicon.ico', favicon, methods=['GET', 'HEAD'], include_in_schema=False)
        self.app.add_api_route(root + '/vue', legacy_frontend, methods=['GET', 'HEAD'],
                               dependencies=[Depends(require_web_user)], include_in_schema=False)
        self.app.add_api_route(root + '/vue/{path:path}', legacy_frontend, methods=['GET', 'HEAD'],
                               dependencies=[Depends(require_web_user)], include_in_schema=False)
        build_web_router(root, self.settings, router=self.app)

    def change_theme(self):
        """Refresh Starlette static directories after the configured theme changes."""
        for static, relative in self.static_mounts:
            static.directory = os.path.join(app.THEME_DATA_ROOT, relative)
            static.all_directories = [static.directory]
            static.config_checked = False

    def run(self):
        unix_socket = self.options.get('unix_socket')
        tcp_enabled = self.options['port'] != 0
        if not tcp_enabled and not unix_socket:
            self.startup_error = ValueError('Configure a TCP port or Unix socket.')
            self.alive = False
            self.ready.set()
            return

        sockets = []
        try:
            if unix_socket:
                sockets.append(_bind_unix_socket(unix_socket))
                self._unix_socket_stat = os.stat(unix_socket)
                log.info('Starting Medusa on unix://{path}', {'path': unix_socket})
            if tcp_enabled:
                host = self.options['host']
                family = socket.AF_INET6 if ':' in host or (not host and app.WEB_IPV6) else socket.AF_INET
                sock = socket.socket(family, socket.SOCK_STREAM)
                sockets.append(sock)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                if family == socket.AF_INET6:
                    sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
                sock.bind((host, self.options['port']))
                sock.listen(128)
                sock.setblocking(False)
                log.info('Starting Medusa on {scheme}://{host}:{port}{web_root}/', {
                    'scheme': 'https' if self.enable_https else 'http',
                    'host': host, 'port': self.options['port'],
                    'web_root': self.options['theme_path'],
                })
            config = uvicorn.Config(
                self.app, host=self.options['host'], port=self.options['port'],
                loop='asyncio', lifespan='on', access_log=bool(app.WEB_LOG),
                proxy_headers=bool(app.HANDLE_REVERSE_PROXY),
                forwarded_allow_ips='127.0.0.1,::1',
                ssl_certfile=self.https_cert if self.enable_https else None,
                ssl_keyfile=self.https_key if self.enable_https else None,
                log_config=None, timeout_graceful_shutdown=10,
            )
            self.server = ReadyServer(config, self.ready)
            self.io_loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self.io_loop)
            if not self.alive:
                self.server.should_exit = True
            self.io_loop.run_until_complete(self.server.serve(sockets=sockets))
            if not self.server.started:
                self.startup_error = RuntimeError('ASGI application startup failed.')
        except (Exception, SystemExit) as error:
            self.startup_error = error
            log.exception('Could not start the FastAPI web server')
        finally:
            self.alive = False
            for sock in sockets:
                sock.close()
            if self.io_loop is not None:
                self.io_loop.run_until_complete(self.io_loop.shutdown_asyncgens())
                self.io_loop.close()
            if unix_socket:
                try:
                    _remove_owned_unix_socket(unix_socket, self._unix_socket_stat)
                except OSError as ex:
                    log.warning('Failed to remove unix socket {path}: {ex}',
                                {'path': unix_socket, 'ex': ex})
            self.ready.set()

    def wait_until_ready(self, timeout=15):
        """Report startup failures to the caller before background jobs launch."""
        if not self.ready.wait(timeout):
            raise RuntimeError('Timed out waiting for the FastAPI web server to start.')
        if self.startup_error is not None:
            raise RuntimeError('Could not start the FastAPI web server: {}'.format(
                self.startup_error)) from self.startup_error
        if self.server is None or not self.server.started:
            raise RuntimeError('The FastAPI web server did not start.')

    def shutDown(self):
        self.alive = False
        if self.server is not None:
            self.server.should_exit = True
        if self.is_alive() and threading.current_thread() is not self:
            self.join(timeout=15)

