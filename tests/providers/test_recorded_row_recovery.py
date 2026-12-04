# coding=utf-8
"""Corrupt one recorded row and retain all subsequent valid releases."""
from copy import deepcopy
from importlib import import_module
from pathlib import Path

from bs4 import BeautifulSoup

import pytest

from tests.providers.test_recorded_seed_filters import wire_data

import yaml


@pytest.mark.parametrize('name,selector', [('btdb', 'li.search-ret-item'), ('shanaproject', 'div.release_block')])
@pytest.mark.parametrize('damage', ['missing-title', 'missing-layout', 'missing-size'])
def test_bad_recorded_row_does_not_hide_other_releases(name, selector, damage):
    provider = type(import_module('medusa.providers.torrent.html.' + name).provider)()
    path = Path(__file__).parent / 'torrent' / name / (name + '_backlog.yaml')
    recording = yaml.load(path.read_text(), Loader=yaml.Loader)
    body = next(wire_data(name, i['response']['body']['string']) for i in recording['interactions']
                if i['response']['status']['code'] == 200)
    soup = BeautifulSoup(body, 'html.parser')
    rows = soup.select(selector)
    first = rows[1] if name == 'shanaproject' else rows[0]
    baseline = provider.parse(str(soup), 'Episode')
    assert baseline
    damaged = deepcopy(first)
    if name == 'btdb':
        if damage == 'missing-title':
            damaged.h2.a['title'] = ''
        elif damage == 'missing-layout':
            damaged.h2.decompose()
        else:
            # Swarm counts use fixed positions; a truncated row must be skipped.
            damaged.find('div').find_all('span')[3].decompose()
    else:
        if damage == 'missing-title':
            damaged.find_all('div', class_='release_row')[1].find('div', class_='release_text_contents').clear()
        elif damage == 'missing-layout':
            damaged.find('div', class_='release_row_first').decompose()
        else:
            damaged.find('div', class_='release_size').string = 'unknown'
    first.insert_before(damaged)
    results = provider.parse(str(soup), 'Episode')
    if name == 'shanaproject' and damage == 'missing-size':
        assert results[0]['title'] == baseline[0]['title']
        assert results[0]['size'] == -1
        results = results[1:]
    assert [r['title'] for r in results] == [r['title'] for r in baseline]
    assert [r['link'] for r in results] == [r['link'] for r in baseline]
