# coding=utf-8
"""Regression coverage for RSS files on systems with non-UTF-8 defaults."""

import builtins
import xml.etree.ElementTree as ElementTree

from medusa.clients import rss

import pytest


@pytest.mark.parametrize('text', ['Français & café', '日本語', 'Español', 'plain ASCII'])
def test_unicode_roundtrip(tmp_path, monkeypatch, text):
    """Explicit UTF-8 must preserve metadata even with an ASCII default encoding."""
    real_open = builtins.open

    def ascii_default(path, mode='r', **kwargs):
        kwargs.setdefault('encoding', 'ascii')
        return real_open(path, mode, **kwargs)

    monkeypatch.setattr(rss, 'open', ascii_default, raising=False)
    path = str(tmp_path / 'feed.xml')
    root = rss._make_empty_xml()
    ElementTree.SubElement(root.find('channel'), 'title').text = text
    assert rss._write_xml(root, path)
    assert rss._read_existing_xml(path).find('channel/title').text == text
    assert text.split(' & ')[0] in (tmp_path / 'feed.xml').read_text(encoding='utf-8')


@pytest.mark.parametrize('content', [b'', b' \n\t '])
def test_empty_feed_can_be_rebuilt(tmp_path, content):
    path = tmp_path / 'feed.xml'
    path.write_bytes(content)
    root = rss._read_existing_xml(str(path))
    assert root.tag == 'rss'
    assert root.find('channel') is not None
    assert rss._write_xml(root, str(path))
    assert ElementTree.parse(path).getroot().tag == 'rss'


@pytest.mark.parametrize('content', [b'<rss>broken', b'\xff'])
def test_invalid_feed_is_not_overwritten(tmp_path, content):
    path = tmp_path / 'feed.xml'
    path.write_bytes(content)
    assert rss._read_existing_xml(str(path)) is None
    assert path.read_bytes() == content


def test_read_error_does_not_raise_secondary_exception(tmp_path, monkeypatch):
    path = tmp_path / 'feed.xml'
    path.write_text('<rss/>')

    def denied(*args, **kwargs):
        raise PermissionError('unreadable feed')

    monkeypatch.setattr(rss, 'open', denied, raising=False)
    assert rss._read_existing_xml(str(path)) is None
