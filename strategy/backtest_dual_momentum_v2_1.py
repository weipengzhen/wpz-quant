"""执行第三版更保守的双动量 ETF 策略回测。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

import pandas as pd

from pipeline.backtest_data import build_price_panels, clean_etf_data, default_backtest_csv_path, load_local_etf_csv
from strategy.backtest_dual_momentum_v2 import (
    _build_v2_action_label,
    _build_v2_trade_records,
    _positions_to_text,
    build_drawdown_recovery_periods_v2,
    calculate_v2_trade_win_rate,
    summarize_drawdown_recovery_periods_v2,
)
from strategy.dual_momentum_strategy import build_symbol_metadata
from strategy.dual_momentum_strategy_v2_1 import (
    DualMomentumV21Config,
    apply_v21_risk_controls,
    build_v21_trade_date_signal,
    prepare_v21_inputs,
)


@dataclass
class BacktestV21Config:
    """V2.1 回测参数。"""

    initial_capital: float = 1.0
    use_post_adjusted: bool = True
    csv_path: Path | None = None


def summarize_v21_backtest(nav_df: pd.DataFrame, trades_df: pd.DataFrame) -> dict:
    """计算 V2.1 回测摘要指标。"""
    if nav_df.empty:
        return {
            "start_date": "",
            "end_date": "",
            "trading_days": 0,
            "buy_count": 0,
            "sell_count": 0,
            "final_nav": 1.0,
            "total_return": 0.0,
            "annual_return": 0.0,
            "max_drawdown": 0.0,
            "win_rate": 0.0,
            "sharpe_ratio": 0.0,
            "annual_volatility": 0.0,
            "drawdown_over_5pct_count": 0,
            "avg_recovery_days_over_5pct": 0.0,
            "max_recovery_days_over_5pct": 0,
        }

    nav_series = pd.to_numeric(nav_df["nav"], errors="coerce")
    peak = nav_series.cummax()
    drawdown = (nav_series / peak) - 1.0
    trading_days = len(nav_df)
    final_nav = float(nav_series.iloc[-1])
    total_return = final_nav - 1.0
    annual_return = final_nav ** (252 / trading_days) - 1.0 if trading_days > 0 else 0.0
    daily_returns = pd.to_numeric(nav_df["daily_return"], errors="coerce").fillna(0.0)
    daily_std = float(daily_returns.std(ddof=1)) if len(daily_returns) > 1 else 0.0
    annual_volatility = daily_std * (252 ** 0.5) if daily_std > 0 else 0.0
    sharpe_ratio = float(daily_returns.mean()) / daily_std * (252 ** 0.5) if daily_std > 0 else 0.0
    win_rate = calculate_v2_trade_win_rate(trades_df)
    recovery_periods_df = build_drawdown_recovery_periods_v2(nav_df, threshold=0.05)
    recovery_stats = summarize_drawdown_recovery_periods_v2(recovery_periods_df)

    return {
        "start_date": nav_df["trade_date"].iloc[0],
        "end_date": nav_df["trade_date"].iloc[-1],
        "trading_days": trading_days,
        "buy_count": int((trades_df["action"] == "buy").sum()) if not trades_df.empty else 0,
        "sell_count": int((trades_df["action"] == "sell").sum()) if not trades_df.empty else 0,
        "final_nav": final_nav,
        "total_return": total_return,
        "annual_return": annual_return,
        "max_drawdown": float(drawdown.min()) if not drawdown.empty else 0.0,
        "win_rate": win_rate,
        "sharpe_ratio": sharpe_ratio,
        "annual_volatility": annual_volatility,
        "drawdown_over_5pct_count": recovery_stats["count"],
        "avg_recovery_days_over_5pct": recovery_stats["avg_recovery_days"],
        "max_recovery_days_over_5pct": recovery_stats["max_recovery_days"],
    }


def run_dual_momentum_v21_backtest(
    strategy_cfg: DualMomentumV21Config | None = None,
    backtest_cfg: BacktestV21Config | None = None,
) -> Dict[str, pd.DataFrame | dict]:
    """运行 V2.1 双动量回测。"""
    strategy_cfg = strategy_cfg or DualMomentumV21Config()
    backtest_cfg = backtest_cfg or BacktestV21Config()

    csv_path = backtest_cfg.csv_path or default_backtest_csv_path(use_post_adjusted=backtest_cfg.use_post_adjusted)
    raw_df = load_local_etf_csv(csv_path)
    cleaned_df = clean_etf_data(raw_df)
    panels = build_price_panels(cleaned_df)
    metadata = build_symbol_metadata()
    inputs = prepare_v21_inputs(
        close_panel=panels["close"],
        high_panel=panels["high"],
        valid_panel=panels["valid_bar"],
        cfg=strategy_cfg,
    )

    trade_dates = inputs["close"].index.tolist()
    start_index = max(
        strategy_cfg.ma_long_window,
        strategy_cfg.lookback_gain_window,
        strategy_cfg.volatility_window,
        strategy_cfg.confirmation_days,
    ) - 1

    nav = backtest_cfg.initial_capital
    current_positions: Dict[str, float] = {}
    cooldown_tracker: Dict[str, int] = {}
    peak_close_tracker: Dict[str, float] = {}
    nav_records: List[dict] = []
    signal_records: List[dict] = []
    position_records: List[dict] = []
    trade_records: List[dict] = []

    for idx in range(start_index, len(trade_dates)):
        trade_date = trade_dates[idx]
        prev_trade_date = trade_dates[idx - 1]
        current_close_row = inputs["close"].loc[trade_date]

        daily_return = 0.0
        for ts_code, weight in current_positions.items():
            prev_close = inputs["close"].loc[prev_trade_date, ts_code]
            current_close = current_close_row.get(ts_code)
            if pd.notna(prev_close) and prev_close > 0 and pd.notna(current_close) and current_close > 0:
                daily_return += weight * float(current_close / prev_close - 1.0)
        nav *= 1.0 + daily_return

        previous_positions = dict(current_positions)
        signal = build_v21_trade_date_signal(
            trade_date=trade_date,
            inputs=inputs,
            current_positions=current_positions,
            cooldown_tracker=cooldown_tracker,
            metadata=metadata,
            cfg=strategy_cfg,
        )

        target_codes = signal["目标持仓代码"].split(" | ") if signal["目标持仓代码"] else []
        target_weights_text = signal["目标持仓权重"].split(" | ") if signal["目标持仓权重"] else []
        target_positions: Dict[str, float] = {}
        for code, weight_text in zip(target_codes, target_weights_text):
            target_positions[code] = float(weight_text.rstrip("%")) / 100.0

        adjusted_positions, risk_notes = apply_v21_risk_controls(
            trade_date=trade_date,
            inputs=inputs,
            current_positions=current_positions,
            target_positions=target_positions,
            peak_close_tracker=peak_close_tracker,
            metadata=metadata,
            cfg=strategy_cfg,
        )
        target_positions = adjusted_positions

        exited_codes = set(previous_positions.keys()) - set(target_positions.keys())
        for ts_code in exited_codes:
            cooldown_tracker[ts_code] = strategy_cfg.cooldown_days

        current_positions = target_positions

        action = _build_v2_action_label(previous_positions, current_positions)
        trade_records.extend(
            _build_v2_trade_records(
                trade_date=trade_date,
                previous_positions=previous_positions,
                target_positions=current_positions,
                current_close_row=current_close_row,
                metadata=metadata,
            )
        )

        nav_records.append({"trade_date": trade_date, "nav": nav, "daily_return": daily_return})
        signal["最终动作"] = action
        signal["风控触发说明"] = " | ".join(risk_notes)
        signal_records.append(signal)
        position_records.append(
            {
                "trade_date": trade_date,
                "holding_names": _positions_to_text(current_positions, metadata, "name") or "空仓",
                "holding_codes": _positions_to_text(current_positions, metadata, "code"),
                "holding_weights": _positions_to_text(current_positions, metadata, "weight"),
                "cash_weight": max(0.0, 1.0 - sum(current_positions.values())),
                "action": action,
            }
        )

        for ts_code in list(peak_close_tracker.keys()):
            if ts_code not in current_positions:
                del peak_close_tracker[ts_code]

        for ts_code in current_positions:
            close_value = current_close_row.get(ts_code)
            if pd.notna(close_value) and close_value > 0:
                peak_close_tracker[ts_code] = max(peak_close_tracker.get(ts_code, float(close_value)), float(close_value))

        cooldown_tracker = {ts_code: days - 1 for ts_code, days in cooldown_tracker.items() if days - 1 > 0}

    nav_df = pd.DataFrame(nav_records)
    daily_signal_df = pd.DataFrame(signal_records)
    positions_df = pd.DataFrame(position_records)
    trades_df = pd.DataFrame(trade_records)
    drawdown_recovery_df = build_drawdown_recovery_periods_v2(nav_df, threshold=0.05)
    summary = summarize_v21_backtest(nav_df, trades_df)

    return {
        "nav": nav_df,
        "daily_signal": daily_signal_df,
        "positions": positions_df,
        "trades": trades_df,
        "drawdown_recovery": drawdown_recovery_df,
        "summary": summary,
        "data_path": str(csv_path),
    }


def save_v21_outputs(result: Dict[str, pd.DataFrame | dict], output_dir: Path) -> Path:
    """保存 V2.1 回测输出文件。"""
    output_dir.mkdir(parents=True, exist_ok=True)
    result["nav"].to_csv(output_dir / "nav.csv", index=False, encoding="utf-8-sig")
    result["daily_signal"].to_csv(output_dir / "daily_signal.csv", index=False, encoding="utf-8-sig")
    result["positions"].to_csv(output_dir / "positions.csv", index=False, encoding="utf-8-sig")
    result["trades"].to_csv(output_dir / "trades.csv", index=False, encoding="utf-8-sig")
    result["drawdown_recovery"].to_csv(output_dir / "drawdown_recovery_over_5pct.csv", index=False, encoding="utf-8-sig")

    summary = result["summary"]
    summary_lines = [
        "双动量策略V2.1回测摘要",
        f"开始日期: {summary['start_date']}",
        f"结束日期: {summary['end_date']}",
        f"交易日数量: {summary['trading_days']}",
        f"买入次数: {summary['buy_count']}",
        f"卖出次数: {summary['sell_count']}",
        f"最终净值: {summary['final_nav']:.6f}",
        f"总收益率: {summary['total_return']:.6%}",
        f"年化收益率: {summary['annual_return']:.6%}",
        f"最大回撤: {summary['max_drawdown']:.6%}",
        f"胜率: {summary['win_rate']:.6%}",
        f"夏普率: {summary['sharpe_ratio']:.6f}",
        f"年化波动率: {summary['annual_volatility']:.6%}",
        f"超过5%回撤次数: {summary['drawdown_over_5pct_count']}",
        f"超过5%回撤平均恢复天数: {summary['avg_recovery_days_over_5pct']:.2f}",
        f"超过5%回撤最大恢复天数: {summary['max_recovery_days_over_5pct']}",
    ]
    (output_dir / "summary.txt").write_text("\n".join(summary_lines), encoding="utf-8")
    return output_dir
