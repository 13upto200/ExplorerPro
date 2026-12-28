"""Beenden während einer Synchronisierung: erst die laufende Datei, dann das Programmende."""

import os
import subprocess
import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"

PROGRAM = """
import shutil, sys, time
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from modules.sync import sync_manager

root = Path(sys.argv[1])
app = QApplication([])
panel = sync_manager.SyncPanel()
panel._save_config = lambda: None
copy = shutil.copy2

def slow_copy(source, target):
    QTimer.singleShot(0, app, app.closeAllWindows)
    time.sleep(0.5)
    copy(source, target)

sync_manager.shutil.copy2 = slow_copy
panel.show()
pair = sync_manager.SyncPair(id="1", name="Test", source=str(root / "a"), target=str(root / "b"))
QTimer.singleShot(0, lambda: panel._start_sync(pair, dry_run=False))
app.exec()
print("running" if panel.sync_worker.isRunning() else "stopped")
"""


def test_closing_during_a_sync_finishes_the_current_file(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    for name in ("1.txt", "2.txt", "3.txt"):
        (tmp_path / "a" / name).write_text(name, encoding="utf-8")
    env = {
        **os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONPATH": str(SRC_DIR), "PYTHONIOENCODING": "utf-8",
        "APPDATA": str(tmp_path), "LOCALAPPDATA": str(tmp_path), "HOME": str(tmp_path), "USERPROFILE": str(tmp_path),
    }
    result = subprocess.run(
        [sys.executable, "-c", PROGRAM, str(tmp_path)], env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.split() == ["stopped"]
    copied = sorted((tmp_path / "b").iterdir())
    assert len(copied) == 1 and copied[0].read_text(encoding="utf-8") == copied[0].name
