#!/usr/bin/env python3
"""Cache varied TVmaze medium posters for marked, isolated synthetic benchmark shows.

Run after creating the benchmark: .venv/bin/python scripts/benchmark_artwork.py
Only synthetic 900000001..900001000 poster JPEGs and the attribution manifest
are written. Existing placeholder posters can be restored from Medusa's bundled
poster-dark.jpg; banners, real-show artwork, databases and processes are untouched.
Reruns verify manifest checksums and reuse completed downloads.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
FIRST_ID = 900000001
MAX_COUNT = 1000
MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_TOTAL_BYTES = 128 * 1024 * 1024


def fetch(url, limit):
    """Bound responses and retry transient failures, including TVmaze rate limiting."""
    parsed = urlparse(url)
    if parsed.scheme != 'https' or parsed.hostname not in ('api.tvmaze.com', 'static.tvmaze.com'):
        raise ValueError('Only official TVmaze HTTPS API/image hosts are allowed')
    for attempt in range(4):
        try:
            request = Request(url, headers={'User-Agent': 'Medusa-Isolated-Artwork-Benchmark/1.0'})
            with urlopen(request, timeout=30) as response:
                data = response.read(limit + 1)
            if len(data) > limit:
                raise ValueError(f'Response exceeds {limit} byte limit: {url}')
            return data
        except (HTTPError, URLError, TimeoutError) as error:
            if isinstance(error, HTTPError) and error.code not in (429, 500, 502, 503, 504):
                raise
            if attempt == 3:
                raise
            delay = 2 ** (attempt + 1)
            if isinstance(error, HTTPError):
                retry_after = error.headers.get('Retry-After', '')
                if retry_after.isdigit():
                    delay = min(60, max(delay, int(retry_after)))
            time.sleep(delay)
    raise RuntimeError('Unreachable retry state')


def isolated_cache(directory):
    """Require the seeder's marker and restrict all writes to the synthetic TVDB cache."""
    directory = directory.resolve()
    if directory == ROOT or ROOT in directory.parents:
        raise ValueError('Benchmark downloads must remain outside the repository')
    marker = json.loads((directory / '.medusa-ui-benchmark.json').read_text())
    if not (marker.get('syntheticBenchmarkOnly') or marker.get('isolatedBenchmarkOnly')) or marker.get('repository') != str(ROOT):
        raise ValueError('Directory is not an isolated benchmark for this checkout')
    cache = directory / 'cache' / 'images' / 'tvdb'
    cache.mkdir(parents=True, exist_ok=True)
    if cache.resolve() != cache:
        raise ValueError('Benchmark artwork cache must not contain symlinks')
    return directory, cache


def select_posters(count):
    """Use at most one show-index API request per second and distinct poster URLs."""
    selected, seen = [], set()
    for page in range(20):
        started = time.monotonic()
        url = f'https://api.tvmaze.com/shows?page={page}'
        for show in json.loads(fetch(url, 5 * 1024 * 1024)):
            poster = (show.get('image') or {}).get('medium')
            if not poster or poster in seen:
                continue
            seen.add(poster)
            selected.append({
                'syntheticTvdbId': FIRST_ID + len(selected),
                'sourceTvmazeId': show['id'], 'sourceShowTitle': show['name'],
                'sourceShowUrl': show['url'], 'artworkUrl': poster,
                'indexPageUrl': url,
            })
            if len(selected) == count:
                return selected
        time.sleep(max(0, 1 - (time.monotonic() - started)))
    raise ValueError('Not enough distinct posters in the bounded show-index scan')


def jpeg_dimensions(data, max_dimension=1024):
    """Inspect JPEG headers only; never decode, generate or modify the artwork."""
    if not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9'):
        raise ValueError('Expected complete JPEG source bytes; refusing conversion')
    offset = 2
    while offset + 4 < len(data):
        if data[offset] != 0xff:
            raise ValueError('Invalid JPEG marker')
        while data[offset] == 0xff:
            offset += 1
        marker = data[offset]
        offset += 1
        size = int.from_bytes(data[offset:offset + 2], 'big')
        if size < 2:
            raise ValueError('Invalid JPEG segment size')
        if marker in (0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7, 0xc9, 0xca, 0xcb, 0xcd, 0xce, 0xcf):
            height = int.from_bytes(data[offset + 3:offset + 5], 'big')
            width = int.from_bytes(data[offset + 5:offset + 7], 'big')
            if not 1 <= width <= max_dimension or not 1 <= height <= max_dimension:
                raise ValueError(f'Image dimensions exceed the permitted {max_dimension} px')
            return width, height
        offset += size
    raise ValueError('JPEG has no dimensions header')


def write_manifest(path, manifest):
    """Atomically publish a resumable manifest."""
    temporary = path.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(manifest, indent=2) + '\n')
    temporary.replace(path)


def main():
    """Download original medium-image bytes without resizing or editing them."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', type=Path, default=Path('/tmp/medusa-benchmark-1000'))
    parser.add_argument('--count', type=int, default=MAX_COUNT)
    options = parser.parse_args()
    if not 1 <= options.count <= MAX_COUNT:
        parser.error('Count must be between 1 and 1000; synthetic IDs are fixed')
    directory, cache = isolated_cache(options.data_dir)
    manifest_path = directory / 'artwork-manifest.json'
    previous = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    selected = previous.get('entries', [])
    if len(selected) != options.count:
        selected = select_posters(options.count)
    for index, entry in enumerate(selected):
        if entry['syntheticTvdbId'] != FIRST_ID + index:
            raise ValueError('Manifest contains IDs outside the permitted synthetic sequence')
    manifest = {
        'version': 1, 'workload': 'TVmaze medium poster thumbnails, unmodified source bytes',
        'source': 'https://www.tvmaze.com', 'documentation': 'https://www.tvmaze.com/api',
        'apiDataLicense': 'CC BY-SA: https://creativecommons.org/licenses/by-sa/4.0/',
        'note': 'Artwork is assigned to synthetic benchmark IDs, not matching show metadata.',
        'startedAt': datetime.now(timezone.utc).isoformat(), 'complete': False,
        'imageConcurrency': 4, 'apiRequestsPerSecond': 1, 'entries': selected,
    }
    write_manifest(manifest_path, manifest)
    lock = threading.Lock()
    total = 0

    def download(entry):
        nonlocal total
        target = cache / f'{entry["syntheticTvdbId"]}.poster.jpg'
        if target.resolve().parent != cache or target.is_symlink():
            raise ValueError('Synthetic poster target escapes its cache directory')
        cached = target.read_bytes() if target.exists() and entry.get('sha256') else None
        reused = cached is not None and hashlib.sha256(cached).hexdigest() == entry['sha256']
        if reused:
            data = cached
        else:
            data = fetch(entry['artworkUrl'], MAX_IMAGE_BYTES)
        width, height = jpeg_dimensions(data)
        with lock:
            if total + len(data) > MAX_TOTAL_BYTES:
                raise ValueError('Artwork exceeds the 128 MiB total download budget')
            total += len(data)
        if not reused:
            temporary = target.with_suffix('.jpg.tmp')
            temporary.write_bytes(data)
            temporary.replace(target)
        return {**entry, 'file': str(target.relative_to(directory)), 'bytes': len(data),
                'width': width, 'height': height, 'sha256': hashlib.sha256(data).hexdigest()}

    failures = []
    succeeded = set()
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(download, entry): index for index, entry in enumerate(selected)}
        for completed, future in enumerate(as_completed(futures), 1):
            index = futures[future]
            try:
                selected[index] = future.result()
                succeeded.add(index)
            except Exception as error:
                failures.append({'syntheticTvdbId': FIRST_ID + index, 'error': str(error)})
            if completed % 50 == 0:
                write_manifest(manifest_path, manifest)
                print(f'{completed}/{options.count} processed; {len(failures)} failures', flush=True)
    manifest['failures'] = failures
    manifest['complete'] = not failures
    manifest['finishedAt'] = datetime.now(timezone.utc).isoformat()
    completed_entries = [entry for index, entry in enumerate(selected) if index in succeeded]
    sizes = [entry['bytes'] for entry in completed_entries]
    manifest['summary'] = {'count': len(sizes), 'totalBytes': sum(sizes),
                           'minBytes': min(sizes, default=0), 'maxBytes': max(sizes, default=0),
                           'uniqueImageHashes': len({entry['sha256'] for entry in completed_entries})}
    write_manifest(manifest_path, manifest)
    print(json.dumps(manifest['summary']), flush=True)
    if failures:
        raise SystemExit(f'{len(failures)} posters failed; see {manifest_path} and rerun to retry')


if __name__ == '__main__':
    main()
