"""Overlay declarative settings onto Medusa's writable ConfigObj file."""
import json
import os
import sys
import tempfile

from configobj import ConfigObj


def normalize(value):
    """Medusa stores booleans as 0/1, including in provider settings."""
    if isinstance(value, dict):
        return {key: normalize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [normalize(item) for item in value]
    if isinstance(value, bool):
        return str(int(value))
    if isinstance(value, (str, int, float)):
        return str(value)
    raise ValueError('Settings must be strings, numbers, booleans, lists or sections')


def configure(destination, settings, secrets=None):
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
    config.merge(normalize(declared))
    if secrets:
        config.merge(ConfigObj(secrets, encoding='UTF-8', interpolation=False,
                               file_error=True))
    # Atomic replacement preserves the old configuration if serialization fails.
    fd, temporary = tempfile.mkstemp(dir=os.path.dirname(destination))
    try:
        with os.fdopen(fd, 'wb') as target:
            config.write(target)
        os.replace(temporary, destination)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


if __name__ == '__main__':
    configure(*sys.argv[1:])
