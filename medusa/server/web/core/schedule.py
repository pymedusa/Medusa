# coding=utf-8

from __future__ import unicode_literals

from medusa.server.web.core.base import web_redirect

from medusa import app
from medusa.server.web.core.base import PageTemplate, WebRoot

from medusa.server.routing import route


@route('/schedule')
class Schedule(WebRoot):
    def __init__(self, *args, **kwargs):
        super(Schedule, self).__init__(*args, **kwargs)

    def index(self):
        """
        Render the schedule page.

        Rendered by the React frontend.
        """
        return PageTemplate(rh=self, filename='index.mako').render()

    def toggleScheduleDisplayPaused(self):
        app.COMING_EPS_DISPLAY_PAUSED = not app.COMING_EPS_DISPLAY_PAUSED

        return web_redirect('/schedule/')

    def setScheduleSort(self, sort):
        if sort not in ('date', 'network', 'show') or app.COMING_EPS_LAYOUT == 'calendar':
            sort = 'date'

        app.COMING_EPS_SORT = sort

        return web_redirect('/schedule/')
