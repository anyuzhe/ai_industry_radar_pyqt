#!/bin/zsh
set -e
cd "$(dirname "$0")/.."
PYTHON_BIN="${PYTHON_BIN:-python3}"

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "未找到 Python：$PYTHON_BIN"
  echo "请安装 Python 3.10、3.11、3.12 或 3.13 后重试。"
  read -k 1 "?按任意键关闭..."
  exit 1
fi

if ! "$PYTHON_BIN" -c 'import sys; raise SystemExit(0 if sys.version_info[:2] in ((3, 10), (3, 11), (3, 12), (3, 13)) else 1)'; then
  echo "不支持的 Python 版本：$("$PYTHON_BIN" --version 2>&1)"
  echo "本项目明确支持 Python 3.10–3.13（不支持 3.9 及以下或 3.14 及以上）。"
  read -k 1 "?按任意键关闭..."
  exit 1
fi

echo "[1/4] Python: $("$PYTHON_BIN" --version 2>&1)"

if [[ -x .venv/bin/python ]]; then
  if ! .venv/bin/python -c 'import sys; raise SystemExit(0 if sys.version_info[:2] in ((3, 10), (3, 11), (3, 12), (3, 13)) else 1)'; then
    echo "检测到不兼容的 .venv：$(.venv/bin/python --version 2>&1)"
    echo "正在重建项目虚拟环境..."
    rm -rf -- .venv
  fi
elif [[ -e .venv ]]; then
  echo "检测到不完整的 .venv，正在重建..."
  rm -rf -- .venv
fi

if [[ ! -x .venv/bin/python ]]; then
  "$PYTHON_BIN" -m venv .venv
fi
source .venv/bin/activate
echo "[2/4] 更新 pip 并安装桌面端依赖..."
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
echo "[3/4] 安装真实数据源依赖..."
python -m pip install -r requirements-live.txt
echo "[4/4] 校验配置..."
python scripts/check_config.py
echo "安装完成。双击 scripts/run_macos.command 启动。"
read -k 1 "?按任意键关闭..."
