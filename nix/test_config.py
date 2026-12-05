"""Exercise serialization and restart precedence with Medusa's ConfigObj."""
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

from configobj import ConfigObj
from config import configure


class ConfigurationTests(unittest.TestCase):
    def test_secret_references(self):
        with tempfile.TemporaryDirectory() as directory:
            config = str(Path(directory) / 'config.ini')
            settings = Path(directory) / 'settings.json'
            # These are runtime paths, intentionally not readable source files.
            path = '/run/secrets/medusa-password'
            reference = {'_secret': path}
            credential = Path(directory) / ('secret-' + hashlib.sha256(path.encode()).hexdigest())
            credential.write_text('private, #value 日本語\n', encoding='utf-8')
            settings.write_text(json.dumps({
                'General': {'web_password': reference},
                'PROVIDER': {'nested': {'token': reference}, 'tokens': ['public', reference]},
            }))
            configure(config, settings, credentials_directory=directory)
            result = ConfigObj(config, interpolation=False, encoding='UTF-8')
            expected = 'private, #value 日本語'
            self.assertEqual(result['General']['web_password'], expected)
            self.assertEqual(result['PROVIDER']['nested']['token'], expected)
            self.assertEqual(result['PROVIDER']['tokens'], ['public', expected])
            self.assertEqual(os.stat(config).st_mode & 0o777, 0o600)
            # ConfigObj cannot encode multiline list items. Failure must neither
            # expose the secret in the error nor replace the previous config.
            before = Path(config).read_bytes()
            credential.write_text('private\nsecond line\n')
            with self.assertRaisesRegex(ValueError, '^Settings cannot be serialized as ConfigObj values$'):
                configure(config, settings, credentials_directory=directory)
            self.assertEqual(Path(config).read_bytes(), before)
            settings.write_text(json.dumps({'General': {'web_password': reference}}))
            configure(config, settings, credentials_directory=directory)
            result.reload()
            self.assertEqual(result['General']['web_password'], 'private\nsecond line')
            # A new credential is used on restart; the optional INI still wins.
            credential.write_text('rotated')
            configure(config, settings, credentials_directory=directory)
            result.reload()
            self.assertEqual(result['General']['web_password'], 'rotated')
            secrets = Path(directory) / 'secrets.ini'
            secrets.write_text('[General]\nweb_password = override\n')
            configure(config, settings, str(secrets), directory)
            result.reload()
            self.assertEqual(result['General']['web_password'], 'override')
            before = Path(config).read_bytes()
            credential.unlink()
            with self.assertRaises(OSError):
                configure(config, settings, credentials_directory=directory)
            self.assertEqual(Path(config).read_bytes(), before)
            with self.assertRaises(ValueError):
                configure(config, settings)
            for invalid in [{'_secret': 'relative'}, {'_secret': 1},
                            {'_secret': path, 'extra': 'ambiguous'}]:
                settings.write_text(json.dumps({'General': {'web_password': invalid}}))
                with self.assertRaises(ValueError):
                    configure(config, settings, credentials_directory=directory)
                self.assertEqual(Path(config).read_bytes(), before)

    def test_root_directories(self):
        with tempfile.TemporaryDirectory() as directory:
            config = str(Path(directory) / 'config.ini')
            settings = Path(directory) / 'settings.json'
            # Repeated configuration also covers changing and clearing roots.
            for paths in [['/srv/tv'], ['/srv/tv, shows', '/srv/日本語|anime'], []]:
                with self.subTest(paths=paths):
                    settings.write_text(json.dumps({'General': {'root_dirs': paths}}))
                    configure(config, settings)
                    result = ConfigObj(config, interpolation=False, encoding='UTF-8')
                    expected = ['0'] + paths if paths else []
                    self.assertEqual(result['General']['root_dirs'], expected)
                    configure(config, settings)
                    result.reload()
                    self.assertEqual(result['General']['root_dirs'], expected)
                    settings.write_text('{}')
                    configure(config, settings)
                    result.reload()
                    self.assertEqual(result['General']['root_dirs'], expected)

            before = Path(config).read_bytes()
            for invalid in ['0|/srv/tv', [1], [True], [None]]:
                with self.subTest(invalid=invalid):
                    settings.write_text(json.dumps({'General': {'root_dirs': invalid}}))
                    with self.assertRaises(ValueError):
                        configure(config, settings)
                    self.assertEqual(Path(config).read_bytes(), before)

    def test_round_trip_and_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            config = str(Path(directory) / 'config.ini')
            settings = Path(directory) / 'settings.json'
            secrets = Path(directory) / 'secrets.ini'
            values = {'General': {'web_port': 9090, 'enabled': True, 'disabled': False,
                                  'ratio': 1.25, 'empty': '', 'empty_list': [],
                                  'single': ['one'], 'list': ['a,b', '#quoted', '日本語'],
                                  'pattern': '%(show_name)s', 'multiline': 'a\nb'},
                      'CUSTOM_PROVIDER': {'nested': {'token': 'public'}}}
            settings.write_text(json.dumps(values))
            secrets.write_text('[CUSTOM_PROVIDER]\n[[nested]]\ntoken = private\n')
            configure(config, settings, str(secrets))
            result = ConfigObj(config, interpolation=False, encoding='UTF-8')
            self.assertEqual(result['General']['enabled'], '1')
            self.assertEqual(result['General']['disabled'], '0')
            self.assertEqual(result['General']['list'], values['General']['list'])
            self.assertEqual(result['General']['single'], ['one'])
            self.assertEqual(result['General']['empty_list'], [])
            self.assertEqual(result['General']['pattern'], '%(show_name)s')
            self.assertEqual(result['General']['multiline'], 'a\nb')
            self.assertEqual(result['CUSTOM_PROVIDER']['nested']['token'], 'private')
            self.assertEqual(os.stat(config).st_mode & 0o777, 0o600)
            result['General']['web_port'] = '1234'
            result['General']['ui_only'] = 'preserved'
            result.write()
            configure(config, settings, str(secrets))
            result.reload()
            self.assertEqual(result['General']['web_port'], '9090')
            self.assertEqual(result['General']['ui_only'], 'preserved')
            before = Path(config).read_bytes()
            with self.assertRaises(OSError):
                configure(config, settings, str(secrets) + '.missing')
            self.assertEqual(Path(config).read_bytes(), before)
            settings.write_text('{"General": {"invalid": null}}')
            with self.assertRaises(ValueError):
                configure(config, settings)
            self.assertEqual(Path(config).read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
