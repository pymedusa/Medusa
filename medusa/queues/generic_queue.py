# coding=utf-8

from __future__ import unicode_literals

import logging
import threading
from builtins import object
from copy import deepcopy
from datetime import datetime
from functools import cmp_to_key
from types import SimpleNamespace
from uuid import uuid4


log = logging.getLogger()


class QueuePriorities(object):
    LOW = 10
    NORMAL = 20
    HIGH = 30


class GenericQueue(object):
    def __init__(self, max_history=100):
        self.current_item = None
        self.queue = []
        self.history = []
        self.max_history = max_history
        self.queue_name = 'QUEUE'
        self.min_priority = 0
        self.lock = threading.Lock()
        self.amActive = False

    def pause(self):
        """Pauses this queue."""
        log.info(u'Pausing queue')
        self.min_priority = 999999999999

    def unpause(self):
        """Unpauses this queue."""
        log.info(u'Unpausing queue')
        self.min_priority = 0

    def add_item(self, item):
        """
        Adds an item to this queue

        :param item: Queue object to add
        :return: item
        """
        with self.lock:
            item.added = datetime.utcnow()
            self.queue.append(item)

            return item

    def run(self, force=False):
        """
        Process items in this queue

        :param force: Force queue processing (currently not implemented)
        """
        with self.lock:
            # only start a new task if one isn't already going
            if self.current_item is None or not self.current_item.is_alive():

                # if the thread is dead then the current item should be
                # finished
                if self.current_item:
                    self.current_item.finish()
                    for index, item in enumerate(self.history):
                        if item is self.current_item:
                            self.history[index] = item.history_snapshot()
                    self.current_item = None

                # if there's something in the queue then run it in a thread
                # and take it out of the queue
                if self.queue:

                    # sort by priority
                    def sorter(x, y):
                        """
                        Sorts by priority descending then time ascending
                        """
                        if x.priority == y.priority:
                            if y.added == x.added:
                                return 0
                            elif y.added < x.added:
                                return 1
                            elif y.added > x.added:
                                return -1
                        else:
                            return y.priority - x.priority

                    self.queue.sort(key=cmp_to_key(sorter))
                    if self.queue[0].priority < self.min_priority:
                        return

                    # launch the queue item in a thread
                    self.current_item = self.queue.pop(0)
                    self.current_item.name = u'{queue}-{item}'.format(
                        queue=self.queue_name,
                        item=self.current_item.name,
                    )
                    self.current_item.start()
                    fifo(self.history, self.current_item, self.max_history)

        self.amActive = False


class QueueItem(threading.Thread):
    def __init__(self, name, action_id=0):
        super(QueueItem, self).__init__()
        self.name = name.replace(' ', '-').upper()
        self.inProgress = False
        self.priority = QueuePriorities.NORMAL
        self.action_id = action_id
        self.stop = threading.Event()
        self.added = None
        self.queue_time = datetime.utcnow()
        self.start_time = None
        self.success = None
        self.identifier = str(uuid4())
        self._to_json = {
            'identifier': self.identifier,
            'name': self.name,
            'priority': self.priority,
            'actionId': self.action_id,
            'queueTime': str(self.queue_time),
            'success': self.success
        }

    def run(self):
        """Implementing classes should call this."""
        self.inProgress = True
        self.start_time = datetime.utcnow()

    def finish(self):
        """Implementing Classes should call this."""
        self.inProgress = False
        threading.currentThread().name = self.name

    def history_snapshot(self):
        """Share one finished snapshot between queue and search histories."""
        if not hasattr(self, '_history_snapshot'):
            self._history_snapshot = CompletedQueueItem(self)
        return self._history_snapshot

    @property
    def to_json(self):
        """Update queue item JSON representation."""
        self._to_json.update({
            'inProgress': self.inProgress,
            'startTime': str(self.start_time) if self.start_time else None,
            'updateTime': str(datetime.utcnow()),
            'success': self.success
        })
        return self._to_json


class CompletedShowReference(SimpleNamespace):
    """Retain scalar identity while consulting current show-deletion state."""

    @property
    def is_recently_deleted(self):
        """Recognize deletions that happen after a worker finishes."""
        from medusa import app
        from medusa.indexers.utils import indexer_id_to_slug
        return indexer_id_to_slug(self.indexer, self.series_id) in app.RECENTLY_DELETED


class CompletedQueueItem:
    """Keep public history data and scalar search identities, never worker payloads."""

    def __init__(self, item):
        """Snapshot final status without retaining episodes, results or a thread."""
        self.name = item.name
        self.identifier = item.identifier
        self.action_id = item.action_id
        self.queue_time = item.queue_time
        self.start_time = item.start_time
        self.success = item.success
        self._to_json = deepcopy(item.to_json)
        if hasattr(item, 'segment') and hasattr(item, 'show'):
            self.show = CompletedShowReference(
                indexer=item.show.indexer, indexerid=item.show.indexerid,
                series_id=item.show.series_id, identifier=item.show.identifier)
            self.segment = self.episode_references(item.segment)

    @staticmethod
    def episode_references(episodes):
        """Preserve search matching fields without retaining operational episodes."""
        return [SimpleNamespace(indexerid=episode.indexerid, season=episode.season, episode=episode.episode)
                for episode in (episodes if isinstance(episodes, list) else [episodes])]

    @property
    def to_json(self):
        """Return the original public history shape with final status."""
        return self._to_json


def fifo(my_list, item, max_size=100):
    """Append item to queue and limit it to 100 items."""
    if len(my_list) >= max_size:
        my_list.pop(0)
    my_list.append(item)
