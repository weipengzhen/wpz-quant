"""按 ETF 名称绘制单只 ETF 的归一化净值曲线。"""

from __future__ import annotations

import matplotlib.pyplot as plt
import pandas as pd

from pipeline.backtest_data import build_price_panels, clean_etf_data, load_local_etf_csv


def build_single_etf_nav(etf_name: str) -> pd.DataFrame:
    """根据 ETF 名称构建单只 ETF 的归一化净值序列。

    Args:
        etf_name: `config/etf_pool.py` 中定义的 ETF 名称，例如 `红利`。

    Returns:
        pd.DataFrame: 包含 `trade_date` 和 `nav` 两列的净值数据。
    """
    raw_df = load_local_etf_csv()
    cleaned_df = clean_etf_data(raw_df)
    close_panel = build_price_panels(cleaned_df)["close"]

    name_map = (
        cleaned_df[["ts_code", "name"]]
        .drop_duplicates(subset=["ts_code"])
        .set_index("name")["ts_code"]
        .to_dict()
    )

    if etf_name not in name_map:
        raise ValueError(f"未找到 ETF 名称: {etf_name}")

    ts_code = name_map[etf_name]
    series = close_panel[ts_code].dropna()
    if series.empty:
        raise ValueError(f"{etf_name} 没有有效收盘价数据")

    base_value = float(series.iloc[0])
    if base_value <= 0:
        raise ValueError(f"{etf_name} 首个有效收盘价非法: {base_value}")

    nav_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(series.index.astype(str), format="%Y%m%d", errors="coerce"),
            "nav": series / base_value,
        }
    ).dropna(subset=["trade_date"])

    return nav_df.reset_index(drop=True)


def plot_single_etf_nav(etf_name: str) -> None:
    """使用 matplotlib 直接显示单只 ETF 的归一化净值曲线。"""
    nav_df = build_single_etf_nav(etf_name)

    plt.figure(figsize=(12, 6))
    plt.plot(nav_df["trade_date"], nav_df["nav"], linewidth=1.8, color="#1f77b4")
    plt.title(f"{etf_name} 归一化净值曲线")
    plt.xlabel("日期")
    plt.ylabel("净值")
    plt.grid(True, linestyle="--", linewidth=0.5, alpha=0.5)
    plt.tight_layout()
    plt.show()


def main() -> None:
    """默认绘制红利 ETF 的归一化净值曲线。"""
    plot_single_etf_nav("有色")


if __name__ == "__main__":
    main()
