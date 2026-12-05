"""Overlay declarative settings onto Medusa's writable ConfigObj file."""
import hashlib
import json
import os
import sys
import tempfile

from configobj import ConfigObj, ConfigObjError


def normalize(value, credentials_directory=None):
    """Medusa stores booleans as 0/1, including in provider settings."""
    if isinstance(value, dict):
        if '_secret' in value:
            path = value['_secret']
            if set(value) != {'_secret'} or not isinstance(path, str) or not path.startswith('/'):
                raise ValueError('Secret references must contain only _secret with an absolute path')
            if not credentials_directory:
                raise ValueError('Secret references require systemd credentials')
            name = 'secret-' + hashlib.sha256(path.encode('utf-8')).hexdigest()
            with open(os.path.join(credentials_directory, name), encoding='utf-8') as secret:
                return secret.read().removesuffix('\n')
        return {key: normalize(item, credentials_directory) for key, item in value.items()}
    if isinstance(value, list):
        return [normalize(item, credentials_directory) for item in value]
    if isinstance(value, bool):
        return str(int(value))
    if isinstance(value, (str, int, float)):
        return str(value)
    raise ValueError('Settings must be strings, numbers, booleans, lists or sections')


def configure(destination, settings, secrets=None, credentials_directory=None):
    config = ConfigObj(destination, encoding='UTF-8', interpolation=False)
    with open(settings, encoding='utf-8') as source:
        declared = json.load(source)
    general = declared.get('General', {})
    if 'root_dirs' in general:
        paths = general['root_dirs']
        if not isinstance(paths, list) or not all(isinstance(path, str) for path in paths):
            raise ValueError('General.root_dirs must be a list of strings')
        # Current Medusa uses a ConfigObj list, with the default index first.
        general['root_dirs'] = ['0'] + paths if paths else []
    config.merge(normalize(declared, credentials_directory))
    if secrets:
        config.merge(ConfigObj(secrets, encoding='UTF-8', interpolation=False,
                               file_error=True))
    # Atomic replacement preserves the old configuration if serialization fails.
    fd, temporary = tempfile.mkstemp(dir=os.path.dirname(destination))
    try:
        with os.fdopen(fd, 'wb') as target:
            try:
                config.write(target)
            except ConfigObjError:
                # ConfigObj errors can include the value, which may be a secret.
                raise ValueError('Settings cannot be serialized as ConfigObj values') from None
        os.replace(temporary, destination)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


if __name__ == '__main__':
    configure(*sys.argv[1:], credentials_directory=os.environ.get('CREDENTIALS_DIRECTORY'))
