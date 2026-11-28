#!/usr/bin/env python3
"""Enrich missing isolated benchmark banners from ID-verified public TheTVDB galleries.

No application jobs, credentials or episode media are used. Existing banners are
never overwritten. Website and artwork hosts each receive at most one request
per second, including redirects/retries. Completed lookups and source evidence
are cached outside Git for safe resume.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

from benchmark_artwork import jpeg_dimensions, write_manifest

from benchmark_catalogue import isolated_directory

ALLOWED_HOSTS = {'www.thetvdb.com', 'thetvdb.com', 'artworks.thetvdb.com'}
MAX_IMAGE_BYTES = 2 * 1024 * 1024


def checked_url(url):
    """Permit only public HTTPS TVDB website/artwork requests, without credentials."""
    parsed = urlparse(url)
    if parsed.scheme != 'https' or parsed.hostname not in ALLOWED_HOSTS or parsed.username or parsed.password:
        raise ValueError('Only public HTTPS TheTVDB website/artwork URLs are allowed')
    if parsed.query or parsed.fragment or parsed.port not in (None, 443):
        raise ValueError('Unexpected URL parameters/port in public artwork request')
    return url


class GalleryParser(HTMLParser):
    """Extract page identity and only links explicitly labeled series banners."""

    def __init__(self):
        """Keep text and actual gallery links; never derive an artwork URL."""
        super().__init__()
        self.words = []
        self.banners = []

    def handle_data(self, data):
        """Collect identity text from the public page."""
        self.words.append(data.strip())

    def handle_starttag(self, tag, attrs):
        """Accept source-provided gallery anchors, not posters or related shows."""
        attrs = dict(attrs)
        if tag != 'a' or 'artwork_banners' not in attrs.get('rel', '').split():
            return
        url = checked_url(attrs.get('href', ''))
        parsed = urlparse(url)
        if parsed.hostname != 'artworks.thetvdb.com' or not parsed.path.startswith('/banners/'):
            raise ValueError('Series banner link does not point to TVDB artwork')
        if url not in self.banners:
            self.banners.append(url)


def verified_banners(document, tvdb_id):
    """Reject wrong series pages before considering even correctly shaped images."""
    parser = GalleryParser()
    parser.feed(document)
    identity = re.search(r'TheTVDB\.com Series ID\s+(\d+)', ' '.join(parser.words))
    if not identity or int(identity.group(1)) != tvdb_id:
        raise ValueError('Public page identity does not match the external TVDB ID')
    return parser.banners


class RateLimiter:
    """Share conservative host limits across bounded workers, redirects and retries."""

    def __init__(self):
        """Maintain separate website and CDN clocks."""
        self.lock = threading.Lock()
        self.last = {}

    def wait(self, url):
        """Reserve one request start per second for the destination host."""
        host = urlparse(checked_url(url)).hostname
        key = 'website' if host != 'artworks.thetvdb.com' else 'artwork'
        with self.lock:
            now = time.monotonic()
            scheduled = max(now, self.last.get(key, 0) + 1)
            self.last[key] = scheduled
        time.sleep(max(0, scheduled - time.monotonic()))


class LimitedHTTPSHandler(HTTPSHandler):
    """Throttle every actual HTTPS request, including automatic redirects."""

    def __init__(self, limiter):
        """Use the shared per-host limiter."""
        super().__init__()
        self.limiter = limiter

    def https_open(self, request):
        """Validate and throttle before connecting."""
        self.limiter.wait(request.full_url)
        return super().https_open(request)


class SafeRedirectHandler(HTTPRedirectHandler):
    """Prevent redirects from leaving the public source provider."""

    def redirect_request(self, request, response, code, message, headers, new_url):
        """Validate destinations before urllib follows them."""
        checked_url(new_url)
        return super().redirect_request(request, response, code, message, headers, new_url)


def retry_delay(header, attempt):
    """Honor numeric/date Retry-After values without retrying before the server permits."""
    minimum = 2 ** (attempt + 1)
    if header.isdigit():
        return max(minimum, int(header))
    try:
        requested = (parsedate_to_datetime(header) - datetime.now(timezone.utc)).total_seconds()
        return max(minimum, requested)
    except (ValueError, TypeError, OverflowError):
        return minimum


def fetch(url, limit, limiter):
    """Bound downloads and honor transient-error/rate-limit retry delays."""
    opener = build_opener(LimitedHTTPSHandler(limiter), SafeRedirectHandler())
    for attempt in range(4):
        try:
            request = Request(checked_url(url), headers={'User-Agent': 'Medusa-Isolated-Banner-Audit/1.0'})
            with opener.open(request, timeout=20) as response:
                data = response.read(limit + 1)
                resolved = checked_url(response.url)
            if len(data) > limit:
                raise ValueError('Source response exceeds the permitted byte limit')
            return data, resolved
        except (HTTPError, URLError, TimeoutError) as error:
            if isinstance(error, HTTPError) and error.code not in (429, 500, 502, 503, 504):
                raise
            if attempt == 3:
                raise
            retry = error.headers.get('Retry-After', '') if isinstance(error, HTTPError) else ''
            time.sleep(retry_delay(retry, attempt))
    raise RuntimeError('Unreachable retry state')


def recorded_missing_page(identity, previous, page):
    """Reuse a recorded lookup 404 rather than repeatedly requesting a nonexistent page."""
    if previous.get('tvmazeId') != identity['tvmazeId'] or previous.get('error') != 'HTTP Error 404: Not Found':
        return None
    if previous.get('tvdbId') not in (None, identity['tvdbId']):
        return None
    return {**identity, 'sourcePage': page, 'banners': [], 'status': 'no-series-page', 'httpStatus': 404,
            'evidence': 'Previously recorded lookup 404 in banner-enrichment-report.json'}


def gallery_evidence(result, page, limiter):
    """Distinguish absent source pages from retriable network/provider failures."""
    checked_at = datetime.now(timezone.utc).isoformat()
    try:
        content, resolved = fetch(page, 3 * 1024 * 1024, limiter)
    except HTTPError as error:
        if error.code != 404:
            raise
        return {**result, 'sourcePage': page, 'banners': [], 'checkedAt': checked_at,
                'status': 'no-series-page', 'httpStatus': 404}
    banners = verified_banners(content.decode('utf-8'), result['tvdbId'])
    return {**result, 'sourcePage': resolved, 'banners': banners, 'checkedAt': checked_at,
            'status': 'gallery' if banners else 'no-banner'}


def banner_dimensions(content):
    """Accept genuine, unmodified JPEG banners with a plausible wide aspect ratio."""
    width, height = jpeg_dimensions(content, max_dimension=4096)
    if not (300 <= width <= 4096 and 40 <= height <= 1024 and 4 <= width / height <= 8):
        raise ValueError('Artwork is not a wide series banner; refusing a poster/background substitution')
    return width, height


def main():
    """Fill only missing real-show banners and atomically record provenance for every addition."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', type=Path, default=Path('/tmp/medusa-benchmark-real-1000'))
    parser.add_argument('--retry-missing', action='store_true', help='Repeat previously completed no-banner lookups')
    options = parser.parse_args()
    directory = isolated_directory(options.data_dir)
    catalogue_path = directory / 'catalogue.json'
    catalogue = json.loads(catalogue_path.read_text())
    if not catalogue.get('complete') or not 1 <= catalogue['shows'] <= 1000:
        parser.error('Requires a complete isolated real catalogue of at most 1000 shows')
    cache = directory / 'banner-enrichment'
    cache.mkdir(exist_ok=True)
    images = directory / 'cache' / 'images' / 'tvmaze'
    if images.resolve() != images or cache.resolve() != cache:
        parser.error('Artwork/evidence directories must not be symlinks')
    with (directory / '.banner-enrichment.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        jobs = []
        existing = 0
        sources = {}
        seen = set()
        if len(catalogue['entries']) != catalogue['shows']:
            raise ValueError('Catalogue count mismatch')
        for entry in catalogue['entries']:
            identifier = entry['tvmazeId']
            if type(identifier) is not int or identifier <= 0 or identifier in seen:
                raise ValueError('Catalogue identities must be unique positive integers')
            seen.add(identifier)
            path = (directory / entry['file']).resolve()
            if directory not in path.parents:
                raise ValueError('Catalogue record path escapes isolated directory')
            record = json.loads(path.read_text())
            if record['show']['id'] != entry['tvmazeId'] or record['sourceTvmazeId'] != entry['tvmazeId']:
                raise ValueError('Catalogue record identity mismatch')
            if 'banner' in record['artwork']:
                existing += 1
                provider = record['artwork']['banner'].get('provider', 'TVmaze')
                sources[provider] = sources.get(provider, 0) + 1
            else:
                # Episode payloads are irrelevant to artwork and need not stay resident.
                jobs.append((path, {'show': record['show']}))
        priority = {978: 0, 167: 1, 963: 2}
        jobs.sort(key=lambda job: priority.get(job[1]['show']['id'], 3))
        limiter = RateLimiter()
        # Prior audit provides canonical public page URLs only; each page is reverified.
        audit_path = directory / 'banner-provider-audit.json'
        audit = json.loads(audit_path.read_text()) if audit_path.exists() else []
        known_pages = {item['tvdbId']: item['sourcePage'] for item in audit}
        report_path = directory / 'banner-enrichment-report.json'
        previous = json.loads(report_path.read_text()) if report_path.exists() else {}
        previous_results = {item['tvmazeId']: item for item in previous.get('results', [])}
        report = {'version': 1, 'startedAt': datetime.now(timezone.utc).isoformat(),
                  'originalBanners': existing, 'missingAtStart': len(jobs), 'source': 'TheTVDB',
                  'requestsPerSecondPerHost': 1, 'complete': False, 'results': []}

        def enrich(job):
            path, record = job
            identifier = record['show']['id']
            tvdb_id = record['show'].get('externals', {}).get('thetvdb')
            evidence_path = cache / f'tvmaze-{identifier}.json'
            result = {'tvmazeId': identifier, 'tvdbId': tvdb_id, 'title': record['show']['name']}
            if not isinstance(tvdb_id, int) or tvdb_id <= 0:
                return {**result, 'status': 'no-external-id'}
            evidence = json.loads(evidence_path.read_text()) if evidence_path.exists() else None
            page = known_pages.get(tvdb_id, f'https://www.thetvdb.com/dereferrer/series/{tvdb_id}')
            if evidence is None and not options.retry_missing:
                evidence = recorded_missing_page(result, previous_results.get(identifier, {}), page)
                if evidence:
                    write_manifest(evidence_path, evidence)
            if evidence and evidence.get('tvdbId') != tvdb_id:
                raise ValueError('Cached gallery identity mismatch')
            if evidence and evidence.get('status') in ('no-banner', 'no-series-page') and not options.retry_missing:
                return evidence
            if not evidence or options.retry_missing or 'banners' not in evidence:
                evidence = gallery_evidence(result, page, limiter)
                write_manifest(evidence_path, evidence)
            if not evidence['banners']:
                return evidence
            failures = []
            for url in evidence['banners'][:3]:
                try:
                    content, resolved = fetch(url, MAX_IMAGE_BYTES, limiter)
                    width, height = banner_dimensions(content)
                    asset = {'type': 'banner', 'provider': 'TheTVDB', 'externalTvdbId': tvdb_id,
                             'file': f'cache/images/tvmaze/{identifier}.banner.jpg', 'sourceUrl': resolved,
                             'sourcePage': evidence['sourcePage'], 'width': width, 'height': height,
                             'sha256': hashlib.sha256(content).hexdigest(),
                             'fetchedAt': datetime.now(timezone.utc).isoformat(),
                             'rights': 'Source artwork rights apply; https://thetvdb.com/terms-of-service'}
                    target = directory / asset['file']
                    if target.is_symlink():
                        raise ValueError('Refusing to replace symlinked artwork')
                    if target.exists():
                        # An interrupted run may have published the exact verified image already.
                        if hashlib.sha256(target.read_bytes()).hexdigest() != asset['sha256']:
                            raise ValueError('Refusing to overwrite existing artwork')
                    else:
                        temporary = target.with_suffix('.jpg.tmp')
                        temporary.write_bytes(content)
                        temporary.replace(target)
                    fresh = json.loads(path.read_text())
                    if 'banner' not in fresh['artwork']:
                        fresh['artwork']['banner'] = asset
                        write_manifest(path, fresh)
                    result = {**evidence, 'status': 'added', 'sourceUrl': resolved, 'width': width, 'height': height}
                    write_manifest(evidence_path, result)
                    return result
                except (OSError, ValueError) as error:
                    failures.append(str(error))
            return {**evidence, 'status': 'failed', 'errors': failures}

        added = missing = failed = 0
        with ThreadPoolExecutor(max_workers=2) as pool:
            pending = {pool.submit(enrich, job): job[1]['show'] for job in jobs}
            for completed, future in enumerate(as_completed(pending), 1):
                try:
                    result = future.result()
                except Exception as error:
                    show = pending[future]
                    result = {'tvmazeId': show['id'], 'tvdbId': show.get('externals', {}).get('thetvdb'),
                              'title': show['name'], 'status': 'failed', 'error': str(error)}
                report['results'].append(result)
                added += result['status'] == 'added'
                missing += result['status'] in ('no-banner', 'no-external-id', 'no-series-page')
                failed += result['status'] == 'failed'
                if completed <= 3 or completed % 20 == 0:
                    report.update(processed=completed, added=added, noBanner=missing, failed=failed)
                    write_manifest(directory / 'banner-enrichment-report.json', report)
                    print(f'{completed}/{len(jobs)} checked; {added} added; {missing} unavailable; {failed} failed', flush=True)
        sources['TheTVDB'] = sources.get('TheTVDB', 0) + added
        report.update(complete=True, processed=len(jobs), added=added, noBanner=missing, failed=failed,
                      bannerSources=sources, totalBanners=existing + added,
                      finishedAt=datetime.now(timezone.utc).isoformat())
        write_manifest(directory / 'banner-enrichment-report.json', report)
        catalogue['banners'] = existing + added
        catalogue['bannerEnrichment'] = {'provider': 'TheTVDB', 'added': sources['TheTVDB'], 'totalBanners': existing + added,
                                         'report': 'banner-enrichment-report.json', 'finishedAt': report['finishedAt']}
        write_manifest(catalogue_path, catalogue)
        runtime_path = directory / 'benchmark-report.json'
        if runtime_path.exists():
            runtime = json.loads(runtime_path.read_text())
            if runtime.get('dataDir') == str(directory):
                runtime['genuineBanners'] = existing + added
                runtime['bannerSources'] = sources
                write_manifest(runtime_path, runtime)
        print(json.dumps({key: value for key, value in report.items() if key != 'results'}), flush=True)


if __name__ == '__main__':
    main()
