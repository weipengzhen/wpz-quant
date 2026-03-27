"""读取本地后复权 ETF 数据，计算指定日期的双动量策略结果。默认是今天"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta

import pandas as pd

from pipeline.backtest_data import build_price_panels, clean_etf_data, default_backtest_csv_path, load_local_etf_csv
from pipeline.data_loader import remote_trade_date_available, update_local_etf_csvs
from strategy.dual_momentum_strategy import (
    DualMomentumConfig,
    build_symbol_metadata,
    calculate_trade_date_signal,
    prepare_strategy_inputs,
)


def build_signal_for_trade_date(
    trade_date: str,
    current_holding_code: str | None = None,
    entry_price: float | None = None,
) -> dict:
    """基于本地后复权 CSV 计算指定交易日的策略结果。"""
    csv_path = default_backtest_csv_path(use_post_adjusted=True)
    raw_df = load_local_etf_csv(csv_path)
    if trade_date not in raw_df["trade_date"].astype(str).values:
        if not remote_trade_date_available(trade_date):
            raise ValueError(f"远程接口中不存在交易日 {trade_date} 的 ETF 数据，无法计算当天信号")

        update_result = update_local_etf_csvs(start_date=trade_date, end_date=trade_date)
        print(update_result["message"])
        raw_df = load_local_etf_csv(csv_path)
        if trade_date not in raw_df["trade_date"].astype(str).values:
            raise ValueError(f"远程接口已存在交易日 {trade_date}，但本地 CSV 更新后仍缺失该日期")

    cleaned_df = clean_etf_data(raw_df)
    panels = build_price_panels(cleaned_df)
    cfg = DualMomentumConfig()
    metadata = build_symbol_metadata()
    inputs = prepare_strategy_inputs(
        close_panel=panels["close"],
        high_panel=panels["high"],
        valid_panel=panels["valid_bar"],
        cfg=cfg,
    )
    return calculate_trade_date_signal(
        trade_date=trade_date,
        inputs=inputs,
        metadata=metadata,
        cfg=cfg,
        current_holding_code=current_holding_code,
        entry_price=entry_price,
    )


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(description="计算指定日期的双动量策略结果")
    parser.add_argument("--date", default=(datetime.now() - timedelta(days=1)).strftime("%Y%m%d"), help="交易日期，格式如 20260325，默认使用前一天数据")
    parser.add_argument("--holding-code", default="", help="当前持仓代码，可选")
    parser.add_argument("--entry-price", type=float, default=0.0, help="当前持仓成本价，可选")
    return parser.parse_args()


def main() -> None:
    """打印指定日期的策略结果。"""
    args = parse_args()
    result = build_signal_for_trade_date(
        trade_date=str(args.date),
        current_holding_code=args.holding_code or None,
        entry_price=args.entry_price if args.entry_price > 0 else None,
    )

    result_df = pd.DataFrame([result])
    print(result_df.to_string(index=False))


if __name__ == "__main__":
    main()
