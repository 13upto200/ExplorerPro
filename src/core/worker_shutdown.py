#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
worker_shutdown.py - Programmende erst nach dem Ende laufender Threads
======================================================================
Wird ein QThread zerstört, während er noch läuft, bricht Qt das Programm ab.
"""

from PySide6.QtCore import QEvent, QObject, QTimer, Slot
from PySide6.QtWidgets import QApplication, QDialog


class _WorkerShutdownGuard(QObject):
    """Hält das Qt-Ereignisloop offen, bis Hintergrund-Threads sicher beendet sind."""

    def __init__(self, app):
        super().__init__(app)
        self._app = app
        self._workers = {}
        self._quit_pending = False
        self._allow_next_quit = False
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(20)
        self._poll_timer.timeout.connect(self._poll_workers)
        app.installEventFilter(self)

    def belongs_to(self, app) -> bool:
        return self._app is app

    def track(self, worker):
        self._workers[id(worker)] = worker
        if not self._poll_timer.isActive():
            self._poll_timer.start()

    def _running_workers(self):
        running = []
        stopped = []
        for worker_id, worker in tuple(self._workers.items()):
            try:
                if worker.isRunning():
                    running.append(worker)
                else:
                    stopped.append(worker_id)
            except RuntimeError:
                stopped.append(worker_id)
        for worker_id in stopped:
            self._workers.pop(worker_id, None)
        return running

    def eventFilter(self, watched, event):
        if watched is self._app and event.type() == QEvent.Type.Quit:
            if self._allow_next_quit:
                self._allow_next_quit = False
                return False
            running = self._running_workers()
            if running:
                event.ignore()
                self._quit_pending = True
                for worker in running:
                    owner = worker.parent()
                    if isinstance(owner, QDialog):
                        owner.done(QDialog.DialogCode.Rejected)
                    cancel = getattr(worker, "cancel", None)
                    if callable(cancel):
                        cancel()
                if not self._poll_timer.isActive():
                    self._poll_timer.start()
                return True
        return super().eventFilter(watched, event)

    @Slot()
    def _poll_workers(self):
        if self._running_workers():
            return
        self._poll_timer.stop()
        if self._quit_pending:
            self._quit_pending = False
            self._allow_next_quit = True
            QTimer.singleShot(0, self._app.quit)


_guard = None


def keep_until_finished(worker):
    """Bricht ``worker`` beim Beenden ab und verschiebt das Ende, bis er steht."""
    global _guard
    app = QApplication.instance()
    if app is None:
        return
    if (
        _guard is None
        or not _guard.belongs_to(app)
    ):
        _guard = _WorkerShutdownGuard(app)
    _guard.track(worker)
