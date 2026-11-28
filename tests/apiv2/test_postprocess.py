"""Post-processing options remain independent in native JSON requests."""
from types import SimpleNamespace
from unittest.mock import Mock

from medusa import app
from medusa.server.api.v2 import postprocess
import pytest


@pytest.mark.anyio
@pytest.mark.parametrize('priority,ignore_subtitles', [(True, False), (False, True)])
async def test_postprocess_subtitle_option(http_client, create_url, auth_headers,
                                         monkeypatch, priority, ignore_subtitles):
    factory = Mock(return_value=SimpleNamespace(to_json={'identifier': 'test-job'}))
    queue = Mock()
    monkeypatch.setattr(postprocess, 'PostProcessQueueItem', factory)
    monkeypatch.setattr(app, 'post_processor_queue_scheduler', SimpleNamespace(action=queue))
    response = await http_client.post(create_url('/postprocess'), json={
        'proc_dir': '/downloads/example', 'is_priority': priority,
        'ignore_subs': ignore_subtitles,
    }, **auth_headers)
    assert response.status_code == 201
    assert factory.call_args.kwargs['is_priority'] is priority
    assert factory.call_args.kwargs['ignore_subs'] is ignore_subtitles
    queue.add_item.assert_called_once_with(factory.return_value)
