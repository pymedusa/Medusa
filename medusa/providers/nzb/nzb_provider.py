# coding=utf-8

"""Provider code for Generic NZB Provider."""
from __future__ import unicode_literals

import logging
import os
from xml.etree import ElementTree

from medusa import app
from medusa.classes import NZBSearchResult
from medusa.helper.common import try_int
from medusa.helpers import remove_file_failed
from medusa.logger.adapters.style import BraceAdapter
from medusa.providers.generic_provider import GenericProvider

log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())


class NZBProvider(GenericProvider):
    """Generic NZB provider."""

    def __init__(self, name):
        """Initialize the class."""
        super(NZBProvider, self).__init__(name)

        self.provider_type = GenericProvider.NZB

    def is_active(self):
        """Check if provider is active."""
        return bool(app.USE_NZBS) and self.is_enabled()

    def get_result(self, series, item=None, cache=None):
        """Get result."""
        search_result = NZBSearchResult(provider=self, series=series,
                                        item=item, cache=cache)

        return search_result

    def _get_size(self, item):
        """Get result size."""
        try:
            links = item.get('links') or []
            enclosure = next((link for link in links if link.get('rel') == 'enclosure'), None)
            # Older cached entries did not retain the relation type.
            size = (enclosure if enclosure is not None else links[1]).get('length', -1)
        except (AttributeError, IndexError, TypeError):
            size = -1
        return try_int(size, -1)

    def _get_result_info(self, item):
        # Get seeders/leechers for Torznab
        seeders = item.get('seeders', -1)
        leechers = item.get('leechers', -1)
        return try_int(seeders, -1), try_int(leechers, -1)

    def _get_storage_dir(self):
        """Get nzb storage dir."""
        return app.NZB_DIR

    def _verify_download(self, file_path):
        """Reject incomplete NZBs and error pages before handing them to a client."""
        if not file_path or not os.path.isfile(file_path):
            return False

        try:
            root = ElementTree.parse(file_path).getroot()
            segments = root.findall('./{*}file/{*}segments/{*}segment')
            if root.tag.rsplit('}', 1)[-1] == 'nzb' and any(segment.text and segment.text.strip() for segment in segments):
                return True
        except (ElementTree.ParseError, OSError) as error:
            log.debug('Failed to validate NZB file: {name}. Error: {error}', {'name': file_path, 'error': error})

        remove_file_failed(file_path)
        log.warning('{name} is not a valid NZB file', {'name': file_path})
        return False

    def _get_pubdate(self, item):
        """Return publish date of the item."""
        return item.get('pubdate')
