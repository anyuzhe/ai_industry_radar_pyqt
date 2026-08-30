from __future__ import annotations

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = PROJECT_ROOT / "config"
DATA_DIR = PROJECT_ROOT / "data"
EXPORT_DIR = PROJECT_ROOT / "exports"
LOG_DIR = PROJECT_ROOT / "logs"
ASSETS_DIR = PROJECT_ROOT / "assets"


def project_path(value: str | Path) -> Path:
    """Resolve a project-relative path without silently changing absolute paths."""
    path = Path(value).expanduser()
    return path if path.is_absolute() else PROJECT_ROOT / path
