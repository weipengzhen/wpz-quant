"""把回测净值序列绘制成 SVG 曲线图，便于快速查看。"""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd


# SVG 画布尺寸。
WIDTH = 1200
HEIGHT = 520
# 图表留白，用于放坐标轴和文字。
PADDING_LEFT = 70
PADDING_RIGHT = 30
PADDING_TOP = 30
PADDING_BOTTOM = 50


def resolve_output_dir() -> Path:
    """解析回测结果所在的输出目录。"""
    env_root = os.getenv("ETF_BACKTEST_OUTPUT_DIR", "").strip()
    if env_root:
        return Path(env_root)
    return Path(__file__).resolve().parent.parent / "outputs" / "dual_momentum_v1"


def build_svg(nav_df: pd.DataFrame) -> str:
    """把净值数据转换成轻量的独立 SVG 折线图。

    Args:
        nav_df: 至少包含 `trade_date` 和 `nav` 两列的 DataFrame。

    Returns:
        str: 完整的 SVG 文本内容。
    """
    x0 = PADDING_LEFT
    y0 = PADDING_TOP
    chart_width = WIDTH - PADDING_LEFT - PADDING_RIGHT
    chart_height = HEIGHT - PADDING_TOP - PADDING_BOTTOM

    nav_min = float(nav_df["nav"].min())
    nav_max = float(nav_df["nav"].max())
    if nav_max == nav_min:
        nav_max = nav_min + 1e-9

    # xs 和 ys 保存每个净值点映射到画布后的坐标。
    xs = []
    ys = []
    for idx, nav in enumerate(nav_df["nav"]):
        x = x0 + chart_width * idx / max(len(nav_df) - 1, 1)
        y = y0 + chart_height * (1 - (float(nav) - nav_min) / (nav_max - nav_min))
        xs.append(x)
        ys.append(y)

    polyline = " ".join(f"{x:.2f},{y:.2f}" for x, y in zip(xs, ys))
    start_date = nav_df["trade_date"].iloc[0]
    end_date = nav_df["trade_date"].iloc[-1]
    final_nav = float(nav_df["nav"].iloc[-1])

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}">
  <rect width="100%" height="100%" fill="#ffffff"/>
  <text x="{PADDING_LEFT}" y="20" font-size="18" font-family="Arial, sans-serif" fill="#111111">Dual Momentum NAV Curve</text>
  <text x="{PADDING_LEFT}" y="{HEIGHT - 15}" font-size="12" font-family="Arial, sans-serif" fill="#555555">Date: {start_date} to {end_date}</text>
  <text x="{WIDTH - 210}" y="20" font-size="12" font-family="Arial, sans-serif" fill="#555555">Final NAV: {final_nav:.4f}</text>
  <line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y0 + chart_height}" stroke="#999999" stroke-width="1"/>
  <line x1="{x0}" y1="{y0 + chart_height}" x2="{x0 + chart_width}" y2="{y0 + chart_height}" stroke="#999999" stroke-width="1"/>
  <line x1="{x0}" y1="{y0}" x2="{x0 + chart_width}" y2="{y0}" stroke="#eeeeee" stroke-width="1"/>
  <line x1="{x0}" y1="{y0 + chart_height / 2}" x2="{x0 + chart_width}" y2="{y0 + chart_height / 2}" stroke="#eeeeee" stroke-width="1"/>
  <line x1="{x0}" y1="{y0 + chart_height}" x2="{x0 + chart_width}" y2="{y0 + chart_height}" stroke="#eeeeee" stroke-width="1"/>
  <text x="10" y="{y0 + 5}" font-size="12" font-family="Arial, sans-serif" fill="#555555">{nav_max:.2f}</text>
  <text x="10" y="{y0 + chart_height / 2 + 5}" font-size="12" font-family="Arial, sans-serif" fill="#555555">{(nav_max + nav_min) / 2:.2f}</text>
  <text x="10" y="{y0 + chart_height + 5}" font-size="12" font-family="Arial, sans-serif" fill="#555555">{nav_min:.2f}</text>
  <polyline fill="none" stroke="#1f77b4" stroke-width="2" points="{polyline}"/>
</svg>
"""


def main() -> None:
    """读取 `nav.csv` 并保存对应的 SVG 图像。"""
    output_dir = resolve_output_dir()
    nav_path = output_dir / "nav.csv"
    plot_path = output_dir / "nav_curve.svg"

    nav_df = pd.read_csv(nav_path, dtype={"trade_date": str})
    svg = build_svg(nav_df)
    plot_path.write_text(svg, encoding="utf-8")
    print(f"Saved NAV curve to: {plot_path}")


if __name__ == "__main__":
    main()
