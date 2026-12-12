#!/usr/bin/env python
# coding=utf-8
#
# This file is part of aDBa.
#
# aDBa is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# aDBa is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with aDBa.  If not, see <http://www.gnu.org/licenses/>.


import hashlib
import logging
import os
import pickle
import sys
import requests
import tempfile
import time
import ttl_cache
import xml.etree.cElementTree as etree


logger = logging.getLogger(__name__)
logger.addHandler(logging.NullHandler())


# http://www.radicand.org/blog/orz/2010/2/21/edonkey2000-hash-in-python/
def get_ED2K(filePath, forceHash=False, cacheLocation=os.path.normpath(sys.path[0] + os.sep + "ED2KCache.pickle")):
    """ Returns the ed2k hash of a given file."""
    if not filePath:
        return None
    md4 = hashlib.new('md4').copy
    ed2k_chunk_size = 9728000
    try:
        get_ED2K.ED2KCache
    except:
        if os.path.isfile(cacheLocation):
            with open(cacheLocation, 'rb') as f:
                get_ED2K.ED2KCache = pickle.load(f)
        else:
            get_ED2K.ED2KCache = {}

    def gen(f):
        while True:
            x = f.read(ed2k_chunk_size)
            if x:
                yield x
            else:
                return

    def md4_hash(data):
        m = md4()
        m.update(data)
        return m

    def writeCacheToDisk():
        try:
            if len(get_ED2K.ED2KCache) != 0:
                with open(cacheLocation, 'wb') as f:
                    pickle.dump(get_ED2K.ED2KCache, f, pickle.HIGHEST_PROTOCOL)
        except:
            logger.error("Error occurred while writing back to disk")
        return

    file_modified_time = os.path.getmtime(filePath)
    file_name = os.path.basename(filePath)
    try:
        cached_file_modified_time = get_ED2K.ED2KCache[file_name][1]
    except:
        # if not existing in cache it will be caught by other test
        cached_file_modified_time = file_modified_time

    if forceHash or file_modified_time > cached_file_modified_time or file_name not in get_ED2K.ED2KCache:
        with open(filePath, 'rb') as f:
            file_size = os.path.getsize(filePath)
            # if file size is small enough the ed2k hash is the same as the md4 hash
            if file_size <= ed2k_chunk_size:
                full_file = f.read()
                new_hash = md4_hash(full_file).hexdigest()
            else:
                a = gen(f)
                hashes = [md4_hash(data).digest() for data in a]
                combinedhash = bytearray()
                for hash in hashes:
                    combinedhash.extend(hash)
                new_hash = md4_hash(combinedhash).hexdigest()
            get_ED2K.ED2KCache[file_name] = (new_hash, file_modified_time)
            writeCacheToDisk()
            return new_hash
    else:
        return get_ED2K.ED2KCache[file_name][0]


def get_file_size(path):
    size = os.path.getsize(path)
    return size


def read_anidb_xml(file_path=None):
    if not file_path:
        file_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "animetitles.xml")
    elif not file_path.endswith("xml"):
        file_path = os.path.join(file_path, "animetitles.xml")
    return read_xml_into_etree(file_path)


def read_tvdb_map_xml(file_path=None):
    if not file_path:
        file_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "anime-list.xml")
    elif not file_path.endswith(".xml"):
        file_path = os.path.join(file_path, "anime-list.xml")
    return read_xml_into_etree(file_path, is_mapping=True)


def _parse_xml(path, expected_root=None):
    root = etree.ElementTree().parse(path)
    if expected_root is not None and root.tag != expected_root:
        raise etree.ParseError("Expected XML root %s, got %s" % (expected_root, root.tag))
    return root


@ttl_cache(180.0)
def read_xml_into_etree(filePath, is_mapping=False):
    if not filePath:
        return None

    expected_root = "anime-list" if is_mapping else "animetitles"
    cached = None
    try:
        cached = _parse_xml(filePath, expected_root)
        mtime = os.path.getmtime(filePath)
        if time.time() <= mtime + 24 * 60 * 60:
            return cached
    except (OSError, etree.ParseError):
        # Missing, truncated, or incorrect XML must be fetched again even if fresh.
        pass

    download = get_anime_list_xml if is_mapping else get_anime_titles_xml
    if download(filePath):
        try:
            return _parse_xml(filePath, expected_root)
        except (OSError, etree.ParseError) as error:
            logger.warning("Could not read refreshed XML cache %s: %s", filePath, error)
    return cached


def _remove_file_failed(file):
    try:
        os.remove(file)
    except OSError:
        logger.warning("Error occurred while trying to remove file %s", file)


def download_file(url, filename, expected_root=None):
    temporary_path = None
    try:
        with requests.get(url, stream=True, verify=False, timeout=30) as response:
            response.raise_for_status()
            # Keep the live cache readable until a complete, valid download is ready.
            with tempfile.NamedTemporaryFile(
                    mode='wb', dir=os.path.dirname(os.path.abspath(filename)),
                    prefix=os.path.basename(filename) + '.', suffix='.tmp', delete=False) as fp:
                temporary_path = fp.name
                for chunk in response.iter_content(chunk_size=1024):
                    if chunk:
                        fp.write(chunk)

        _parse_xml(temporary_path, expected_root)
        os.replace(temporary_path, filename)
        temporary_path = None
    except (requests.exceptions.RequestException, OSError, etree.ParseError) as error:
        logger.warning("Could not refresh XML cache %s: %s", filename, error)
        return False
    finally:
        if temporary_path is not None:
            _remove_file_failed(temporary_path)

    return True


def get_anime_titles_xml(path):
    return download_file("https://raw.githubusercontent.com/ScudLee/anime-lists/master/animetitles.xml", path,
                         expected_root="animetitles")


def get_anime_list_xml(path):
    return download_file("https://raw.githubusercontent.com/ScudLee/anime-lists/master/anime-list.xml", path,
                         expected_root="anime-list")
