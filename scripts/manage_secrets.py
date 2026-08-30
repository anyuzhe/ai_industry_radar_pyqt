#!/usr/bin/env python3
"""Manage local API credentials without putting their values in shell history."""
from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.secrets import (  # noqa: E402
    SecretStatus,
    delete_secret,
    get_secret_status,
    set_secret,
)


DEFAULT_STATUS_NAMES = ("DEEPSEEK_API_KEY", "MOONSHOT_API_KEY")
MANAGED_SECRET_NAMES = DEFAULT_STATUS_NAMES
SOURCE_LABELS = {
    "environment": "环境变量",
    "keyring": "系统钥匙串",
    "missing": "未设置",
}


def _managed_secret_name(value: str) -> str:
    if value not in MANAGED_SECRET_NAMES:
        raise argparse.ArgumentTypeError("不支持的密钥名称")
    return value


class SafeArgumentParser(argparse.ArgumentParser):
    """Argparse variant that never echoes user-supplied invalid arguments."""

    def error(self, message: str) -> None:
        del message
        self.print_usage(sys.stderr)
        self.exit(2, "manage_secrets: 参数无效；请使用 --help 查看用法。\n")


def build_parser() -> argparse.ArgumentParser:
    parser = SafeArgumentParser(
        description="安全管理本机 API Key；密钥值只通过隐藏输入读取，绝不打印。"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    set_parser = commands.add_parser("set", help="交互式写入系统钥匙串")
    set_parser.add_argument("name", choices=MANAGED_SECRET_NAMES, help="要保存的密钥名称")

    delete_parser = commands.add_parser("delete", help="删除系统钥匙串中的条目")
    delete_parser.add_argument("name", choices=MANAGED_SECRET_NAMES, help="要删除的密钥名称")
    delete_parser.add_argument("--yes", action="store_true", help="跳过删除确认")

    status_parser = commands.add_parser("status", help="仅显示是否已设置及来源")
    status_parser.add_argument(
        "names",
        nargs="*",
        default=None,
        type=_managed_secret_name,
        help="密钥名称；默认检查 DeepSeek 与 Moonshot/Kimi",
    )
    return parser


def _status_text(status: SecretStatus) -> str:
    source = SOURCE_LABELS[status.source]
    keyring = "可用" if status.keyring_available else "不可用"
    return f"{status.name}: {source}；钥匙串后端={keyring}"


def _interactive_terminal() -> bool:
    try:
        return bool(sys.stdin.isatty() and sys.stderr.isatty())
    except Exception:
        return False


def _set(name: str) -> int:
    if not _interactive_terminal():
        print("未保存：请在交互式终端中运行此命令。", file=sys.stderr)
        return 2
    try:
        first = getpass.getpass(f"请输入 {name}：")
        second = getpass.getpass("请再次输入确认：")
    except (EOFError, KeyboardInterrupt):
        print("未保存：已取消隐藏输入。", file=sys.stderr)
        return 130
    if not first:
        print("未保存：密钥不能为空。", file=sys.stderr)
        return 2
    if first != second:
        first = second = ""
        print("未保存：两次输入不一致。", file=sys.stderr)
        return 2
    try:
        saved = set_secret(name, first)
    except (TypeError, ValueError) as exc:
        print(f"未保存：{exc}", file=sys.stderr)
        return 2
    finally:
        first = second = ""
    if not saved:
        print("未保存：系统钥匙串不可用或写入失败。", file=sys.stderr)
        return 1
    print(f"已将 {name} 保存到系统钥匙串；未输出密钥值。")
    status = get_secret_status(name)
    if status.source == "environment":
        print("提示：同名环境变量仍然优先于系统钥匙串。")
    return 0


def _delete(name: str, assume_yes: bool) -> int:
    if not assume_yes:
        answer = input(f"确认删除系统钥匙串中的 {name}？[y/N] ").strip().lower()
        if answer not in {"y", "yes"}:
            print("已取消。")
            return 0
    try:
        deleted = delete_secret(name)
    except (TypeError, ValueError) as exc:
        print(f"未删除：{exc}", file=sys.stderr)
        return 2
    if not deleted:
        print("未删除：条目不存在、钥匙串不可用或删除失败。", file=sys.stderr)
        return 1
    print(f"已删除系统钥匙串中的 {name}；同名环境变量未修改。")
    return 0


def _status(names: list[str]) -> int:
    try:
        statuses = [get_secret_status(name) for name in names]
    except (TypeError, ValueError) as exc:
        print(f"无法检查状态：{exc}", file=sys.stderr)
        return 2
    for status in statuses:
        print(_status_text(status))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "set":
        return _set(args.name)
    if args.command == "delete":
        return _delete(args.name, args.yes)
    return _status(args.names or list(DEFAULT_STATUS_NAMES))


if __name__ == "__main__":
    raise SystemExit(main())
