"""Buffered downloads preserve bytes and clean up partial failures."""
from unittest.mock import MagicMock, Mock

from medusa import helpers
import pytest
import requests


@pytest.mark.parametrize('failure', [None, 'network', 'write'])
def test_download_is_complete_or_partial_file_is_removed(tmp_path, monkeypatch, failure):
    target = tmp_path / 'download.bin'
    payload = bytes(range(256)) * 4096
    response = Mock(ok=True)
    chunk_sizes = []
    def chunks(chunk_size):
        chunk_sizes.append(chunk_size)
        yield b''
        for start in range(0, len(payload), chunk_size):
            yield payload[start:start + chunk_size]
            if failure == 'network':
                raise requests.exceptions.ConnectionError('interrupted')
    response.iter_content.side_effect = chunks
    session = MagicMock()
    session.__enter__.return_value = session
    session.request.return_value = response
    monkeypatch.setattr(helpers, 'request_defaults', lambda **kwargs: (None, None, True))
    monkeypatch.setattr(helpers, 'chmod_as_parent', Mock())
    original_open = helpers.io.open
    writes = []
    class Output:
        def __enter__(self):
            self.file = original_open(target, 'wb')
            return self
        def write(self, data):
            writes.append(len(data))
            if failure == 'write':
                raise OSError('disk unavailable')
            return self.file.write(data)
        def flush(self):
            raise AssertionError('Per-chunk flush defeats buffering')
        def __exit__(self, *args):
            self.file.close()
    monkeypatch.setattr(helpers.io, 'open', lambda *args, **kwargs: Output())
    assert helpers.download_file('https://example.invalid/file', str(target), session) is (failure is None)
    assert chunk_sizes == [65536]
    if failure:
        assert not target.exists()
    else:
        with original_open(target, 'rb') as file:
            assert file.read() == payload
        assert len(writes) == 16
