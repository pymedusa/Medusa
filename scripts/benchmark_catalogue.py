#!/usr/bin/env python3
"""Build a resumable real-show catalogue matching the isolated artwork manifest."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

from benchmark_artwork import fetch, jpeg_dimensions, write_manifest

from benchmark_fixture import episode_numbers

ROOT = Path(__file__).resolve().parents[1]
MARKER = '.medusa-ui-benchmark.json'


def isolated_directory(directory, create=False):
    """Reject repository, unmarked or foreign directories before any writes."""
    directory = directory.resolve()
    if directory == ROOT or ROOT in directory.parents:
        raise ValueError('Catalogue must stay outside the repository')
    marker = directory / MARKER
    if directory.exists() and any(directory.iterdir()):
        info = json.loads(marker.read_text())
        if info.get('repository') != str(ROOT) or not (info.get('isolatedBenchmarkOnly') or info.get('syntheticBenchmarkOnly')):
            raise ValueError('Not an isolated benchmark for this checkout')
    elif create:
        directory.mkdir(parents=True, exist_ok=True)
        write_manifest(marker, {'isolatedBenchmarkOnly': True, 'repository': str(ROOT)})
    else:
        raise ValueError('Source benchmark directory does not exist')
    return directory


def validate_record(record, directory):
    """Validate native identities, real episode numbering and matching local artwork."""
    show = record['show']
    if not isinstance(show['id'], int) or show['id'] <= 0 or show['id'] != record['sourceTvmazeId']:
        raise ValueError('Catalogue TVmaze identity mismatch')
    if not show['name'] or record['sourceShowTitle'] != show['name']:
        raise ValueError('Catalogue title mismatch')
    episodes = record['episodes']
    if len({item['id'] for item in episodes}) != len(episodes):
        raise ValueError('Duplicate source episode IDs')
    record['episodeNumbers'] = episode_numbers(episodes)
    for kind, asset in record['artwork'].items():
        path = (directory / asset['file']).resolve()
        if kind not in ('poster', 'banner') or asset['type'] != kind or directory not in path.parents:
            raise ValueError('Invalid catalogue artwork type or path')
        if hashlib.sha256(path.read_bytes()).hexdigest() != asset['sha256']:
            raise ValueError('Catalogue artwork checksum mismatch')
        if kind == 'banner' and asset['width'] <= asset['height']:
            raise ValueError('Catalogue banner must be a real landscape image')
        asset['localPath'] = path
    if 'poster' not in record['artwork']:
        raise ValueError('Catalogue show requires matching poster')
    return record


def load_catalogue(path):
    """Load only a complete catalogue with unique real identities and verified files."""
    path = path.resolve()
    directory = isolated_directory(path.parent)
    catalogue = json.loads(path.read_text())
    if catalogue.get('version') != 1 or not catalogue.get('complete'):
        raise ValueError('Catalogue is incomplete')
    records = []
    seen = set()
    for entry in catalogue['entries']:
        record_path = (directory / entry['file']).resolve()
        if directory not in record_path.parents:
            raise ValueError('Catalogue record escapes isolated directory')
        record = validate_record(json.loads(record_path.read_text()), directory)
        identifier = record['show']['id']
        if identifier in seen or identifier != entry['tvmazeId']:
            raise ValueError('Duplicate or mismatched catalogue identity')
        seen.add(identifier)
        records.append(record)
    if not records or len(records) != catalogue['shows']:
        raise ValueError('Catalogue show count mismatch')
    return records


def main():
    """Fetch at most two API calls/second, resume completed records, and copy matching posters."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-dir', type=Path, default=Path('/tmp/medusa-benchmark-1000'))
    parser.add_argument('--data-dir', type=Path, default=Path('/tmp/medusa-benchmark-real-1000'))
    options = parser.parse_args()
    source = isolated_directory(options.source_dir)
    target = isolated_directory(options.data_dir, create=True)
    if source == target:
        parser.error('Stage the real catalogue in a separate benchmark directory')
    manifest = json.loads((source / 'artwork-manifest.json').read_text())
    if not manifest.get('complete'):
        parser.error('Source artwork manifest is incomplete')
    entries = {entry['sourceTvmazeId']: entry for entry in manifest['entries']}
    if len(entries) != len(manifest['entries']) or 83 not in entries:
        parser.error('Expected distinct real show IDs including The Simpsons')
    with (target / '.catalogue.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not (target / 'config.ini').exists():
            shutil.copyfile(source / 'config.ini', target / 'config.ini')
        records = target / 'fixtures'
        records.mkdir(exist_ok=True)
        images = target / 'cache' / 'images' / 'tvmaze'
        images.mkdir(parents=True, exist_ok=True)
        last_request = 0

        def api_json(url):
            nonlocal last_request
            time.sleep(max(0, .5 - (time.monotonic() - last_request)))
            last_request = time.monotonic()
            return json.loads(fetch(url, 20 * 1024 * 1024))

        # Index pages provide a batched, independently checked catalogue of identities.
        metadata = {}
        for page_url in sorted({entry['indexPageUrl'] for entry in entries.values()}):
            page_file = records / ('index-' + page_url.rsplit('=', 1)[1] + '.json')
            if not page_file.exists():
                write_manifest(page_file, api_json(page_url))
            metadata.update({show['id']: show for show in json.loads(page_file.read_text())})
        report = {'version': 1, 'complete': False, 'shows': len(entries), 'entries': [],
                  'source': 'https://www.tvmaze.com', 'apiDocumentation': 'https://www.tvmaze.com/api',
                  'metadataLicense': 'CC BY-SA 4.0 https://creativecommons.org/licenses/by-sa/4.0/',
                  'startedAt': datetime.now(timezone.utc).isoformat(), 'apiRequestsPerSecond': 2}
        episode_count = banner_count = 0
        for completed, (identifier, entry) in enumerate(entries.items(), 1):
            record_path = records / f'tvmaze-{identifier}.json'
            if record_path.exists():
                record = json.loads(record_path.read_text())
                validate_record(record, target)
            else:
                show = metadata[identifier]
                if show['name'] != entry['sourceShowTitle']:
                    raise ValueError(f'Artwork manifest title no longer matches TVmaze ID {identifier}')
                url = f'https://api.tvmaze.com/shows/{identifier}?embed[]=episodeswithspecials&embed[]=images'
                payload = api_json(url)
                if payload['id'] != identifier or payload['name'] != show['name']:
                    raise ValueError('TVmaze response identity changed')
                embedded = payload['_embedded']
                episodes, gallery = embedded['episodeswithspecials'], embedded['images']
                episode_numbers(episodes)
                original = (source / entry['file']).resolve()
                if source not in original.parents or hashlib.sha256(original.read_bytes()).hexdigest() != entry['sha256']:
                    raise ValueError('Source poster path/checksum mismatch')
                poster = images / f'{identifier}.poster.jpg'
                shutil.copyfile(original, poster)
                artwork = {'poster': {'type': 'poster', 'file': str(poster.relative_to(target)),
                                      'sourceUrl': entry['artworkUrl'], 'sha256': entry['sha256'],
                                      'width': entry['width'], 'height': entry['height']}}
                banners = [image for image in gallery if image['type'] == 'banner']
                if banners:
                    image = next((image for image in banners if image.get('main')), banners[0])
                    resolution = image['resolutions'].get('medium') or image['resolutions']['original']
                    content = fetch(resolution['url'], 2 * 1024 * 1024)
                    width, height = jpeg_dimensions(content)
                    if width <= height:
                        raise ValueError('TVmaze banner is not landscape')
                    banner = images / f'{identifier}.banner.jpg'
                    banner.write_bytes(content)
                    artwork['banner'] = {'type': 'banner', 'file': str(banner.relative_to(target)),
                                         'sourceUrl': resolution['url'], 'sha256': hashlib.sha256(content).hexdigest(),
                                         'width': width, 'height': height}
                record = {'sourceTvmazeId': identifier, 'sourceShowTitle': show['name'], 'show': show,
                          'episodes': episodes, 'artwork': artwork, 'sourceUrl': show['url'], 'apiUrl': url,
                          'fetchedAt': datetime.now(timezone.utc).isoformat()}
                write_manifest(record_path, record)
            episode_count += len(record['episodes'])
            banner_count += 'banner' in record['artwork']
            report['entries'].append({'tvmazeId': identifier, 'file': str(record_path.relative_to(target))})
            if completed % 25 == 0:
                report.update(completed=completed, episodes=episode_count, banners=banner_count)
                write_manifest(target / 'catalogue.json', report)
                print(f'{completed}/{len(entries)} real shows; {episode_count} episodes; {banner_count} genuine banners', flush=True)
        report.update(complete=True, completed=len(entries), episodes=episode_count, banners=banner_count,
                      finishedAt=datetime.now(timezone.utc).isoformat())
        write_manifest(target / 'catalogue.json', report)
        print(json.dumps({key: value for key, value in report.items() if key != 'entries'}), flush=True)


if __name__ == '__main__':
    main()
