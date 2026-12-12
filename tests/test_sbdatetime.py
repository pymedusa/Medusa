# coding=utf-8
"""Regression coverage for date formatting with unexpected provider years."""
from __future__ import unicode_literals

import locale
from datetime import datetime

from medusa import app
from medusa.sbdatetime import sbdatetime

import pytest


@pytest.fixture
def date_settings(monkeypatch):
    """Keep formatting deterministic without replacing datetime.strftime."""
    monkeypatch.setattr(app, 'DATE_PRESET', '%Y-%m-%d')
    monkeypatch.setattr(app, 'TIME_PRESET', '%H:%M')
    monkeypatch.setattr(app, 'TIME_PRESET_W_SECONDS', '%H:%M:%S')
    monkeypatch.setattr(sbdatetime, 'has_locale', True)
    previous_locale = locale.setlocale(locale.LC_TIME)
    yield
    locale.setlocale(locale.LC_TIME, previous_locale)


@pytest.mark.parametrize('year', [1799, 1899, 1900, 1922])
@pytest.mark.parametrize('as_instance', [False, True])
def test_format_unexpected_airdate_year(date_settings, year, as_instance):
    """Bad provider metadata must not revive the pre-1900 strftime crash (#5944)."""
    if as_instance:
        value = sbdatetime(year, 12, 31, 23, 45, 6)
        format_date = value.sbfdate
        format_datetime = value.sbfdatetime
        args = ()
    else:
        value = datetime(year, 12, 31, 23, 45, 6)
        format_date = sbdatetime.sbfdate
        format_datetime = sbdatetime.sbfdatetime
        args = (value,)

    assert format_date(*args) == '{0}-12-31'.format(year)
    assert format_datetime(*args) == '{0}-12-31, 23:45'.format(year)
    assert format_date(*args, d_preset='%d/%m/%Y') == '31/12/{0}'.format(year)
    assert format_datetime(*args, d_preset='%d/%m/%Y', show_seconds=True) == (
        '31/12/{0}, 23:45:06'.format(year)
    )
