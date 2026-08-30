from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QMessageBox

from app.bootstrap import create_context
from app.ui.main_window import MainWindow
from app.ui.theme import DARK_STYLESHEET


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="AI 产业雷达投研系统")
    parser.add_argument("--config", help="覆盖 default.yaml 的配置文件")
    parser.add_argument("--no-seed", action="store_true", help="不自动写入演示数据")
    parser.add_argument("--reset-demo", action="store_true", help="启动前重置演示信号")
    parser.add_argument("--smoke-test", action="store_true", help="启动后自动退出，用于CI冒烟测试")
    parser.add_argument("--screenshot", help="smoke-test 时保存窗口截图")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    app = QApplication(sys.argv if argv is None else [sys.argv[0], *argv])
    app.setApplicationName("AI 产业雷达")
    app.setOrganizationName("Local Research Studio")
    app.setStyleSheet(DARK_STYLESHEET)
    try:
        context = create_context(args.config, seed_demo=not args.no_seed)
        if args.reset_demo:
            context.signals.ingest_demo(reset=True)
        window = MainWindow(context)
        window.show()
        if args.smoke_test:
            def finish() -> None:
                if args.screenshot:
                    screenshot = window.grab()
                    path = Path(args.screenshot)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    if not screenshot.save(str(path)):
                        raise RuntimeError(f"截图保存失败：{path}")
                    try:
                        path.chmod(0o600)
                    except OSError:
                        pass
                app.quit()
            QTimer.singleShot(800, finish)
        return app.exec()
    except Exception as exc:
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            print(f"启动失败：{exc}", file=sys.stderr)
        else:
            QMessageBox.critical(None, "启动失败", str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
