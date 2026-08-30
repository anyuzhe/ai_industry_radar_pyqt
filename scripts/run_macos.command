#!/bin/zsh
set -e
cd "$(dirname "$0")/.."
if [[ ! -x .venv/bin/python ]]; then
  echo "尚未安装环境，请先双击 setup_macos_m1.command"
  read -k 1 "?按任意键关闭..."
  exit 1
fi
source .venv/bin/activate
python run.py
