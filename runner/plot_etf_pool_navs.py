"""读取后复权 ETF 数据，并直接显示 ETF 池归一化净值曲线。"""

from __future__ import annotations

import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib import font_manager, rcParams
import pandas as pd

from pipeline.backtest_data import build_price_panels, clean_etf_data, load_local_etf_csv
from pipeline.data_loader import default_post_adjusted_csv_path


def configure_chinese_font() -> str | None:
    """配置 matplotlib 中文字体，避免图例和标题显示为方块。

    Returns:
        str | None: 实际启用的字体名称，未找到则返回 None。
    """
    candidate_fonts = [
        "PingFang SC",
        "Hiragino Sans GB",
        "Heiti SC",
        "STHeiti",
        "Songti SC",
        "Arial Unicode MS",
        "Noto Sans CJK SC",
        "Microsoft YaHei",
        "SimHei",
    ]

    available_fonts = {font.name for font in font_manager.fontManager.ttflist}
    for font_name in candidate_fonts:
        if font_name in available_fonts:
            rcParams["font.sans-serif"] = [font_name]
            rcParams["axes.unicode_minus"] = False
            return font_name

    rcParams["axes.unicode_minus"] = False
    return None


def build_normalized_nav_panel() -> tuple[pd.DataFrame, dict[str, str]]:
    """从后复权本地 CSV 构建每只 ETF 的归一化净值宽表。

    Returns:
        tuple:
            - 归一化净值宽表，索引为 trade_date，列为 ts_code
            - ts_code 到中文名称的映射
    """
    raw_df = load_local_etf_csv(default_post_adjusted_csv_path())
    cleaned_df = clean_etf_data(raw_df)
    close_panel = build_price_panels(cleaned_df)["close"]

    nav_panel = pd.DataFrame(index=close_panel.index)
    name_map = (
        cleaned_df[["ts_code", "name"]]
        .drop_duplicates(subset=["ts_code"])
        .set_index("ts_code")["name"]
        .to_dict()
    )

    for ts_code in close_panel.columns:
        series = close_panel[ts_code].dropna()
        if series.empty:
            continue

        base_value = float(series.iloc[0])
        if base_value <= 0:
            continue

        nav_panel[ts_code] = close_panel[ts_code] / base_value

    nav_panel.index = pd.to_datetime(nav_panel.index.astype(str), format="%Y%m%d", errors="coerce")
    nav_panel = nav_panel.dropna(how="all").sort_index()
    return nav_panel, name_map


def plot_etf_pool_navs() -> None:
    """使用 matplotlib 直接显示 ETF 池的后复权归一化净值曲线。"""
    selected_font = configure_chinese_font()
    nav_panel, name_map = build_normalized_nav_panel()

    plt.figure(figsize=(14, 8))
    for ts_code in nav_panel.columns:
        label = f"{name_map.get(ts_code, ts_code)} ({ts_code})"
        plt.plot(nav_panel.index, nav_panel[ts_code], linewidth=1.6, label=label)

    plt.title("ETF 池后复权归一化净值曲线")
    plt.xlabel("日期")
    plt.ylabel("归一化净值")
    ax = plt.gca()
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    plt.xticks(rotation=45)
    plt.grid(True, linestyle="--", linewidth=0.5, alpha=0.5)
    plt.legend(loc="upper left", bbox_to_anchor=(1.02, 1.0), fontsize=9)
    if selected_font:
        plt.figtext(0.01, 0.01, f"中文字体: {selected_font}", fontsize=9, color="#666666")
    plt.tight_layout()
    plt.show()


def main() -> None:
    """默认直接绘制 ETF 池后复权归一化净值曲线。"""
    plot_etf_pool_navs()


if __name__ == "__main__":
    main()
