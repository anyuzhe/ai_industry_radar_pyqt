from __future__ import annotations

import base64
import mimetypes
from pathlib import Path
from typing import Any


def image_data_url(path_value: str) -> str:
    path = Path(path_value)
    if not path.exists():
        raise FileNotFoundError(path)
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def image_inline(path_value: str) -> tuple[str, str]:
    path = Path(path_value)
    if not path.exists():
        raise FileNotFoundError(path)
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return mime, encoded


def calculate_cost(model_config: dict[str, Any], input_tokens: int, output_tokens: int) -> float:
    input_rate = float(model_config.get("input_cny_per_million", 0.0))
    output_rate = float(model_config.get("output_cny_per_million", 0.0))
    return (input_tokens * input_rate + output_tokens * output_rate) / 1_000_000.0
