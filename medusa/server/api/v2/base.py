# coding=utf-8
"""API services, native FastAPI authentication, and response helpers."""
import hmac
import json
from base64 import b64decode
from binascii import Error as Base64Error
from collections import OrderedDict
from collections import abc as collections_abc
from datetime import date, datetime
from functools import partial
from itertools import islice

from fastapi import Depends, HTTPException, Request, Response
from fastapi.security import APIKeyHeader, APIKeyQuery, HTTPBasic, HTTPBasicCredentials, HTTPBearer
from fastapi.security.utils import get_authorization_scheme_param
from starlette.responses import JSONResponse

from babelfish.language import Language
import jwt
from medusa import app
from medusa.logger.adapters.style import BraceAdapter
from medusa.server.http import url_concat
from six import iteritems, string_types, text_type, viewitems
import logging

log = BraceAdapter(logging.getLogger(__name__))

api_key_header = APIKeyHeader(name='X-Api-Key', auto_error=False)
api_key_query = APIKeyQuery(name='api_key', auto_error=False)

class UTF8HTTPBasic(HTTPBasic):
    """Preserve existing UTF-8 passwords with FastAPI's Basic security schema."""

    async def __call__(self, request: Request):
        """Decode once and preserve every colon after the username separator."""
        scheme, parameter = get_authorization_scheme_param(request.headers.get('Authorization'))
        if scheme.lower() != 'basic':
            return await super().__call__(request)
        try:
            username, separator, password = b64decode(parameter, validate=True).decode('utf-8').partition(':')
        except (ValueError, UnicodeDecodeError, Base64Error) as error:
            raise self.make_not_authenticated_error() from error
        if not separator:
            raise self.make_not_authenticated_error()
        return HTTPBasicCredentials(username=username, password=password)


http_basic = UTF8HTTPBasic(auto_error=False, scheme_name='HTTPBasic')
http_bearer = HTTPBearer(auto_error=False)


def require_api_auth(
    request: Request,
    header_key=Depends(api_key_header),
    query_key=Depends(api_key_query),
    basic=Depends(http_basic),
    bearer=Depends(http_bearer),
):
    """Authenticate API requests through documented FastAPI security dependencies."""
    key = query_key or header_key
    if key and hmac.compare_digest(str(key).encode('utf-8'), str(app.API_KEY).encode('utf-8')):
        return
    token = request.headers.get('x-auth', '')
    if token.startswith('Bearer '):
        token = token[7:]
    elif bearer:
        token = bearer.credentials
    else:
        token = None
    if token:
        try:
            jwt.decode(token, app.ENCRYPTION_SECRET, algorithms=['HS256'])
            return
        except jwt.ExpiredSignatureError:
            raise HTTPException(401, 'Token has expired.')
        except jwt.InvalidTokenError:
            raise HTTPException(401, 'Invalid token.')
    if basic:
        if (hmac.compare_digest(basic.username.encode(), app.WEB_USERNAME.encode())
                and hmac.compare_digest(basic.password.encode(), app.WEB_PASSWORD.encode())):
            return
        raise HTTPException(401, 'Invalid user/pass.')
    if request.headers.get('authorization') or request.headers.get('x-auth'):
        raise HTTPException(401, 'Invalid token.')
    raise HTTPException(401, 'No authorization token.')


class ApiController:
    """Request-scoped domain operations returning native Starlette responses.

    FastAPI owns routing, authentication, validation, and execution in its thread
    pool. This class only shares domain parsing, pagination, and response formats.
    """

    name = None
    identifier = None
    path_param = None
    allowed_methods = None
    parent_handler = None

    def __init__(self, request: Request, response: Response, body=None):
        self.request = request
        self.response = response
        self.body = body

    def api_response(self, status=None, error=None, data=None, headers=None,
                     stream=None, content_type=None, **kwargs):
        headers = {**dict(self.response.headers), **{k: str(v) for k, v in (headers or {}).items()}}
        headers.pop('content-length', None)
        status = status or 200
        if status in (204, 304):
            return Response(status_code=status, headers=headers)
        if error is not None:
            return JSONResponse({'error': error}, status_code=status, headers=headers)
        if data is not None:
            return Response(json.dumps(data, default=json_default_encoder), status_code=status,
                            headers=headers, media_type=content_type or 'application/json')
        if stream is not None:
            return Response(stream, status_code=status, headers=headers, media_type=content_type)
        if 'chunk' in kwargs:
            return JSONResponse(kwargs, status_code=status, headers=headers)
        return Response(status_code=status, headers=headers)

    def _ok(self, data=None, headers=None, stream=None, content_type=None):
        return self.api_response(200, data=data, headers=headers, stream=stream, content_type=content_type)

    def _created(self, data=None, identifier=None):
        if identifier is not None:
            location = self.request.url.path
            if not location.endswith('/'):
                location += '/'

            self.response.headers['Location'] = '{0}{1}'.format(location, identifier)
        return self.api_response(201, data=data)

    def _accepted(self, data=None):
        return self.api_response(202, data=data)

    def _no_content(self):
        return self.api_response(204)

    def _multi_status(self, data=None, headers=None):
        return self.api_response(207, data=data, headers=headers)

    def _bad_request(self, error):
        return self.api_response(400, error=error)

    def _unauthorized(self, error):
        return self.api_response(401, error=error)

    def _not_found(self, error='Resource not found'):
        return self.api_response(404, error=error)

    def _method_not_allowed(self, error):
        return self.api_response(405, error=error)

    def _conflict(self, error):
        return self.api_response(409, error=error)

    def _internal_server_error(self, error='Internal Server Error'):
        return self.api_response(500, error=error)

    def _not_implemented(self):
        return self.api_response(501)

    @classmethod
    def _raise_bad_request_error(cls, error):
        raise HTTPException(400, error)

    def _get_sort(self, default):
        values = self.request.query_params.get('sort', default=default)
        if values:
            results = []
            for value in values.split(','):
                reverse = value.startswith('-')
                if reverse or value.startswith('+'):
                    value = value[1:]

                results.append((value, reverse))

            return results

    def _get_page(self):
        try:
            page = int(self.request.query_params.get('page', default=1))
            if page < 1:
                self._raise_bad_request_error('Invalid page parameter')

            return page
        except ValueError:
            self._raise_bad_request_error('Invalid page parameter')

    def _get_limit(self, default=20, maximum=1000):
        try:
            limit = self._parse(self.request.query_params.get('limit', default=default))
            if limit < 1 or limit > maximum:
                self._raise_bad_request_error('Invalid limit parameter')

            return limit
        except ValueError:
            self._raise_bad_request_error('Invalid limit parameter')

    def _paginate(self, data=None, data_generator=None, sort=None, headers=None, total=None):
        """Build pagination headers; total marks data already paginated by the database."""
        headers = dict(headers or {})
        arg_page = self._get_page()
        arg_limit = self._get_limit()

        headers.update({
            'X-Pagination-Page': arg_page,
            'X-Pagination-Limit': arg_limit
        })

        first_page = arg_page if arg_page > 0 else 1
        previous_page = None if arg_page <= 1 else arg_page - 1
        if data_generator:
            results = list(islice(data_generator(), arg_limit))
            next_page = None if len(results) < arg_limit else arg_page + 1
            last_page = None
        else:
            arg_sort = self._get_sort(default=sort)
            start = (arg_page - 1) * arg_limit
            end = start + arg_limit
            results = data
            if arg_sort and total is None:
                # Compare to earliest datetime instead of None
                def safe_compare(field, results):
                    if field == 'airDate' and results[field] is None:
                        return text_type(datetime.min)
                    return results[field]

                try:
                    for field, reverse in reversed(arg_sort):
                        results = sorted(results, key=partial(safe_compare, field), reverse=reverse)
                except KeyError:
                    return self._bad_request('Invalid sort query parameter')

            count = len(results) if total is None else total
            headers['X-Pagination-Count'] = count
            if total is None:
                results = results[start:end]
            next_page = None if end > count else arg_page + 1
            last_page = ((count - 1) // arg_limit) + 1
            headers['X-Pagination-Total'] = last_page
            if last_page <= arg_page:
                last_page = None

        # Reconstruct the query parameters
        query_params = []
        for arg, value in self.request.query_params.multi_items():
            if arg not in ('page', 'limit'):
                query_params.append((arg, value))

        bare_uri = url_concat(self.request.url.path, query_params)

        links = []
        for rel, page in (('next', next_page), ('last', last_page),
                          ('first', first_page), ('previous', previous_page)):
            if page is None:
                continue

            uri = url_concat(bare_uri, dict(page=page, limit=arg_limit))
            link = '<{uri}>; rel="{rel}"'.format(uri=uri, rel=rel)
            links.append(link)

        self.response.headers['Link'] = ', '.join(links)

        return self._ok(data=results, headers=headers)

    @classmethod
    def _parse(cls, value, function=int):
        """Parse value using the specified function.

        :param value:
        :param function:
        :type function: callable
        :return:
        """
        if value is not None:
            try:
                return function(value)
            except ValueError:
                cls._raise_bad_request_error('Invalid value {value!r}'.format(value=value))

    @classmethod
    def _parse_boolean(cls, value):
        """Parse value using the specified function.

        :param value:
        :return:
        """
        if isinstance(value, text_type):
            return value.lower() == 'true'

        return cls._parse(value, bool)

    @classmethod
    def _parse_date(cls, value, fmt='%Y-%m-%d'):
        """Parse a date value using the specified format.

        :param value:
        :param fmt:
        :return:
        """
        return cls._parse(value, lambda d: datetime.strptime(d, fmt))


def json_default_encoder(o):
    """Convert properties to string."""
    if isinstance(o, Language):
        return getattr(o, 'name')

    if isinstance(o, set):
        return list(o)

    if isinstance(o, date):
        return o.isoformat()

    return text_type(o)


def iter_nested_items(data, prefix=''):
    """Iterate through the dictionary.

    Nested keys are separated with dots.
    """
    for key, value in viewitems(data):
        p = prefix + key
        if isinstance(value, collections_abc.Mapping):
            for inner_key, inner_value in iter_nested_items(value, prefix=p + '.'):
                yield inner_key, inner_value
        else:
            yield p, value


def set_nested_value(data, key, value):
    """Set nested value to the dictionary."""
    keys = key.split('.')
    for k in keys[:-1]:
        data = data.setdefault(k, {})

    data[keys[-1]] = value


class PatchField(object):
    """Represent a field to be patched."""

    def __init__(self, target, attr, attr_type, validator=None, converter=None,
                 default_value=None, setter=None, post_processor=None):
        """Constructor."""
        if not hasattr(target, attr):
            raise ValueError('{0!r} has no attribute {1}'.format(target, attr))

        self.target = target
        self.attr = attr
        self.attr_type = attr_type
        self.validator = validator or (lambda v: isinstance(v, self.attr_type))
        self.converter = converter or (lambda v: v)
        self.default_value = default_value
        self.setter = setter
        self.post_processor = post_processor

    def patch(self, target, value):
        """Patch the field with the specified value."""
        valid = self.validator(value)

        if not valid and self.default_value is not None:
            value = self.default_value
            valid = True

        if valid:
            try:
                if self.setter:
                    self.setter(target, self.attr, self.converter(value))
                else:
                    setattr(target, self.attr, self.converter(value))
            except AttributeError:
                log.warning(
                    'Error trying to change attribute {attr} on target {target!r}'
                    ' are you allowed to change this attribute?',
                    {'attr': self.attr, 'target': target}
                )
                return False

            if self.post_processor:
                self.post_processor(value)
            return True


class StringField(PatchField):
    """Patch string fields."""

    def __init__(self, target, attr, validator=None, converter=None, default_value=None,
                 setter=None, post_processor=None):
        """Constructor."""
        super(StringField, self).__init__(target, attr, string_types, validator=validator, converter=converter,
                                          default_value=default_value, setter=setter, post_processor=post_processor)


class IntegerField(PatchField):
    """Patch integer fields."""

    def __init__(self, target, attr, validator=None, converter=None, default_value=None,
                 setter=None, post_processor=None):
        """Constructor."""
        super(IntegerField, self).__init__(target, attr, int, validator=validator, converter=converter,
                                           default_value=default_value, setter=setter, post_processor=post_processor)


class FloatField(PatchField):
    """Patch float fields."""

    def __init__(self, target, attr, validator=None, converter=None, default_value=None,
                 setter=None, post_processor=None):
        """Constructor."""
        super(FloatField, self).__init__(target, attr, (int, float), validator=validator, converter=converter,
                                         default_value=default_value, setter=setter, post_processor=post_processor)


class ListField(PatchField):
    """Patch list fields."""

    def __init__(self, target, attr, validator=None, converter=None, default_value=None,
                 setter=None, post_processor=None):
        """Constructor."""
        super(ListField, self).__init__(target, attr, list, validator=validator, converter=converter,
                                        default_value=default_value, setter=setter, post_processor=post_processor)


class BooleanField(PatchField):
    """Patch boolean fields."""

    def __init__(self, target, attr, validator=None, converter=int, default_value=None,
                 setter=None, post_processor=None):
        """Constructor."""
        super(BooleanField, self).__init__(target, attr, bool, validator=validator, converter=converter,
                                           default_value=default_value, setter=setter, post_processor=post_processor)


class EnumField(PatchField):
    """Patch enumeration fields."""

    def __init__(self, target, attr, enums, attr_type=text_type, converter=None,
                 default_value=None, setter=None, post_processor=None):
        """Constructor."""
        super(EnumField, self).__init__(target, attr, attr_type, validator=lambda v: v in enums,
                                        converter=converter, default_value=default_value,
                                        setter=setter, post_processor=post_processor)


# @TODO: Make this field more dynamic (a dict patch field)
class MetadataStructureField(PatchField):
    """Process the metadata structure."""

    def __init__(self, target, attr):
        """Constructor."""
        super(MetadataStructureField, self).__init__(target, attr, dict, validator=None, converter=None,
                                                     default_value=None, setter=None, post_processor=None)

    def patch(self, target, value):
        """Patch the field with the specified value."""
        patches = {
            'kodi': ListField(app, 'METADATA_KODI'),
            'kodi_12plus': ListField(app, 'METADATA_KODI_12PLUS'),
            'mede8er': ListField(app, 'METADATA_MEDE8ER'),
            'mediabrowser': ListField(app, 'METADATA_MEDIABROWSER'),
            'sony_ps3': ListField(app, 'METADATA_PS3'),
            'tivo': ListField(app, 'METADATA_TIVO'),
            'wdtv': ListField(app, 'METADATA_WDTV'),
            'plex': ListField(app, 'METADATA_PLEX'),
        }

        map_values = OrderedDict([
            ('showMetadata', 'show_metadata'),
            ('episodeMetadata', 'episode_metadata'),
            ('fanart', 'fanart'),
            ('poster', 'poster'),
            ('banner', 'banner'),
            ('episodeThumbnails', 'episode_thumbnails'),
            ('seasonPosters', 'season_posters'),
            ('seasonBanners', 'season_banners'),
            ('seasonAllPoster', 'season_all_poster'),
            ('seasonAllBanner', 'season_all_banner'),
            ('overwriteNfo', 'overwrite_nfo'),
        ])

        try:
            for name, new_provider_config in viewitems(value):
                new_values = {}
                for k, v in viewitems(new_provider_config):
                    key = map_values.get(k)
                    if key:
                        # The order comes from map_values
                        index = list(map_values).index(k)
                        new_values[index] = int(v)
                    setattr(target.metadata_provider_dict[new_provider_config['name']], key or k, v)

                patch_field = patches.get(name)
                if patch_field:
                    sorted_values = [v for k, v in sorted(iteritems(new_values))]
                    patch_field.patch(app, sorted_values)
        except Exception as error:
            log.warning('Error trying to change attribute app.metadata_provider_dict: {0!r}', error)
            return False

        return True
