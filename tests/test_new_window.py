"""„Neues Fenster“ muss so bedienbar sein wie das erste (T-20261228-501989416)."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from PySide6.QtCore import QThread
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from shiboken6 import isValid

import app as app_module
from app import ExplorerProApp


@pytest.fixture
def windows(tmp_path, monkeypatch):
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    monkeypatch.setattr(ExplorerProApp, "_open_windows", [])
    first = ExplorerProApp()
    first.show()
    second = first._open_new_window()
    yield first, second
    for window in (second, first):
        if isValid(window):
            window.close()
            window.deleteLater()


def _wait(condition):
    for _ in range(100):
        if condition():
            return True
        QTest.qWait(30)
    return False


def test_navigation_of_a_new_window_works_and_stays_separate(windows, tmp_path):
    first, second = windows
    folders = [tmp_path / name for name in ("a", "b")]
    before = first.file_browser.current_path
    for folder in folders:
        folder.mkdir()
        second.file_browser.navigate_to(str(folder))
        assert _wait(lambda: Path(second.toolbar.path_edit.text()) == folder)
    second.toolbar.back_action.trigger()
    assert _wait(lambda: Path(second.file_browser.current_path) == folders[0])
    assert Path(second.toolbar.path_edit.text()) == folders[0]
    assert first.file_browser.current_path == before


def test_windows_share_monitor_and_index(windows):
    first, second = windows
    third = second._open_new_window()
    assert type(third) is ExplorerProApp
    assert third.privacy_monitor is second.privacy_monitor is first.privacy_monitor
    assert third.file_index is second.file_index is first.file_index
    third.close()


@pytest.mark.parametrize("first_closed", [0, 1])
def test_monitor_runs_until_the_last_window_is_closed(windows, first_closed):
    monitor = windows[0].privacy_monitor
    monitor.start()
    windows[first_closed].close()
    assert monitor.enabled
    windows[1 - first_closed].close()
    assert not monitor.enabled


def test_opening_a_window_does_not_change_the_monitor(windows):
    first, _second = windows
    first._set_privacy_monitoring(False)
    third = first._open_new_window()
    assert not first.privacy_monitor.enabled
    assert third.privacy_monitor.status == "gray"
    first._set_privacy_monitoring(True)
    third.close()


def test_windows_do_not_overwrite_each_others_tags_and_notes(windows, tmp_path):
    target = tmp_path / "a.txt"
    target.write_text("x", encoding="utf-8")
    first, second = windows
    panels = [window.preview_panel.metadata_panel for window in windows]
    first.file_index.index_file(str(target))
    for panel in panels:
        panel._current_path = str(target)
        panel._load_user_data(str(target))
    panels[0].tags_edit.setText("wichtig")
    panels[1].notes_edit.setPlainText("Notiz")
    index = first.file_index
    first.close()
    second.close()
    assert index.get_tags(str(target)) == ["wichtig"]
    assert index.get_note(str(target)) == "Notiz"


def test_a_closed_window_is_released(windows):
    first, second = windows
    second.close()
    first.privacy_monitor.warning.emit("x")
    assert "x" not in second.statusBar().currentMessage()
    assert _wait(lambda: not isValid(second))
    assert second not in ExplorerProApp._child_windows
    assert isValid(first)


def test_a_closed_window_stays_until_its_thread_has_finished(windows):
    class Worker(QThread):
        stop = False

        def run(self):
            while not self.stop:
                self.msleep(10)

    _first, second = windows
    worker = second.sidebar.some_worker = Worker()
    worker.start()
    try:
        assert _wait(worker.isRunning)
        second.close()
        QTest.qWait(1300)
        assert isValid(second)
    finally:
        worker.stop = True
        worker.wait()
    assert _wait(lambda: not isValid(second))


def test_a_closed_window_probes_no_further_drives(windows, tmp_path, monkeypatch):
    _first, second = windows
    browser = second.file_browser
    second._preload_timer.stop()
    probed = []
    monkeypatch.setattr(browser, "_submit", lambda _token, _kind, path, *_a: probed.append(path))
    monkeypatch.setattr(browser, "_preload_busy", False)
    drives = [str(tmp_path / name) for name in ("a", "b", "c")]
    browser.preload_roots(drives)
    assert probed == drives[:1]
    second.close()
    browser._preload_busy = False
    browser._preload_next()
    assert probed == drives[:1]


def test_an_alert_opens_one_dialog(windows, monkeypatch):
    first, second = windows
    shown = []
    monkeypatch.setattr(first, "isActiveWindow", lambda: not shown)
    monkeypatch.setattr(second, "isActiveWindow", lambda: bool(shown))  # the focus moves meanwhile

    class Box:
        Icon = ButtonRole = StandardButton = SimpleNamespace(Warning=0, ActionRole=0, Ok=0)

        def __init__(self, parent):
            shown.append(parent)

        def __getattr__(self, _name):
            return lambda *_args: None

        def clickedButton(self):
            return self

    monkeypatch.setattr(app_module, "QMessageBox", Box)
    first.privacy_monitor.alert.emit(
        SimpleNamespace(status=SimpleNamespace(value="red"), message="x", detected_patterns=["y"])
    )
    assert len(shown) == 1
