# coding=utf-8
"""Regression tests for the adba connection lock, against a fake AniDB UDP server.

A command that failed (no reply, a late reply, a dead socket, a ban) used to leave the
connection lock held, so every later AniDB call (post-processing with MyList, anime
release group lookups) waited forever.
"""

import socket
import threading
import time

import adba
from adba.aniDBerrors import AniDBError
from adba.aniDBlink import AniDBLink

import pytest


class FakeAniDB(threading.Thread):
    """Answer PING with PONG; `plan` says what to do with each request, in order."""

    def __init__(self):
        super(FakeAniDB, self).__init__()
        self.daemon = True
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(('127.0.0.1', 0))
        self.port = self.sock.getsockname()[1]
        self.plan = []
        self.seen = []

    def run(self):
        while True:
            data, addr = self.sock.recvfrom(8192)
            text = data.decode()
            params = text.split(' ', 1)[1].split('&')
            tag = next(p.split('=')[1] for p in params if p.startswith('tag='))
            self.seen.append(text.split(' ')[0])
            what = self.plan.pop(0) if self.plan else 'ok'
            if what == 'drop':
                continue
            if what == 'late':
                reply = '{0} 300 PONG'.format(tag).encode()
                threading.Timer(1.5, self.sock.sendto, (reply, addr)).start()
                continue
            if what == 'banned':
                reply = '{0} 555 BANNED\nflood'.format(tag)
            else:
                reply = '{0} 300 PONG'.format(tag)
            self.sock.sendto(reply.encode(), addr)


class QuickLink(AniDBLink):
    """A link that gives up on a command after 1 s (AniDB's real one: 20 s)."""

    def __init__(self, server, port, myport, delay=2, timeout=1):
        super(QuickLink, self).__init__(server, port, myport, delay=delay, timeout=timeout)

    def _delay(self):
        return 0


@pytest.fixture
def anidb():
    server = FakeAniDB()
    server.start()
    return server


@pytest.fixture
def conn(anidb, monkeypatch):
    monkeypatch.setattr(adba, 'AniDBLink', QuickLink)
    monkeypatch.setattr(adba.Connection, 'RETRY_BACKOFF', 0.1)
    return adba.Connection(server='127.0.0.1', port=anidb.port, myport=0, commandDelay=0)


def ping(connection, timeout=15):
    """Ping in a thread: (finished in time, the response or the exception)."""
    out = {}

    def run():
        try:
            out['result'] = connection.ping()
        except Exception as error:
            out['result'] = error

    thread = threading.Thread(target=run)
    thread.daemon = True
    thread.start()
    thread.join(timeout)
    return not thread.is_alive(), out.get('result')


def lock_is_free(connection):
    if connection.lock.acquire(timeout=2):
        connection.lock.release()
        return True
    return False


def test_a_ping_is_answered(conn):
    done, result = ping(conn)
    assert done and result.rescode == '300'


def test_no_answer_is_retried(conn, anidb):
    anidb.plan = ['drop']
    done, result = ping(conn)
    assert done and getattr(result, 'rescode', None) == '300'
    assert anidb.seen.count('PING') == 2


def test_no_answer_at_all_gives_up_and_frees_the_lock(conn, anidb):
    anidb.plan = ['drop'] * 10
    done, result = ping(conn)
    assert done and isinstance(result, AniDBError)
    assert anidb.seen.count('PING') == adba.Connection.RETRIES
    assert lock_is_free(conn)


def test_a_late_answer_does_not_kill_the_link(conn, anidb):
    anidb.plan = ['late']
    ping(conn)
    time.sleep(2)  # the late answer arrives
    assert conn.link.is_alive()
    done, result = ping(conn)
    assert done and result.rescode == '300' and lock_is_free(conn)


def test_a_dead_link_is_replaced(conn):
    conn.link._quiting = True
    conn.link.sock.close()
    time.sleep(0.5)
    done, result = ping(conn)
    assert done and getattr(result, 'rescode', None) == '300'
    assert lock_is_free(conn)


def test_banned_is_not_retried_and_frees_the_lock(conn, anidb):
    anidb.plan = ['banned']
    ping(conn)
    sent = anidb.seen.count('PING')
    done, result = ping(conn)
    assert done and isinstance(result, AniDBError)
    assert anidb.seen.count('PING') == sent
    assert lock_is_free(conn)
