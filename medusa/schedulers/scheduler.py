# coding=utf-8

from __future__ import division
from __future__ import unicode_literals

import datetime
import logging
import threading

from medusa import exception_handler
from medusa.logger.adapters.style import BraceAdapter

log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())


class Scheduler(threading.Thread):
    """Run an action on a schedule. Actions expose their busy state through amActive."""

    def __init__(self, action, cycleTime=datetime.timedelta(minutes=10), start_time=None,
                 threadName='ScheduledThread', silent=True):
        super(Scheduler, self).__init__()

        self.action = action
        self.cycleTime = cycleTime if start_time is None else datetime.timedelta(days=1)
        self.start_time = start_time

        self.lastRun = datetime.datetime.now()
        self.name = threadName
        self.silent = silent
        self.stop = threading.Event()
        self.force = False
        self.enable = False

    def timeLeft(self):
        """
        Check how long we have until we run again.

        :return: timedelta
        """
        if not self.is_alive():
            return datetime.timedelta(seconds=0)

        last_run = self.lastRun
        if self.start_time is None:
            return self.cycleTime - (datetime.datetime.now() - last_run)

        next_run = datetime.datetime.combine(last_run.date(), self.start_time)
        if next_run <= last_run:
            next_run += self.cycleTime
        return next_run - datetime.datetime.now()

    def forceRun(self):
        """Request a run on the next enabled scheduler tick if the action is idle."""
        if not self.action.amActive:
            self.force = True
            return True
        return False

    def run(self):
        """Run the thread."""
        try:
            while not self.stop.is_set():
                if self.enable:
                    self._run_if_due()
                self.stop.wait(1)
            self.stop.clear()
        except Exception as e:
            exception_handler.handle(e)

    def _run_if_due(self):
        force = self.force
        if force:
            # Consume this request before running so a later forceRun() stays pending.
            self.force = False
        elif self.timeLeft().total_seconds() > 0:
            return

        if not self.silent:
            log.debug('Starting scheduled task: {name}', {'name': self.name})
        try:
            self.action.run(force)
        except Exception as error:
            self.action.amActive = False
            exception_handler.handle(error)
        finally:
            self.lastRun = datetime.datetime.now()
