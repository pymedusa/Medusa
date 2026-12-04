# coding=utf-8

"""Provider code for Yggtorrent."""

from __future__ import unicode_literals

import json
import logging
import re

from medusa import tv
from medusa.bs4_parser import BS4Parser
from medusa.helper.common import (
    convert_size,
    try_int,
)
from medusa.logger.adapters.style import BraceAdapter
from medusa.providers.torrent.torrent_provider import TorrentProvider

from requests.compat import urljoin
from requests.utils import dict_from_cookiejar

import validators

log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())


class YggtorrentProvider(TorrentProvider):
    """Yggtorrent Torrent provider."""

    torrent_id_pattern = re.compile(r'\/(\d+)-')

    def __init__(self):
        """Initialize the class."""
        super(YggtorrentProvider, self).__init__('Yggtorrent')

        # Credentials
        self.username = None
        self.password = None

        # URLs
        # Check URL change here : https://yggland.fr/FAQ-Tutos/#status
        self.url = 'https://ygg.re'

        # Proper Strings
        self.proper_strings = ['PROPER', 'REPACK', 'REAL', 'RERIP']

        # Add Saison as a season pack search keyword, as this is a French provider.
        self.season_templates = (
            'S{season:0>2}',  # example: 'Series.Name.S03'
            'Saison {season}',  # example: 'Series.Name.Saison 3'
        )

        # Miscellaneous Options
        self.enable_cookies = True
        self.cookies = ''
        self.required_cookies = ('ygg_',)
        self.custom_url = None

        # Cache
        self.cache = tv.Cache(self, min_time=20)

    def search(self, search_strings, age=0, ep_obj=None, **kwargs):
        """
        Search a provider and parse the results.

        :param search_strings: A dict with mode (key) and the search value (value)
        :param age: Not used
        :param ep_obj: Not used
        :returns: A list of search results (structure)
        """
        results = []

        if self.custom_url:
            if not validators.url(self.custom_url):
                log.warning('Invalid custom url: {0}', self.custom_url)
                return results
            self.url = self.custom_url

        self.urls = {
            'auth': urljoin(self.url, 'user/ajax_usermenu'),
            'login': urljoin(self.url, 'auth/process_login'),
            'search': urljoin(self.url, 'engine/search'),
            'download': urljoin(self.url, 'engine/download_torrent?id={0}')
        }

        if not self.login():
            return results

        # Search Params
        search_params = {
            'category': 2145,
            'do': 'search'
        }

        for mode in search_strings:
            log.debug('Search mode: {0}', mode)

            for search_string in search_strings[mode]:

                if mode != 'RSS':
                    log.debug('Search string: {search}',
                              {'search': search_string})

                    search_params['name'] = re.sub(r'[()]', '', search_string)

                response = self.session.get(self.urls['search'], params=search_params)
                if not response or not response.text:
                    log.debug('No data returned from provider')
                    continue

                results += self.parse(response.text, mode)

        return results

    def parse(self, data, mode):
        """
        Parse search results for items.

        :param data: The raw response from a search
        :param mode: The current mode used to search, e.g. RSS

        :return: A list of items found
        """
        # Units
        units = ['O', 'KO', 'MO', 'GO', 'TO', 'PO']

        items = []

        with BS4Parser(data, 'html5lib') as html:
            torrent_table = html.find(class_='table-responsive results')
            torrent_rows = torrent_table('tr') if torrent_table else []

            # Continue only if at least one Release is found
            if len(torrent_rows) < 2:
                log.debug('Data returned from provider does not contain any torrents')
                return items

            # Skip column headers
            for result in torrent_rows[1:]:
                cells = result('td')
                if len(cells) < 9:
                    continue

                try:
                    info = cells[1].find('a')
                    title = info.get_text(strip=True)
                    download_url = info.get('href')
                    if not (title and download_url):
                        continue

                    torrent_id = self.torrent_id_pattern.search(download_url)
                    download_url = self.urls['download'].format(torrent_id.group(1))

                    seeders = try_int(cells[7].get_text(strip=True), 0)
                    leechers = try_int(cells[8].get_text(strip=True), 0)

                    # Filter unseeded torrent
                    if seeders < self.minseed:
                        if mode != 'RSS':
                            log.debug("Discarding torrent because it doesn't meet the"
                                      ' minimum seeders: {0}. Seeders: {1}',
                                      title, seeders)
                        continue

                    torrent_size = cells[5].get_text()
                    size = convert_size(torrent_size, sep='', units=units, default=-1)

                    pubdate_raw = cells[4].find('div', class_='hidden').get_text(strip=True)
                    pubdate = self.parse_pubdate(pubdate_raw, fromtimestamp=True)

                    item = {
                        'title': title,
                        'link': download_url,
                        'size': size,
                        'seeders': seeders,
                        'leechers': leechers,
                        'pubdate': pubdate,
                    }
                    if mode != 'RSS':
                        log.debug('Found result: {0} with {1} seeders and {2} leechers',
                                  title, seeders, leechers)

                    items.append(item)
                except (AttributeError, TypeError, KeyError, ValueError, IndexError):
                    log.exception('Failed parsing provider.')

        return items

    def login(self):
        """Login method used for logging in before doing search and torrent downloads."""
        login_params = {
            'id': self.username,
            'pass': self.password
        }

        if not self._is_authenticated():
            login_url = self.get_redirect_url(self.urls['login'])
            login_resp = self.session.post(login_url, data=login_params)
            if login_resp is None:
                log.warning('Unable to connect to provider')
                return False

            if not login_resp.ok and login_resp.status_code == 401:
                log.warning('Invalid username or password. Check your settings')
                return False

            if not self._is_authenticated():
                log.warning('Unable to connect or login to provider')
                return False

        return True

    def _is_authenticated(self):
        if not any(dict_from_cookiejar(self.session.cookies).values()) or not self.check_required_cookies():
            return False

        response = self.session.get(self.urls['auth'])
        if not response or response.status_code != 200:
            log.debug('Cannot reach account information page')
            return False

        try:
            j = json.loads(response.text)
        except Exception:
            log.warning('Cannot parse JSON response')
            return False
        if not isinstance(j, dict):
            log.warning('Account response is not a JSON object')
            return False
        nickname = j.get('nickname')
        if nickname is None or nickname == '':
            log.warning('Nickname information missing')
            return False

        return True


provider = YggtorrentProvider()
