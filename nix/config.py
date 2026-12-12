"""Overlay declarative settings onto Medusa's writable ConfigObj file."""
import hashlib
import json
import os
import sys
import tempfile

from medusa.config import is_encrypted_setting
from medusa.helpers import decrypt, encrypt, generate_cookie_secret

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


def merge_settings(config, overrides):
    """Encode managed passwords and preserve existing ones if the key changes."""
    previous = config.get('General', {})
    old_version = int(previous.get('encryption_version', 0))
    old_key = previous.get('encryption_secret')
    config.merge(overrides)
    general = config.get('General', {})
    version = int(general.get('encryption_version', 0))
    if not (old_version or version):
        return
    if version and 'encryption_secret' not in general:
        general['encryption_secret'] = generate_cookie_secret()
    key = general.get('encryption_secret')
    if version and not key:
        raise ValueError('Medusa encryption requires a non-empty encryption_secret')

    for section in config.sections:
        for name in config[section].scalars:
            if not is_encrypted_setting(section, name):
                continue
            value = config[section][name]
            # Overrides contain plaintext. Values from config.ini still use the old key and version.
            if name not in overrides.get(section, {}):
                if (old_version, old_key) == (version, key):
                    continue
                if old_version and not old_key:
                    raise ValueError('Cannot migrate a Medusa password without its previous encryption_secret')
                value = decrypt(value, old_version, key=old_key)
            config[section][name] = encrypt(value, version, key=key)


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
    overrides = ConfigObj(normalize(declared, credentials_directory), interpolation=False)
    if secrets:
        overrides.merge(ConfigObj(secrets, encoding='UTF-8', interpolation=False, file_error=True))
    merge_settings(config, overrides)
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
