# coding=utf-8

from __future__ import unicode_literals

from medusa.server.web.core import PageTemplate
from medusa.server.web.home.handler import Home

from medusa.server.routing import route


@route('/changes')
class HomeChangeLog(Home):

    def __init__(self, *args, **kwargs):
        super(HomeChangeLog, self).__init__(*args, **kwargs)

    def index(self):
        """
        Render the IRC page.

        Rendered by the React frontend.
        """
        t = PageTemplate(rh=self, filename='index.mako')
        return t.render()
