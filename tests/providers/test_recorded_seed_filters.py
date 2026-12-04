# coding=utf-8
"""Seed filters exercised against recorded tracker responses, without network I/O."""
import gzip
import json
from importlib import import_module
from pathlib import Path

import feedparser

import pytest

import yaml


# ShanaProject reports placeholder swarm counts, so it cannot enforce this filter.
PROVIDERS = {
    'anidex': 'html', 'btdb': 'html', 'limetorrents': 'html',
    'thepiratebay': 'html', 'tokyotoshokan': 'html', 'zooqle': 'html',
    'nyaa': 'rss', 'rarbg': 'json', 'torrentz2': 'xml',
}


def wire_data(name, body):
    if isinstance(body, bytes):
        if body.startswith(b'\x1f\x8b'):
            body = gzip.decompress(body)
        body = body.decode('utf-8')
    if name == 'rarbg':
        return json.loads(body)
    if name == 'nyaa':
        return feedparser.parse(body)['entries']
    return body


@pytest.mark.parametrize('name', PROVIDERS)
def test_minimum_seeders_filters_recorded_releases_at_the_boundary(name):
    module = import_module('medusa.providers.torrent.' + PROVIDERS[name] + '.' + name)
    provider = type(module.provider)()
    provider.minseed = 0
    path = Path(__file__).parent / 'torrent' / name / (name + '_daily.yaml')
    # These checked-in legacy VCR recordings contain Python-specific YAML tags.
    recording = yaml.load(path.read_text(), Loader=yaml.Loader)
    body = None
    baseline = []
    for interaction in recording['interactions']:
        if interaction['response']['status']['code'] != 200:
            continue
        candidate = interaction['response']['body']['string']
        rows = provider.parse(wire_data(name, candidate), 'RSS')
        if rows:
            body, baseline = candidate, rows
            break
    assert baseline, 'The recorded response must produce real releases before checking its filter'
    threshold = max(int(row['seeders']) for row in baseline)
    provider.minseed = threshold
    at_boundary = provider.parse(wire_data(name, body), 'RSS')
    assert len(at_boundary) == sum(int(row['seeders']) >= threshold for row in baseline)
    assert all(int(row['seeders']) >= threshold for row in at_boundary)
    provider.minseed = threshold + 1
    assert provider.parse(wire_data(name, body), 'RSS') == []
