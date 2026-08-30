from __future__ import annotations

import warnings
from pathlib import Path

import matplotlib.dates as mdates
import pandas as pd
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.font_manager import FontProperties, fontManager
from matplotlib.patches import Rectangle

from app.analytics.technical import add_indicators


def _cjk_font() -> FontProperties | None:
    """Return an installed CJK font without bundling or redistributing font files."""
    installed = {item.name for item in fontManager.ttflist}
    for family in (
        "PingFang SC",
        "Microsoft YaHei",
        "Noto Sans CJK SC",
        "Noto Sans CJK JP",
        "WenQuanYi Micro Hei",
        "AR PL SungtiL GB",
    ):
        if family in installed:
            return FontProperties(family=family)
    return None


def render_candlestick(frame: pd.DataFrame, output_path: Path, title: str = "K线") -> Path:
    """Render a PNG without changing Matplotlib's global GUI backend.

    The desktop application embeds a Qt canvas on the backtest page.  Using an
    explicit Agg canvas here keeps background chart generation thread-safe and
    avoids forcing the whole process to the non-GUI Agg backend.
    """
    data = add_indicators(frame).tail(120).copy()
    if data.empty:
        raise ValueError("没有可绘制的行情")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig = Figure(figsize=(12, 6), dpi=140)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    x = mdates.date2num(data.index.to_pydatetime())
    width = 0.55
    for idx, (_, row) in enumerate(data.iterrows()):
        up = row["close"] >= row["open"]
        color = "#ef5350" if up else "#26a69a"
        ax.vlines(x[idx], row["low"], row["high"], color=color, linewidth=0.8)
        bottom = min(row["open"], row["close"])
        height = abs(row["close"] - row["open"]) or 0.001
        ax.add_patch(Rectangle(
            (x[idx] - width / 2, bottom), width, height,
            facecolor=color, edgecolor=color, linewidth=0.6,
        ))
    ax.plot(x, data["sma20"], linewidth=1.2, label="SMA20")
    ax.plot(x, data["sma60"], linewidth=1.2, label="SMA60")
    ax.xaxis_date()
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d"))
    title_font = _cjk_font()
    ax.set_title(title, fontproperties=title_font)
    ax.set_ylabel("Price")
    ax.grid(alpha=0.2)
    ax.legend(loc="upper left")
    fig.autofmt_xdate()
    # Some headless CI images do not contain CJK fonts.  This warning does not
    # affect the image and is suppressed narrowly; macOS/Windows will use their
    # installed Chinese UI fonts normally.
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=r"Glyph .* missing from font")
        fig.tight_layout()
        fig.savefig(output_path)
    fig.clear()
    return output_path
