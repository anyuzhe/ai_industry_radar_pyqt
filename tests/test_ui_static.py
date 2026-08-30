from __future__ import annotations

import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_ui_modules_parse_and_main_window_has_12_pages() -> None:
    ui_files = list((ROOT / "app" / "ui").rglob("*.py"))
    assert ui_files
    for path in ui_files:
        ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    text = (ROOT / "app" / "ui" / "main_window.py").read_text(encoding="utf-8")
    assert text.count('(“') == 0  # guard against copied smart quotes in Python source
    assert "24 Agent 流水线" in text
    assert len([line for line in text.splitlines() if line.strip().startswith('(\"')]) >= 12


def test_no_broker_order_implementation_present() -> None:
    source = "\n".join(path.read_text(encoding="utf-8") for path in (ROOT / "app").rglob("*.py"))
    prohibited_defs = ["def place_live_order", "def submit_broker_order", "def send_order_to_broker"]
    assert not any(item in source for item in prohibited_defs)
    assert '"live_order_sent": False' in source
