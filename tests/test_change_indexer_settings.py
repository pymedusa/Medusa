# coding=utf-8
"""Persist user settings when a show changes indexers."""
import sqlite3
import threading
from collections import defaultdict
from types import SimpleNamespace

from medusa import app, black_and_white_list, db, scene_exceptions, search_templates
from medusa.common import SKIPPED
from medusa.indexers.config import INDEXER_TVDBV2, INDEXER_TVMAZE
from medusa.indexers.exceptions import IndexerShowNotFound
from medusa.queues import show_queue
from medusa.tv import series as series_module
from medusa.tv.series import Series

from mock.mock import Mock

import pytest


@pytest.fixture
def migration(monkeypatch, tmp_path):
    """Run the queue with real series and SQLite; isolate indexers and side services."""
    connection = sqlite3.connect(':memory:')
    connection.executescript("""
        CREATE TABLE tv_shows (indexer, indexer_id, show_name, location, network, genre, classification,
            runtime, quality, airs, status, flatten_folders, paused, air_by_date, anime, scene, sports, templates,
            subtitles, notify_list, dvdorder, startyear, lang, imdb_id, last_update_indexer, rls_ignore_words,
            rls_require_words, rls_ignore_exclude, rls_require_exclude, default_ep_status, plot, airdate_offset, show_lists);
        CREATE TABLE blacklist (show_id, indexer_id, keyword);
        CREATE TABLE whitelist (show_id, indexer_id, keyword);
        CREATE TABLE imdb_info (indexer, indexer_id);
        CREATE TABLE tv_episodes (indexer, showid);
        CREATE TABLE xem_refresh (indexer, indexer_id);
        CREATE TABLE scene_numbering (indexer, indexer_id);
        CREATE TABLE scene_exceptions (exception_id INTEGER PRIMARY KEY, indexer, series_id, title,
            season DEFAULT -1, custom DEFAULT 0);
        CREATE TABLE search_templates (search_template_id INTEGER PRIMARY KEY, template, title, indexer,
            series_id, season, enabled DEFAULT 1, `default` DEFAULT 1, season_search DEFAULT 0);
    """)
    database = object.__new__(db.DBConnection)
    database.filename = 'change-indexer-settings'
    database.row_type = 'dict'
    database.connection = connection
    monkeypatch.setitem(db.db_locks, database.filename, threading.Lock())
    for module in (series_module, show_queue, scene_exceptions, search_templates, black_and_white_list):
        monkeypatch.setattr(module, 'db', SimpleNamespace(DBConnection=lambda: database), raising=False)
    monkeypatch.setattr(scene_exceptions, 'exceptions_cache', defaultdict(lambda: defaultdict(set)))
    monkeypatch.setattr(app, 'showList', [])
    monkeypatch.setattr(app, 'CACHE_DIR', str(tmp_path))
    monkeypatch.setattr(app, 'ROOT_DIRS', [])
    monkeypatch.setattr(app, 'USE_TRAKT', False)
    monkeypatch.setattr(app, 'STATUS_DEFAULT', SKIPPED)
    monkeypatch.setattr(app, 'QUALITY_DEFAULT', 1)
    monkeypatch.setattr(app, 'SEASON_FOLDERS_DEFAULT', 1)
    monkeypatch.setattr(app, 'SUBTITLES_DEFAULT', 0)
    monkeypatch.setattr(app, 'show_queue_scheduler', Mock())
    monkeypatch.setattr(app, 'backlog_search_scheduler', Mock())
    monkeypatch.setattr(threading.current_thread(), 'name', threading.current_thread().name)
    monkeypatch.setattr(Series, '_load_from_db', Mock())
    for method in ('load_imdb_info', 'write_metadata', 'update_metadata', 'populate_cache',
                   'flush_episodes', 'sync_trakt', 'add_scene_numbering', 'to_json'):
        monkeypatch.setattr(Series, method, Mock(return_value={}))
    monkeypatch.setattr(show_queue.ws, 'Message', Mock())
    monkeypatch.setattr(show_queue, 'build_name_cache', Mock())
    monkeypatch.setattr(series_module, 'invalidate_local_file_inventory', Mock())
    old = Series(INDEXER_TVDBV2, 123)
    old.name = 'Original title'
    old.location = str(tmp_path)
    old.lang = 'en'
    old.save_to_db()
    app.showList.append(old)
    item = show_queue.QueueItemChangeIndexer(old.identifier.slug, 'tvmaze123')

    def load():
        item.new_show = Series(INDEXER_TVMAZE, 123)
        item.new_show.name = 'Replacement title'
        return Mock()

    monkeypatch.setattr(item, '_load_new_show_from_indexer', load)
    monkeypatch.setattr(Series, 'load_episodes_from_indexer', Mock())
    yield SimpleNamespace(item=item, old=old, db=database)
    connection.close()


def settings_row(job, show):
    return job.db.select('SELECT * FROM tv_shows WHERE indexer = ? AND indexer_id = ?',
                         [show.indexer, show.series_id])[0]


@pytest.mark.parametrize('enabled', [False, True])
def test_advanced_settings_survive_switch(migration, enabled):
    job = migration
    settings = {
        'airdate_offset': -12 if enabled else 0,
        'air_by_date': enabled, 'sports': enabled, 'dvd_order': enabled,
        'templates': enabled, 'release_ignored_exclude': enabled, 'release_required_exclude': enabled,
        'release_required_words': ['WEB', 'Group'], 'release_ignored_words': ['CAM', 'Dubbed'],
        'notify_list': {'email': ['viewer@example.invalid']},
        'season_folders': enabled, 'paused': enabled, 'scene': enabled, 'subtitles': enabled,
    }
    for name, value in settings.items():
        setattr(job.old, name, value)
    job.old.save_to_db()
    before = settings_row(job, job.old)

    job.item.run()

    assert job.item.success is True
    new = job.item.new_show
    assert {name: getattr(new, name) for name in settings} == settings
    after = settings_row(job, new)
    for column in ('airdate_offset', 'air_by_date', 'sports', 'dvdorder', 'templates',
                   'rls_ignore_words', 'rls_require_words', 'rls_ignore_exclude', 'rls_require_exclude',
                   'notify_list', 'flatten_folders', 'paused', 'scene', 'subtitles'):
        assert after[column] == before[column], column
    assert job.db.select('SELECT * FROM tv_shows WHERE indexer = ?', [job.old.indexer]) == []


def seed_search_settings(job):
    job.db.action('INSERT INTO scene_exceptions (indexer, series_id, title, season, custom) VALUES (?, ?, ?, ?, ?)',
                  [job.old.indexer, 123, 'Custom alias', 2, 1])
    job.db.action('INSERT INTO scene_exceptions (indexer, series_id, title, season, custom) VALUES (?, ?, ?, ?, ?)',
                  [job.old.indexer, 123, 'Indexer alias', -1, 0])
    job.old.init_search_templates()
    job.db.action('UPDATE search_templates SET enabled = 0 WHERE title = ?', [job.old.name])
    job.db.action('INSERT INTO search_templates (indexer, series_id, title, template, season, enabled, `default`, season_search) '
                  'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                  [job.old.indexer, 123, 'Custom search', '%SN %S %E', 2, 1, 0, 0])


def test_scene_names_and_search_templates_survive_switch(migration):
    job = migration
    seed_search_settings(job)
    job.old.templates = True
    job.item.run()

    assert job.item.success is True
    new = job.item.new_show
    assert {(alias.title, alias.season, alias.custom) for alias in new.aliases} == {('Custom alias', 2, True)}
    templates = new.search_templates.to_json()
    assert [{k: v for k, v in template.items() if k != 'id'} for template in templates if not template['default']] == [
        {'title': 'Custom search', 'template': '%SN %S %E', 'season': 2,
         'enabled': True, 'default': False, 'seasonSearch': False}
    ]
    assert {template['enabled'] for template in templates if template['title'] == new.name} == {False}
    assert {template['title'] for template in templates} == {'Custom search', 'Custom alias', new.name}
    assert new.search_templates.to_json() == templates
    assert job.db.select('SELECT * FROM search_templates WHERE indexer = ?', [job.old.indexer]) == []
    assert job.db.select('SELECT * FROM scene_exceptions WHERE indexer = ? AND custom = 1', [job.old.indexer]) == []


def test_indexer_failure_keeps_settings_for_retry(migration, monkeypatch):
    job = migration
    seed_search_settings(job)
    job.old.airdate_offset = 8
    job.old.save_to_db()
    load = job.item._load_new_show_from_indexer
    monkeypatch.setattr(job.item, '_load_new_show_from_indexer', Mock(side_effect=IndexerShowNotFound('Unavailable')))
    job.item.run()
    assert job.item.success is False
    assert app.showList == [job.old]
    assert settings_row(job, job.old)['airdate_offset'] == 8
    assert job.old.search_templates.to_json()
    monkeypatch.setattr(job.item, '_load_new_show_from_indexer', load)
    job.item.run()
    assert job.item.success is True
    assert settings_row(job, job.item.new_show)['airdate_offset'] == 8


@pytest.mark.parametrize('same_identity', [False, True])
def test_existing_target_is_not_modified(migration, same_identity):
    job = migration
    seed_search_settings(job)
    if same_identity:
        job.item.new_slug = job.old.identifier.slug
    else:
        target = Series(INDEXER_TVMAZE, 123)
        target.name = 'Unrelated existing show'
        target.airdate_offset = 7
        target.save_to_db()
        app.showList.append(target)
    before = job.db.select('SELECT * FROM tv_shows')
    templates = job.db.select('SELECT * FROM search_templates')
    job.item.run()
    assert job.item.success is False
    assert job.db.select('SELECT * FROM tv_shows') == before
    assert job.db.select('SELECT * FROM search_templates') == templates
    app.show_queue_scheduler.action.removeShow.assert_not_called()


def test_search_settings_copy_rolls_back_and_retries(migration):
    job = migration
    seed_search_settings(job)
    # A failed template insertion must roll back the earlier alias changes too.
    job.db.action('INSERT INTO scene_exceptions (indexer, series_id, title, season, custom) VALUES (?, ?, ?, ?, ?)',
                  [INDEXER_TVMAZE, 123, 'Target alias', -1, 0])
    target = Series(INDEXER_TVMAZE, 123)
    scene_exceptions.refresh_exceptions_cache(job.old)
    scene_exceptions.refresh_exceptions_cache(target)
    old_aliases = job.old.aliases
    target_aliases = target.aliases
    before = job.db.select('SELECT * FROM scene_exceptions')
    templates = job.db.select('SELECT * FROM search_templates')
    job.db.action('CREATE TRIGGER fail_template BEFORE INSERT ON search_templates WHEN NEW.indexer = 3 '
                  "BEGIN SELECT RAISE(ABORT, 'Simulated write failure'); END")
    job.item.run()
    assert job.item.success is False
    assert app.showList == [job.old]
    assert job.db.select('SELECT * FROM scene_exceptions') == before
    assert job.db.select('SELECT * FROM search_templates') == templates
    assert job.old.aliases == old_aliases
    assert target.aliases == target_aliases
    assert settings_row(job, job.old)['show_name'] == job.old.name
    app.show_queue_scheduler.action.removeShow.assert_not_called()

    job.db.action('DROP TRIGGER fail_template')
    job.item.run()
    assert job.item.success is True
    assert {(alias.title, alias.custom) for alias in job.item.new_show.aliases} == {
        ('Custom alias', True), ('Target alias', False)
    }
    assert all(not alias.custom for alias in job.old.aliases)


def test_settings_are_scoped_to_complete_series_identity(migration):
    job = migration
    seed_search_settings(job)
    # Same ID at a third indexer and another ID at each participating indexer.
    identities = [(2, 123), (INDEXER_TVDBV2, 456), (INDEXER_TVMAZE, 456)]
    for indexer, series_id in identities:
        job.db.action('INSERT INTO scene_exceptions (indexer, series_id, title, season, custom) VALUES (?, ?, ?, ?, ?)',
                      [indexer, series_id, 'Unrelated alias', -1, 1])
        job.db.action('INSERT INTO search_templates (indexer, series_id, title, template, season) VALUES (?, ?, ?, ?, ?)',
                      [indexer, series_id, 'Unrelated title', 'Unrelated template', -1])
    before = {identity: (
        job.db.select('SELECT * FROM scene_exceptions WHERE indexer = ? AND series_id = ?', identity),
        job.db.select('SELECT * FROM search_templates WHERE indexer = ? AND series_id = ?', identity)
    ) for identity in identities}
    job.item.run()
    assert job.item.success is True
    for identity, (aliases, templates) in before.items():
        assert job.db.select('SELECT * FROM scene_exceptions WHERE indexer = ? AND series_id = ?', identity) == aliases
        assert job.db.select('SELECT * FROM search_templates WHERE indexer = ? AND series_id = ?', identity) == templates


@pytest.mark.parametrize('status', [0, SKIPPED])
def test_default_episode_status_is_saved_after_loading_episodes(migration, status, monkeypatch):
    job = migration
    job.old.default_ep_status = status
    job.old.save_to_db()
    monkeypatch.setattr(app, 'STATUS_DEFAULT_AFTER', 5)
    job.item.run()
    assert job.item.success is True
    assert settings_row(job, job.item.new_show)['default_ep_status'] == status


@pytest.mark.parametrize('dvd_order', [False, True])
def test_indexer_receives_selected_episode_order(monkeypatch, dvd_order):
    api = Mock(api_params={'language': 'en'})
    monkeypatch.setattr(series_module, 'indexerApi', Mock(return_value=api))
    identifier = series_module.SeriesIdentifier.from_id(INDEXER_TVDBV2, 123)
    identifier.get_indexer_api({'lang': 'fr', 'dvd_order': dvd_order})
    api.indexer.assert_called_once_with(language='fr', dvdorder=dvd_order)


def test_completed_switch_survives_source_cleanup_failure(migration):
    job = migration
    seed_search_settings(job)
    job.db.action('CREATE TRIGGER fail_cleanup BEFORE DELETE ON search_templates WHEN OLD.indexer = 1 '
                  "BEGIN SELECT RAISE(ABORT, 'Simulated cleanup failure'); END")
    job.item.run()
    assert job.item.success is True
    assert app.showList == [job.item.new_show]
    assert settings_row(job, job.item.new_show)['show_name'] == job.item.new_show.name
    assert job.item.new_show.search_templates.to_json()
    assert any(alias.custom for alias in job.item.new_show.aliases)
    # Both source deletes are rolled back; the usable replacement remains intact.
    assert any(alias.custom for alias in job.old.aliases)
    assert job.old.search_templates.to_json()
    app.show_queue_scheduler.action.removeShow.assert_not_called()


def test_multiple_templates_and_alias_collision_are_preserved(migration):
    job = migration
    seed_search_settings(job)
    job.db.action('INSERT INTO scene_exceptions (indexer, series_id, title, season, custom) VALUES (?, ?, ?, ?, ?)',
                  [INDEXER_TVMAZE, 123, 'Custom alias', 2, 0])
    job.db.action('INSERT INTO search_templates (indexer, series_id, title, template, season, enabled, `default`, season_search) '
                  'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                  [job.old.indexer, 123, 'Custom search', '%SN Season %S', 2, 0, 0, 1])
    job.item.run()
    assert job.item.success is True
    new = job.item.new_show
    assert {(alias.title, alias.season, alias.custom) for alias in new.aliases} == {('Custom alias', 2, True)}
    assert [{k: v for k, v in template.items() if k != 'id'}
            for template in new.search_templates.to_json() if not template['default']] == [
        {'title': 'Custom search', 'template': '%SN %S %E', 'season': 2,
         'enabled': True, 'default': False, 'seasonSearch': False},
        {'title': 'Custom search', 'template': '%SN Season %S', 'season': 2,
         'enabled': False, 'default': False, 'seasonSearch': True},
    ]


def test_no_custom_settings_still_initializes_default_templates(migration):
    job = migration
    job.item.run()
    assert job.item.success is True
    templates = job.item.new_show.search_templates.to_json()
    assert [{k: v for k, v in template.items() if k != 'id'} for template in templates] == [
        {'title': 'Replacement title', 'template': '%SN S%0SE%0E', 'season': -1,
         'enabled': True, 'default': True, 'seasonSearch': False},
        {'title': 'Replacement title', 'template': '%SN S%0S', 'season': -1,
         'enabled': True, 'default': True, 'seasonSearch': True},
    ]


def test_alias_matching_new_title_does_not_duplicate_default_templates(migration):
    job = migration
    seed_search_settings(job)
    job.db.action('INSERT INTO scene_exceptions (indexer, series_id, title, season, custom) VALUES (?, ?, ?, ?, ?)',
                  [job.old.indexer, 123, 'Replacement title', -1, 1])
    job.old.init_search_templates()
    job.item.run()
    assert job.item.success is True
    templates = [template for template in job.item.new_show.search_templates.to_json()
                 if template['title'] == 'Replacement title' and template['default']]
    assert [(template['seasonSearch'], template['enabled']) for template in templates] == [(False, False), (True, False)]
