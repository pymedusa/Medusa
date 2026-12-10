# coding=utf-8
"""First modules to initialize."""
from __future__ import print_function
from __future__ import unicode_literals

import codecs
import datetime
import mimetypes
import sys


def initialize():
    """Initialize all fixes and workarounds."""
    _check_python_version()
    _monkey_patch_logging_functions()
    _early_basic_logging()
    _register_utf8_codec()
    _ssl_configuration()
    _configure_mimetypes()
    _urllib3_disable_warnings()
    _strptime_workaround()
    _monkey_patch_bdecode()
    _configure_guessit()
    _configure_subliminal()
    _configure_knowit()


def _check_python_version():
    if sys.version_info < (3, 10):
        print('Sorry, requires Python 3.10 and above')
        sys.exit(1)


def _register_utf8_codec():
    codecs.register(lambda name: codecs.lookup('utf-8') if name == 'cp65001' else None)


def _monkey_patch_logging_functions():
    from medusa.init import logconfig
    logconfig.initialize()


def _early_basic_logging():
    import logging
    logging.basicConfig()


def _ssl_configuration():
    # https://mail.python.org/pipermail/python-dev/2014-September/136300.html
    if sys.version_info >= (2, 7, 9):
        import ssl
        ssl._create_default_https_context = ssl._create_unverified_context


def _configure_mimetypes():
    # Fix mimetypes on misconfigured systems
    mimetypes.add_type('text/css', '.css')
    mimetypes.add_type('application/sfont', '.otf')
    mimetypes.add_type('application/sfont', '.ttf')
    mimetypes.add_type('application/javascript', '.js')
    mimetypes.add_type('application/font-woff', '.woff')
    # Not sure about this one, but we also have halflings in .woff so I think it wont matter
    # mimetypes.add_type('application/font-woff2', '.woff2')


def _urllib3_disable_warnings():
    import requests
    requests.packages.urllib3.disable_warnings()


def _strptime_workaround():
    # http://bugs.python.org/issue7980#msg221094
    datetime.datetime.strptime('20110101', '%Y%m%d')


def _monkey_patch_bdecode():
    """
    Monkeypatch `bencodepy` to add an option to allow extra data, and change the default parameters.

    This allows us to not raise an exception if bencoded data contains extra data after valid prefix.
    """
    import bencodepy
    import bencodepy.compat

    class CustomBencodeDecoder(bencodepy.BencodeDecoder):
        def decode(self, value, allow_extra_data=False):
            try:
                value = bencodepy.compat.to_binary(value)
                data, length = self.decode_func[value[0:1]](value, 0)
            except (IndexError, KeyError, TypeError, ValueError):
                raise bencodepy.BencodeDecodeError('not a valid bencoded string')

            if length != len(value) and not allow_extra_data:
                raise bencodepy.BencodeDecodeError('invalid bencoded value (data after valid prefix)')

            return data

    class CustomBencode(bencodepy.Bencode):
        def __init__(self, encoding=None, encoding_fallback=None, dict_ordered=False, dict_ordered_sort=False):
            self.decoder = CustomBencodeDecoder(
                encoding=encoding,
                encoding_fallback=encoding_fallback,
                dict_ordered=dict_ordered,
                dict_ordered_sort=dict_ordered_sort,
            )
            self.encoder = bencodepy.BencodeEncoder()

        def decode(self, value, allow_extra_data=False):
            return self.decoder.decode(value, allow_extra_data=allow_extra_data)

    # Replace the default encoder
    bencodepy.DEFAULT = CustomBencode(encoding='utf-8', encoding_fallback='value')


def _configure_guessit():
    """Replace guessit with a pre-configured one, so guessit.guessit() could be called directly in any place."""
    import guessit
    from medusa.name_parser.guessit_parser import (
        guessit as pre_configured_guessit,
    )
    guessit.guessit = pre_configured_guessit


def _configure_subliminal():
    """Load subliminal with our custom configuration."""
    from subliminal import provider_manager, refiner_manager

    basename = __name__.split('.')[0]

    # Unregister
    for name in ('addic7ed = subliminal.providers.addic7ed:Addic7edProvider',):
        provider_manager.internal_extensions.remove(name)
        provider_manager.registered_extensions.append(name)
        provider_manager.unregister(name)

    # Register
    for name in ('subtitulamos = {basename}.subtitle_providers.subtitulamos:SubtitulamosProvider'.format(basename=basename),
                 'wizdom = {basename}.subtitle_providers.wizdom:WizdomProvider'.format(basename=basename),
                 'addic7ed = subliminal.providers.addic7ed:Addic7edProvider'):
        provider_manager.register(name)

    refiner_manager.register('release = {basename}.refiners.release:refine'.format(basename=basename))
    refiner_manager.register('tvepisode = {basename}.refiners.tv_episode:refine'.format(basename=basename))


def _configure_knowit():
    """Discover installed media tools using the platform's standard search paths."""
    from knowit import api
    api.initialize({})
