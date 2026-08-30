from __future__ import annotations

import os
from pathlib import Path

import pytest


PyQt6 = pytest.importorskip("PyQt6")


def test_offscreen_window_smoke(app_context, tmp_path: Path) -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication
    from app.ui.main_window import MainWindow
    from app.ui.theme import DARK_STYLESHEET

    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(DARK_STYLESHEET)
    window = MainWindow(app_context)
    window.show()
    app.processEvents()
    shot = window.grab()
    output = tmp_path / "ui-smoke.png"
    assert shot.save(str(output))
    assert output.exists() and output.stat().st_size > 1000
    window.close()
