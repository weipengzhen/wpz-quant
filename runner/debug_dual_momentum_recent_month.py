"""输出最近一个月的双动量策略逐日诊断表，便于人工核查信号。"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pandas as pd

from pipeline.backtest_data import build_price_panels, clean_etf_data, default_backtest_csv_path, load_local_etf_csv
from strategy.dual_momentum_strategy import (
    DualMomentumConfig,
    build_symbol_metadata,
    evaluate_sell_signal,
    minimum_start_index,
    prepare_strategy_inputs,
    select_top_candidate,
)


def build_recent_month_debug_df() -> pd.DataFrame:
    """构建最近一个月的逐日调试数据。"""
    cfg = DualMomentumConfig()
    metadata = build_symbol_metadata()
    csv_path = default_backtest_csv_path(use_post_adjusted=True)

    raw_df = load_local_etf_csv(csv_path)
    cleaned_df = clean_etf_data(raw_df)
    panels = build_price_panels(cleaned_df)
    inputs = prepare_strategy_inputs(
        close_panel=panels["close"],
        high_panel=panels["high"],
        valid_panel=panels["valid_bar"],
        cfg=cfg,
    )

    trade_dates = inputs["close"].index.tolist()
    start_index = minimum_start_index(panels["valid_bar"], cfg)

    if not trade_dates:
        return pd.DataFrame()

    end_dt = pd.to_datetime(trade_dates[-1], format="%Y%m%d")
    start_dt = end_dt - timedelta(days=31)

    holding_code: str | None = None
    entry_price: float | None = None
    rows: list[dict] = []

    for idx in range(start_index, len(trade_dates)):
        trade_date = trade_dates[idx]
        trade_dt = pd.to_datetime(trade_date, format="%Y%m%d")

        ma_gain_row = inputs["ma_gain"].loc[trade_date].dropna().sort_values(ascending=False)
        top_rank_code = ma_gain_row.index[0] if not ma_gain_row.empty else None
        top_rank_name = metadata[top_rank_code]["name"] if top_rank_code else ""
        top_rank_gain = float(ma_gain_row.iloc[0]) if not ma_gain_row.empty else None
        top_rank_24d = inputs["gain_24d"].loc[trade_date, top_rank_code] if top_rank_code else None

        buy_candidate_code, buy_reason = select_top_candidate(
            trade_date=trade_date,
            inputs=inputs,
            metadata=metadata,
            cfg=cfg,
        )

        sell_reason = ""
        sell_triggered = False
        drawdown_value = None
        deviation_value = None
        total_loss_value = None

        if holding_code is not None:
            close_value = inputs["close"].loc[trade_date, holding_code]
            rolling_high = inputs["rolling_high"].loc[trade_date, holding_code]
            deviation_value = inputs["deviation"].loc[trade_date, holding_code]
            if pd.notna(close_value) and pd.notna(rolling_high) and rolling_high > 0:
                drawdown_value = float((close_value / rolling_high) - 1.0)
            if entry_price and entry_price > 0 and pd.notna(close_value):
                total_loss_value = float((close_value / entry_price) - 1.0)

            sell_triggered, sell_reason = evaluate_sell_signal(
                trade_date=trade_date,
                holding_code=holding_code,
                entry_price=entry_price or 0.0,
                inputs=inputs,
                metadata=metadata,
                cfg=cfg,
            )

        action = "hold_cash"
        action_reason = "空仓等待"

        if holding_code is not None:
            if sell_triggered:
                action = "sell"
                action_reason = sell_reason
                holding_code = None
                entry_price = None
            elif buy_candidate_code is not None and buy_candidate_code != holding_code:
                action = "switch_sell"
                action_reason = f"换仓至 {metadata[buy_candidate_code]['name']}"
                holding_code = None
                entry_price = None
            else:
                action = "hold_position"
                action_reason = sell_reason

        if holding_code is None and buy_candidate_code is not None:
            buy_price = inputs["close"].loc[trade_date, buy_candidate_code]
            if pd.notna(buy_price) and buy_price > 0:
                holding_code = buy_candidate_code
                entry_price = float(buy_price)
                action = "buy" if action != "switch_sell" else "switch_buy"
                action_reason = buy_reason

        if trade_dt >= start_dt:
            row = {
                "交易日期": trade_date,
                "排名第一ETF名称": top_rank_name,
                "排名第一ETF代码": top_rank_code or "",
                "排名第一ETF动量": top_rank_gain,
                "排名第一ETF24日涨幅": top_rank_24d,
                "买入候选ETF名称": metadata[buy_candidate_code]["name"] if buy_candidate_code else "",
                "买入候选ETF代码": buy_candidate_code or "",
                "买入判断原因": buy_reason,
                "动作后持仓名称": metadata[holding_code]["name"] if holding_code else "空仓",
                "动作后持仓代码": holding_code or "",
                "动作后持仓比例": 1.0 if holding_code else 0.0,
                "动作后持仓成本": entry_price if entry_price is not None else 0.0,
                "持仓时回撤值": drawdown_value,
                "持仓时均线偏离值": deviation_value,
                "持仓时盈亏比": total_loss_value,
                "是否触发卖出": sell_triggered,
                "卖出判断原因": sell_reason,
                "最终动作": action,
                "最终动作原因": action_reason,
            }

            for ts_code, meta in metadata.items():
                row[f"{meta['name']}_收盘价"] = inputs["close"].loc[trade_date, ts_code]
                row[f"{meta['name']}_MA3"] = inputs["ma_short"].loc[trade_date, ts_code]
                row[f"{meta['name']}_MA10"] = inputs["ma_medium"].loc[trade_date, ts_code]
                row[f"{meta['name']}_MA20"] = inputs["ma_long"].loc[trade_date, ts_code]
                row[f"{meta['name']}_动量"] = inputs["ma_gain"].loc[trade_date, ts_code]
                row[f"{meta['name']}_24日涨幅"] = inputs["gain_24d"].loc[trade_date, ts_code]
                row[f"{meta['name']}_有效K线"] = inputs["valid"].loc[trade_date, ts_code]
            rows.append(row)

    return pd.DataFrame(rows)


def main() -> None:
    """输出最近一个月的策略调试数据。"""
    debug_df = build_recent_month_debug_df()
    if debug_df.empty:
        print("最近一个月没有可输出的调试数据。")
        return

    output_path = Path(__file__).resolve().parent.parent / "data" / "dual_momentum_recent_month_debug.csv"
    debug_df.to_csv(output_path, index=False, encoding="utf-8-sig")

    print(f"已生成最近一个月策略诊断表: {output_path}")
    print("\n最近5个交易日摘要:")
    preview_columns = [
        "交易日期",
        "排名第一ETF名称",
        "排名第一ETF动量",
        "排名第一ETF24日涨幅",
        "动作后持仓名称",
        "动作后持仓比例",
        "最终动作",
        "最终动作原因",
    ]
    print(debug_df[preview_columns].tail(5).to_string(index=False))


if __name__ == "__main__":
    main()
