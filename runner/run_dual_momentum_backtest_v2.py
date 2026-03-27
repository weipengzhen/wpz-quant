"""运行第二版低回撤双动量策略回测。"""

from __future__ import annotations

from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib import font_manager, rcParams
import pandas as pd

from strategy.backtest_dual_momentum_v2 import run_dual_momentum_v2_backtest, save_v2_outputs


def configure_chinese_font() -> None:
    """配置 matplotlib 中文字体。"""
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
            return

    rcParams["axes.unicode_minus"] = False


def resolve_output_dir() -> Path:
    """返回 V2 回测输出目录。"""
    return Path(__file__).resolve().parent.parent / "outputs" / "dual_momentum_v2"
def plot_nav_curve(nav_df: pd.DataFrame) -> None:
    """显示 V2 净值曲线。"""
    configure_chinese_font()

    plot_df = nav_df.copy()
    plot_df["trade_date"] = pd.to_datetime(plot_df["trade_date"], format="%Y%m%d", errors="coerce")
    plot_df = plot_df.dropna(subset=["trade_date"])

    plt.figure(figsize=(12, 6))
    plt.plot(plot_df["trade_date"], plot_df["nav"], linewidth=1.8, color="#d62728")
    plt.title("双动量策略V2净值曲线")
    plt.xlabel("日期")
    plt.ylabel("净值")
    ax = plt.gca()
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    plt.xticks(rotation=45)
    plt.grid(True, linestyle="--", linewidth=0.5, alpha=0.5)
    plt.tight_layout()
    plt.show()


def main() -> None:
    """执行 V2 回测并保存结果。"""
    result = run_dual_momentum_v2_backtest()
    output_dir = resolve_output_dir()
    save_v2_outputs(result, output_dir)
    plot_nav_curve(result["nav"])

    nav_df = result["nav"]
    summary = result["summary"]

    print(f"数据源: {result['data_path']}")
    print("双动量策略V2回测完成。")
    print(f"输出目录: {output_dir}")
    print(f"净值文件: {output_dir / 'nav.csv'}")
    print(f"每日信号文件: {output_dir / 'daily_signal.csv'}")
    print(f"持仓文件: {output_dir / 'positions.csv'}")
    print(f"交易文件: {output_dir / 'trades.csv'}")
    print(f"回撤恢复明细: {output_dir / 'drawdown_recovery_over_5pct.csv'}")
    print(f"开始日期: {summary['start_date']}")
    print(f"结束日期: {summary['end_date']}")
    print(f"交易日数量: {summary['trading_days']}")
    print(f"买入次数: {summary['buy_count']}")
    print(f"卖出次数: {summary['sell_count']}")
    print(f"最终净值: {summary['final_nav']:.6f}")
    print(f"总收益率: {summary['total_return']:.2%}")
    print(f"年化收益率: {summary['annual_return']:.2%}")
    print(f"最大回撤: {summary['max_drawdown']:.2%}")
    print(f"胜率: {summary['win_rate']:.2%}")
    print(f"夏普率: {summary['sharpe_ratio']:.4f}")
    print(f"年化波动率: {summary['annual_volatility']:.2%}")
    print(f"超过5%回撤次数: {summary['drawdown_over_5pct_count']}")
    print(f"超过5%回撤平均恢复天数: {summary['avg_recovery_days_over_5pct']:.2f}")
    print(f"超过5%回撤最大恢复天数: {summary['max_recovery_days_over_5pct']}")


if __name__ == "__main__":
    main()
