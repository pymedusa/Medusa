#!/usr/bin/env python3
"""Fetch an explicitly selected TVmaze fixture before starting the offline benchmark."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


def fetch(url):
    """Download only from TVmaze's HTTPS API/image hosts, with bounded responses."""
    parsed = urlparse(url)
    if parsed.scheme != 'https' or parsed.hostname not in ('api.tvmaze.com', 'static.tvmaze.com'):
        raise ValueError('Only TVmaze HTTPS API and artwork URLs are permitted')
    with urlopen(Request(url, headers={'User-Agent': 'Medusa-Isolated-Benchmark/1.0'}), timeout=30) as response:
        data = response.read(20 * 1024 * 1024 + 1)
    if len(data) > 20 * 1024 * 1024:
        raise ValueError('Fixture response exceeds 20 MiB')
    return data


def episode_numbers(episodes):
    """Keep normal numbering; assign unnumbered TVmaze specials stable season-zero slots."""
    special_ids = sorted(item['id'] for item in episodes if item['number'] is None or item['season'] == 0)
    specials = {identifier: number for number, identifier in enumerate(special_ids, 1)}
    seen = set()
    result = []
    for item in episodes:
        key = (0, specials[item['id']]) if item['id'] in specials else (item['season'], item['number'])
        if key in seen or any(not isinstance(value, int) or value < 0 for value in key):
            raise ValueError('Duplicate or invalid episode numbering')
        seen.add(key)
        result.append(key)
    return result


def load_fixture(path):
    """Validate local fixture identity and artwork before any database changes."""
    path = path.resolve()
    if ROOT == path or ROOT in path.parents:
        raise ValueError('Downloaded fixture data must remain outside the repository')
    fixture = json.loads(path.read_text())
    show = fixture['show']
    expected = fixture['identity']
    if fixture.get('version') != 1 or show['name'] != expected['name']:
        raise ValueError('Fixture show name does not match its requested identity')
    if show['externals']['thetvdb'] != expected['tvdbId'] or not isinstance(expected['tvdbId'], int):
        raise ValueError('Fixture TVDB identity does not match')
    if not isinstance(show['id'], int) or show['id'] <= 0 or expected['tvdbId'] <= 0:
        raise ValueError('Fixture requires positive TVmaze and TVDB identities')
    episodes = fixture['episodes']
    if not episodes or len({item['id'] for item in episodes}) != len(episodes):
        raise ValueError('Fixture episodes must have unique source IDs')
    fixture['episodeNumbers'] = episode_numbers(episodes)
    for kind in ('poster', 'banner'):
        asset = fixture['artwork'][kind]
        local = (path.parent / asset['file']).resolve()
        if local.parent != path.parent or asset['type'] != kind:
            raise ValueError('Artwork must have the correct type and stay beside the fixture')
        if hashlib.sha256(local.read_bytes()).hexdigest() != asset['sha256']:
            raise ValueError('Fixture artwork checksum mismatch')
        fixture['artwork'][kind]['localPath'] = local
    return fixture


def main():
    """Download real metadata and correctly typed poster/banner images outside the checkout."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--name', default='The Simpsons')
    parser.add_argument('--tvdb-id', type=int, default=71663)
    parser.add_argument('--output', type=Path, default=Path('/tmp/medusa-benchmark-1000/fixtures/the-simpsons'))
    options = parser.parse_args()
    output = options.output.resolve()
    if output == ROOT or ROOT in output.parents:
        parser.error('Fixture data/artwork must remain outside the repository')
    output.mkdir(parents=True, exist_ok=True)
    show_url = 'https://api.tvmaze.com/singlesearch/shows?' + urlencode({'q': options.name})
    show = json.loads(fetch(show_url))
    if show['name'] != options.name or show['externals']['thetvdb'] != options.tvdb_id:
        parser.error('Single-search result does not match the requested name and TVDB identity')
    base = f'https://api.tvmaze.com/shows/{show["id"]}'
    episodes_url = base + '/episodes?specials=1'
    images_url = base + '/images'
    episodes = json.loads(fetch(episodes_url))
    images = json.loads(fetch(images_url))
    artwork = {}
    for kind in ('poster', 'banner'):
        candidates = [item for item in images if item['type'] == kind]
        if not candidates:
            parser.error(f'TVmaze has no actual {kind} image for this show')
        selected = next((item for item in candidates if item.get('main')), candidates[0])
        url = selected['resolutions']['original']['url']
        content = fetch(url)
        resolution = selected['resolutions']['original']
        width, height = resolution['width'], resolution['height']
        if kind == 'banner' and width <= height:
            parser.error('TVmaze banner must be landscape')
        if not content.startswith(b'\xff\xd8\xff') or not content.endswith(b'\xff\xd9'):
            parser.error('Expected complete JPEG artwork from TVmaze')
        filename = f'{kind}.jpg'
        (output / filename).write_bytes(content)
        artwork[kind] = {'file': filename, 'type': kind, 'sourceUrl': url,
                         'sha256': hashlib.sha256(content).hexdigest(), 'width': width, 'height': height}
    fixture = {'version': 1, 'identity': {'name': options.name, 'tvdbId': options.tvdb_id},
               'source': {'provider': 'TVmaze', 'showUrl': show['url'], 'apiDocumentation': 'https://www.tvmaze.com/api',
                          'metadataLicense': 'CC BY-SA', 'licenseUrl': 'https://creativecommons.org/licenses/by-sa/4.0/',
                          'fetchedAt': datetime.now(timezone.utc).isoformat(),
                          'endpoints': [show_url, episodes_url, images_url]},
               'show': show, 'episodes': episodes, 'artwork': artwork}
    target = output / 'fixture.json'
    target.write_text(json.dumps(fixture, indent=2) + '\n')
    load_fixture(target)
    print(json.dumps({'fixture': str(target), 'name': show['name'], 'tvmazeId': show['id'],
                      'tvdbId': options.tvdb_id, 'episodes': len(episodes), 'artwork': artwork}, indent=2))


if __name__ == '__main__':
    main()
