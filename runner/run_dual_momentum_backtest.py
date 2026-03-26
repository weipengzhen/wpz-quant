"""运行第一版双动量回测的命令行入口。"""

from __future__ import annotations

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib import font_manager, rcParams
import pandas as pd

from strategy.backtest_dual_momentum import run_dual_momentum_backtest, resolve_output_dir, save_backtest_outputs


def configure_chinese_font() -> None:
    """配置 matplotlib 中文字体，避免标题和坐标轴乱码。"""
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


def plot_nav_curve(nav_df: pd.DataFrame) -> None:
    """直接显示本次回测的净值曲线。"""
    configure_chinese_font()

    plot_df = nav_df.copy()
    plot_df["trade_date"] = pd.to_datetime(plot_df["trade_date"], format="%Y%m%d", errors="coerce")
    plot_df = plot_df.dropna(subset=["trade_date"])

    plt.figure(figsize=(12, 6))
    plt.plot(plot_df["trade_date"], plot_df["nav"], linewidth=1.8, color="#1f77b4")
    plt.title("双动量策略净值曲线")
    plt.xlabel("日期")
    plt.ylabel("净值")
    ax = plt.gca()
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    plt.xticks(rotation=45)
    plt.grid(True, linestyle="--", linewidth=0.5, alpha=0.5)
    plt.tight_layout()
    plt.show()


def print_recent_position_changes(positions_df: pd.DataFrame, limit: int = 3) -> None:
    """打印最近几次持仓变化，包括持仓品种和持仓比例。"""
    if positions_df.empty:
        print("\n最近持仓变化: 无数据")
        return

    changes = positions_df.copy()
    previous_code = changes["holding_ts_code"].shift(1).fillna("")
    current_code = changes["holding_ts_code"].fillna("")
    changes = changes[current_code != previous_code]
    changes = changes.tail(limit)

    if changes.empty:
        print("\n最近持仓变化: 无变化记录")
        return

    print(f"\n最近{len(changes)}次持仓变化:")
    for _, row in changes.iterrows():
        weight_text = "100%" if row["holding_ts_code"] else "0%"
        print(
            f"- 日期: {row['trade_date']} | 持仓: {row['holding_name']} | "
            f"代码: {row['holding_ts_code'] or '-'} | 比例: {weight_text} | 动作: {row['action']}"
        )


def print_recent_drawdown_recoveries(drawdown_df: pd.DataFrame, limit: int = 5) -> None:
    """打印最近几段超过 5% 的回撤及恢复情况。"""
    if drawdown_df.empty:
        print("\n超过5%的回撤恢复记录: 无数据")
        return

    preview_df = drawdown_df.tail(limit)
    print(f"\n最近{len(preview_df)}段超过5%的回撤:")
    print(preview_df.to_string(index=False))


def main() -> None:
    """执行回测、保存结果，并打印核心摘要。"""
    result = run_dual_momentum_backtest()
    output_dir = resolve_output_dir()
    save_backtest_outputs(result, output_dir)
    plot_nav_curve(result["nav"])

    summary = result["summary"]
    print(f"数据源: {result['data_path']}")
    print("双动量策略回测完成。")
    print(f"输出目录: {output_dir}")
    print(f"持仓动作表: {output_dir / 'holding_actions.csv'}")
    print(f"每日策略日志: {output_dir / 'daily_strategy_log.csv'}")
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
    print_recent_position_changes(result["positions"])
    print_recent_drawdown_recoveries(result["drawdown_recovery"])


if __name__ == "__main__":
    main()
