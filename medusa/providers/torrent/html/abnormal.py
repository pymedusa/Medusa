# coding=utf-8

"""Provider code for Abnormal."""

from __future__ import unicode_literals

import logging
import re

from medusa import tv
from medusa.bs4_parser import BS4Parser
from medusa.helper.common import convert_size
from medusa.logger.adapters.style import BraceAdapter
from medusa.providers.torrent.torrent_provider import TorrentProvider

from requests.compat import urljoin
from requests.utils import dict_from_cookiejar

log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())


class ABNormalProvider(TorrentProvider):
    """ABNormal Torrent provider."""

    def __init__(self):
        """Initialize the class."""
        super(ABNormalProvider, self).__init__('ABNormal')

        # Credentials
        self.username = None
        self.password = None

        # URLs
        self.url = 'https://abn.lol'
        self.urls = {
            'login': urljoin(self.url, 'Home/Login'),
            'search': urljoin(self.url, 'Torrent'),
        }

        # Proper Strings
        self.proper_strings = ['PROPER']

        # Miscellaneous Options

        # Cache
        self.cache = tv.Cache(self, min_time=30)

    def search(self, search_strings, age=0, ep_obj=None, **kwargs):
        """
        Search a provider and parse the results.

        :param search_strings: A dict with mode (key) and the search value (value)
        :param age: Not used
        :param ep_obj: Not used
        :returns: A list of search results (structure)
        """
        results = []
        if not self.login():
            return results

        # Search Params
        search_params = {
            'SelectedCats': '1',   # "Series" category
            'SortOn': 'Created',  # Sorting: Available parameters: ReleaseName, Seeders, Leechers, Snatched, Size
            'SortOrder': 'DESC',  # Both ASC and DESC are available for sort direction
        }

        for mode in search_strings:
            log.debug('Search mode: {0}', mode)

            for search_string in search_strings[mode]:

                if mode != 'RSS':
                    log.debug('Search string: {search}',
                              {'search': search_string})
                    search_params['order'] = 'Seeders'

                search_params['search'] = re.sub(r'[()]', '', search_string)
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
            torrent_table = html.find(class_='table-rows')
            torrent_rows = torrent_table('tr') if torrent_table else []

            # Continue only if at least one release is found
            if len(torrent_rows) < 2:
                log.debug('Data returned from provider does not contain any torrents')
                return items

            # Catégorie, Release, Date, DL, Size, C, S, L
            labels = [label.get_text(strip=True) for label in torrent_rows[0]('th')]

            # Skip column headers
            for row in torrent_rows[1:]:
                cells = row('td')
                if len(cells) < len(labels):
                    continue

                try:
                    title = cells[labels.index('Release')].get_text(strip=True)
                    download = cells[labels.index('DL')].find('a')['href']
                    download_url = urljoin(self.url, download)
                    if not all([title, download_url]):
                        continue

                    seeders = int(cells[labels.index('S')].get_text(strip=True))
                    leechers = int(cells[labels.index('L')].get_text(strip=True))

                    # Filter unseeded torrent
                    if seeders < self.minseed:
                        if mode != 'RSS':
                            log.debug("Discarding torrent because it doesn't meet the"
                                      ' minimum seeders: {0}. Seeders: {1}',
                                      title, seeders)
                        continue

                    size_index = labels.index('Size') if 'Size' in labels else labels.index('Taille')
                    torrent_size = cells[size_index].get_text()
                    size = convert_size(torrent_size.replace(',', '.'), units=units) or -1

                    item = {
                        'title': title,
                        'link': download_url,
                        'size': size,
                        'seeders': seeders,
                        'leechers': leechers,
                        'pubdate': None,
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
        if any(dict_from_cookiejar(self.session.cookies).values()):
            return True

        # Retrieve __RequestVerificationToken
        login_html = self.session.get(self.urls['login'])
        if not login_html or not login_html.text:
            log.warning('Unable to retrieve login form')
            return False
        with BS4Parser(login_html.text, 'html5lib') as html:
            token_input = html.find('input', attrs={'name': '__RequestVerificationToken'})
            token = token_input.get('value') if token_input else None
        if not token:
            log.warning('Unable to retrieve login token')
            return False

        login_params = {
            'Username': self.username,
            'Password': self.password,
            '__RequestVerificationToken': token,
            'RememberMe': True
        }

        response = self.session.post(self.urls['login'], data=login_params)
        if not response or not response.text:
            log.warning('Unable to connect to provider')
            return False

        if 'Erreur lors du login.' in response.text:
            log.warning('Invalid username or password. Check your settings')
            return False

        return True


provider = ABNormalProvider()
