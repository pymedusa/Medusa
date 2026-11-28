"""URL and signed-session utilities shared by native FastAPI endpoints.

Cookie wire compatibility keeps existing browser sessions valid after upgrading.
"""
import base64
import hashlib
import hmac
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def utf8(value):
    return value.encode('utf-8') if isinstance(value, str) else value


def url_concat(url, args):
    parts = urlsplit(url)
    query = parse_qsl(parts.query, keep_blank_values=True)
    query.extend(args.items() if isinstance(args, dict) else args)
    return urlunsplit(parts._replace(query=urlencode(query)))


def create_signed_value(secret, name, value, version=None, clock=None, key_version=None):
    """Create a signed cookie compatible with existing Medusa installations."""
    version = 2 if version is None else version
    timestamp = str(int((clock or time.time)())).encode('ascii')
    encoded = base64.b64encode(utf8(value))
    if version == 1:
        signature = hmac.new(utf8(secret), utf8(name) + encoded + timestamp, hashlib.sha1).hexdigest().encode('ascii')
        return b'|'.join((encoded, timestamp, signature))
    if version != 2:
        raise ValueError('Unsupported signed cookie version')
    key_version = key_version or 0
    if isinstance(secret, dict):
        secret = secret[key_version]

    def field(value):
        value = utf8(value)
        return str(len(value)).encode('ascii') + b':' + value

    signed = b'|'.join((b'2', field(str(key_version)), field(timestamp), field(name), field(encoded), b''))
    return signed + hmac.new(utf8(secret), signed, hashlib.sha256).hexdigest().encode('ascii')


def decode_signed_value(secret, name, value, max_age_days=31, clock=None, min_version=None):
    """Validate legacy v1/v2 cookies without depending on the old web server."""
    if not value or not secret:
        return None
    now = (clock or time.time)()
    value = utf8(value)
    try:
        if value.startswith(b'2|'):
            if min_version and min_version > 2:
                return None
            remaining = value[2:]
            fields = []
            for _ in range(4):
                length, separator, remaining = remaining.partition(b':')
                size = int(length)
                if not separator or size < 0 or remaining[size:size + 1] != b'|':
                    return None
                fields.append(remaining[:size])
                remaining = remaining[size + 1:]
            key_version, timestamp, signed_name, encoded = fields
            if signed_name != utf8(name) or len(remaining) != 64:
                return None
            if isinstance(secret, dict):
                secret = secret[int(key_version)]
            signature = hmac.new(utf8(secret), value[:-64], hashlib.sha256).hexdigest().encode('ascii')
            if not hmac.compare_digest(signature, remaining):
                return None
        else:
            if min_version and min_version > 1:
                return None
            encoded, timestamp, signature = value.split(b'|')
            expected = hmac.new(utf8(secret), utf8(name) + encoded + timestamp, hashlib.sha1).hexdigest().encode('ascii')
            if not hmac.compare_digest(signature, expected) or timestamp.startswith(b'0'):
                return None
            if int(timestamp) > now + 31 * 86400:
                return None
        if int(timestamp) < now - max_age_days * 86400:
            return None
        return base64.b64decode(encoded, validate=True)
    except (ValueError, TypeError, KeyError, OverflowError):
        return None


