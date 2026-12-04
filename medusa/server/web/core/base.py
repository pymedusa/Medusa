# coding=utf-8

from __future__ import unicode_literals

import os
import re

from fastapi import Request, Response
from fastapi.responses import RedirectResponse

from mako.exceptions import RichTraceback
from mako.lookup import TemplateLookup
from mako.runtime import UNDEFINED
from mako.template import Template as MakoTemplate

from medusa import (
    app,
    db,
    helpers,
    logger,
)
from medusa.server.api.v1.core import function_mapper
from medusa.server.security import read_session
from medusa.server.web.routing import page_path

from six import (
    text_type,
)

mako_lookup = None
mako_cache = None
mako_path = None


def get_lookup():
    global mako_lookup  # pylint: disable=global-statement
    global mako_cache  # pylint: disable=global-statement
    global mako_path  # pylint: disable=global-statement

    if mako_path is None:
        mako_path = os.path.join(app.THEME_DATA_ROOT, 'templates/')
    if mako_cache is None:
        mako_cache = os.path.join(app.CACHE_DIR, 'mako')
    if mako_lookup is None:
        use_strict = app.BRANCH and app.BRANCH != 'master'
        mako_lookup = TemplateLookup(directories=[mako_path],
                                     module_directory=mako_cache,
                                     #  format_exceptions=True,
                                     strict_undefined=use_strict,
                                     filesystem_checks=True)
    return mako_lookup


class PageTemplate(MakoTemplate):
    """Mako page template."""

    def __init__(self, rh, filename):
        lookup = get_lookup()
        self.template = lookup.get_template(filename)

        base_url = (rh.request.headers.get('X-Forwarded-Proto', rh.request.url.scheme) + '://'
                    + rh.request.headers.get('X-Forwarded-Host', rh.request.url.netloc))

        self.arguments = {
            'sbHttpPort': app.WEB_PORT,
            'sbHttpsPort': app.WEB_PORT,
            'sbHttpsEnabled': app.ENABLE_HTTPS,
            'sbHandleReverseProxy': app.HANDLE_REVERSE_PROXY,
            'sbDefaultPage': app.DEFAULT_PAGE,
            'loggedIn': rh.is_authenticated(),
            'sbPID': text_type(app.PID),
            'title': 'FixME',
            'header': 'FixME',
            'controller': 'FixME',
            'action': 'FixME',
            'show': UNDEFINED,
            'base_url': base_url + app.WEB_ROOT + '/',
            'realpage': '',
            'full_url': base_url + (rh.request.url.path + ('?' + rh.request.url.query if rh.request.url.query else ''))
        }

        if rh.request.headers.get('Host'):
            if rh.request.headers['Host'][0] == '[':
                self.arguments['sbHost'] = re.match(r'^\[.*\]', rh.request.headers['Host'], re.X | re.M | re.S).group(0)
            else:
                self.arguments['sbHost'] = re.match(r'^[^:]+', rh.request.headers['Host'], re.X | re.M | re.S).group(0)
        if 'X-Forwarded-Host' in rh.request.headers:
            self.arguments['sbHost'] = rh.request.headers['X-Forwarded-Host']
        if 'X-Forwarded-Port' in rh.request.headers:
            self.arguments['sbHttpsPort'] = rh.request.headers['X-Forwarded-Port']
        if 'X-Forwarded-Proto' in rh.request.headers:
            self.arguments['sbHttpsEnabled'] = True if rh.request.headers['X-Forwarded-Proto'] == 'https' else False

    def render(self, *args, **kwargs):
        """Render the Page template."""
        for key in self.arguments:
            if key not in kwargs:
                kwargs[key] = self.arguments[key]

        try:
            return self.template.render_unicode(*args, **kwargs)
        except Exception:
            kwargs['backtrace'] = RichTraceback()
            for (filename, lineno, function, _) in kwargs['backtrace'].traceback:
                logger.log(u'File {name}, line {line}, in {func}'.format
                           (name=filename, line=lineno, func=function), logger.DEBUG)
            logger.log(u'{name}: {error}'.format
                       (name=kwargs['backtrace'].error.__class__.__name__, error=kwargs['backtrace'].error))
            return get_lookup().get_template('500.mako').render_unicode(*args, **kwargs)


class WebPage:
    """Request-scoped page service using injected FastAPI request and response."""

    def __init__(self, request: Request, response: Response):
        self.request = request
        self.response = response

    def redirect(self, url, permanent=False, status=None):
        """Return a native redirect preserving the configured web prefix."""
        if not url.startswith(app.WEB_ROOT):
            url = app.WEB_ROOT + url
        return RedirectResponse(url, status_code=status or (301 if permanent else 302))

    def is_authenticated(self):
        """Report browser-session state for template rendering."""
        return not (app.WEB_USERNAME and app.WEB_PASSWORD) or bool(read_session(self.request, app.SECURE_TOKEN))


@page_path('')
class WebRoot(WebPage):
    """Base Handler for the web server."""

    def __init__(self, *args, **kwargs):
        super(WebRoot, self).__init__(*args, **kwargs)

    def index(self):
        return self.redirect('/{page}/'.format(page=app.DEFAULT_PAGE))

    def not_found(self, *args, **kwargs):
        """
        Fallback 404 route.

        [Converted to VueRouter]
        """
        t = PageTemplate(rh=self, filename='index.mako')
        return t.render()

    def server_error(self, *args, **kwargs):
        """
        Fallback 500 route.

        [Converted to VueRouter]
        """
        t = PageTemplate(rh=self, filename='index.mako')
        return t.render()

    def robots_txt(self):
        """Keep web crawlers out."""
        self.response.headers['Content-Type'] = 'text/plain'
        return 'User-agent: *\nDisallow: /'

    def apibuilder(self):
        def titler(x):
            return (helpers.remove_article(x), x)[not x or app.SORT_ARTICLE]

        main_db_con = db.DBConnection()
        shows = sorted(app.showList, key=lambda x: titler(x.name.lower()))
        episodes = {}

        results = main_db_con.select(
            'SELECT episode, season, indexer, showid '
            'FROM tv_episodes '
            'ORDER BY season ASC, episode ASC'
        )

        for result in results:
            if result['showid'] not in episodes:
                episodes[result['showid']] = {}

            if result['season'] not in episodes[result['showid']]:
                episodes[result['showid']][result['season']] = []

            episodes[result['showid']][result['season']].append(result['episode'])

        if len(app.API_KEY) == 32:
            apikey = app.API_KEY
        else:
            apikey = 'API Key not generated'

        t = PageTemplate(rh=self, filename='apiBuilder.mako')
        return t.render(title='API Builder', header='API Builder', shows=shows, episodes=episodes, apikey=apikey,
                        commands=function_mapper)

    @staticmethod
    def setPosterSortBy(sort):
        # @TODO: Replace this with poster.sort.field={name, date, network, progress} PATCH /api/v2/config/layout
        if sort not in ('name', 'date', 'network', 'progress', 'indexer'):
            sort = 'name'

        app.POSTER_SORTBY = sort
        app.instance.save_config()

    @staticmethod
    def setPosterSortDir(direction):
        # @TODO: Replace this with poster.sort.dir={asc, desc} PATCH /api/v2/config/layout
        app.POSTER_SORTDIR = int(direction)
        app.instance.save_config()
