"""执行第二版低回撤双动量 ETF 策略回测，并输出与 V1 类似的结果。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

import pandas as pd

from pipeline.backtest_data import build_price_panels, clean_etf_data, default_backtest_csv_path, load_local_etf_csv
from strategy.dual_momentum_strategy import build_symbol_metadata
from strategy.dual_momentum_strategy_v2 import DualMomentumV2Config, build_v2_trade_date_signal, prepare_v2_inputs


@dataclass
class BacktestV2Config:
    """V2 回测参数。"""

    initial_capital: float = 1.0
    use_post_adjusted: bool = True
    csv_path: Path | None = None


def _positions_to_text(positions: Dict[str, float], metadata: Dict[str, dict], field: str) -> str:
    """把多标的持仓字典转换成便于落表的文本。"""
    if not positions:
        return ""

    values = []
    for ts_code, weight in positions.items():
        if field == "name":
            values.append(metadata[ts_code]["name"])
        elif field == "weight":
            values.append(f"{weight:.2%}")
        else:
            values.append(ts_code)
    return " | ".join(values)


def _build_v2_action_label(previous_positions: Dict[str, float], target_positions: Dict[str, float]) -> str:
    """根据前后仓位变化生成动作标签。"""
    if not previous_positions and not target_positions:
        return "空仓等待"
    if not previous_positions and target_positions:
        return "建仓"
    if previous_positions and not target_positions:
        return "清仓"
    if previous_positions != target_positions:
        return "调仓"
    return "持仓继续"


def _build_v2_trade_records(
    trade_date: str,
    previous_positions: Dict[str, float],
    target_positions: Dict[str, float],
    current_close_row: pd.Series,
    metadata: Dict[str, dict],
) -> List[dict]:
    """生成 V2 的买卖记录。"""
    records: List[dict] = []

    previous_codes = set(previous_positions.keys())
    target_codes = set(target_positions.keys())

    for ts_code in sorted(previous_codes - target_codes):
        records.append(
            {
                "trade_date": trade_date,
                "action": "sell",
                "name": metadata[ts_code]["name"],
                "ts_code": ts_code,
                "weight": previous_positions[ts_code],
                "price": current_close_row.get(ts_code),
            }
        )

    for ts_code in sorted(target_codes - previous_codes):
        records.append(
            {
                "trade_date": trade_date,
                "action": "buy",
                "name": metadata[ts_code]["name"],
                "ts_code": ts_code,
                "weight": target_positions[ts_code],
                "price": current_close_row.get(ts_code),
            }
        )

    return records


def calculate_v2_trade_win_rate(trades_df: pd.DataFrame) -> float:
    """按 ETF 级别的完整买卖对计算 V2 胜率。"""
    if trades_df.empty:
        return 0.0

    trades = trades_df.copy().sort_values(["ts_code", "trade_date"]).reset_index(drop=True)
    open_trades: Dict[str, dict] = {}
    completed_returns: list[float] = []

    for _, row in trades.iterrows():
        action = row["action"]
        ts_code = row["ts_code"]
        price = pd.to_numeric(row["price"], errors="coerce")
        if pd.isna(price) or price <= 0:
            continue

        if action == "buy":
            open_trades[ts_code] = row.to_dict()
        elif action == "sell" and ts_code in open_trades:
            buy_price = pd.to_numeric(open_trades[ts_code]["price"], errors="coerce")
            if pd.notna(buy_price) and buy_price > 0:
                completed_returns.append(float(price / buy_price - 1.0))
            del open_trades[ts_code]

    if not completed_returns:
        return 0.0

    wins = sum(ret > 0 for ret in completed_returns)
    return wins / len(completed_returns)


def build_drawdown_recovery_periods_v2(nav_df: pd.DataFrame, threshold: float = 0.05) -> pd.DataFrame:
    """提取 V2 历史上回撤超过阈值的区间及恢复时间明细。"""
    if nav_df.empty:
        return pd.DataFrame(
            columns=[
                "回撤开始日",
                "开始净值",
                "回撤最低日",
                "最低点净值",
                "最大回撤",
                "恢复日",
                "恢复天数",
                "是否已恢复",
            ]
        )

    work_df = nav_df.copy().reset_index(drop=True)
    work_df["nav"] = pd.to_numeric(work_df["nav"], errors="coerce")

    periods: list[dict] = []
    peak_nav = None
    peak_idx = 0
    in_threshold_drawdown = False
    trough_idx = 0
    trough_nav = None

    for idx, row in work_df.iterrows():
        nav = row["nav"]
        if pd.isna(nav):
            continue

        if peak_nav is None or nav >= peak_nav:
            if in_threshold_drawdown:
                periods.append(
                    {
                        "回撤开始日": work_df.loc[peak_idx, "trade_date"],
                        "开始净值": float(work_df.loc[peak_idx, "nav"]),
                        "回撤最低日": work_df.loc[trough_idx, "trade_date"],
                        "最低点净值": float(work_df.loc[trough_idx, "nav"]),
                        "最大回撤": float(trough_nav / peak_nav - 1.0),
                        "恢复日": row["trade_date"],
                        "恢复天数": int(idx - peak_idx),
                        "是否已恢复": True,
                    }
                )
                in_threshold_drawdown = False

            peak_nav = float(nav)
            peak_idx = idx
            trough_idx = idx
            trough_nav = float(nav)
            continue

        current_drawdown = float(nav / peak_nav - 1.0)
        if trough_nav is None or nav < trough_nav:
            trough_nav = float(nav)
            trough_idx = idx

        if current_drawdown <= -threshold:
            in_threshold_drawdown = True

    if in_threshold_drawdown and peak_nav is not None and trough_nav is not None:
        periods.append(
            {
                "回撤开始日": work_df.loc[peak_idx, "trade_date"],
                "开始净值": float(work_df.loc[peak_idx, "nav"]),
                "回撤最低日": work_df.loc[trough_idx, "trade_date"],
                "最低点净值": float(work_df.loc[trough_idx, "nav"]),
                "最大回撤": float(trough_nav / peak_nav - 1.0),
                "恢复日": "",
                "恢复天数": pd.NA,
                "是否已恢复": False,
            }
        )

    return pd.DataFrame(periods)


def summarize_drawdown_recovery_periods_v2(periods_df: pd.DataFrame) -> dict:
    """汇总回撤超过阈值区间的恢复统计。"""
    if periods_df.empty:
        return {"count": 0, "avg_recovery_days": 0.0, "max_recovery_days": 0}

    recovered_days = pd.to_numeric(periods_df.loc[periods_df["是否已恢复"], "恢复天数"], errors="coerce").dropna()
    return {
        "count": int(len(periods_df)),
        "avg_recovery_days": float(recovered_days.mean()) if not recovered_days.empty else 0.0,
        "max_recovery_days": int(recovered_days.max()) if not recovered_days.empty else 0,
    }


def summarize_v2_backtest(nav_df: pd.DataFrame, trades_df: pd.DataFrame) -> dict:
    """计算 V2 回测摘要指标。"""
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


def run_dual_momentum_v2_backtest(
    strategy_cfg: DualMomentumV2Config | None = None,
    backtest_cfg: BacktestV2Config | None = None,
) -> Dict[str, pd.DataFrame | dict]:
    """运行 V2 双动量回测。"""
    strategy_cfg = strategy_cfg or DualMomentumV2Config()
    backtest_cfg = backtest_cfg or BacktestV2Config()

    csv_path = backtest_cfg.csv_path or default_backtest_csv_path(use_post_adjusted=backtest_cfg.use_post_adjusted)
    raw_df = load_local_etf_csv(csv_path)
    cleaned_df = clean_etf_data(raw_df)
    panels = build_price_panels(cleaned_df)
    metadata = build_symbol_metadata()
    inputs = prepare_v2_inputs(
        close_panel=panels["close"],
        high_panel=panels["high"],
        valid_panel=panels["valid_bar"],
        cfg=strategy_cfg,
    )

    trade_dates = inputs["close"].index.tolist()
    start_index = max(strategy_cfg.ma_long_window, strategy_cfg.lookback_gain_window, strategy_cfg.volatility_window) - 1

    nav = backtest_cfg.initial_capital
    current_positions: Dict[str, float] = {}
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
        signal = build_v2_trade_date_signal(
            trade_date=trade_date,
            inputs=inputs,
            current_positions=current_positions,
            metadata=metadata,
            cfg=strategy_cfg,
        )

        target_codes = signal["目标持仓代码"].split(" | ") if signal["目标持仓代码"] else []
        target_weights_text = signal["目标持仓权重"].split(" | ") if signal["目标持仓权重"] else []
        target_positions: Dict[str, float] = {}
        for code, weight_text in zip(target_codes, target_weights_text):
            target_positions[code] = float(weight_text.rstrip("%")) / 100.0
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

        nav_records.append(
            {
                "trade_date": trade_date,
                "nav": nav,
                "daily_return": daily_return,
            }
        )
        signal["最终动作"] = action
        signal_records.append(signal)
        position_records.append(
            {
                "trade_date": trade_date,
                "holding_names": _positions_to_text(current_positions, metadata, "name") or "空仓",
                "holding_codes": _positions_to_text(current_positions, metadata, "code"),
                "holding_weights": _positions_to_text(current_positions, metadata, "weight"),
                "action": action,
            }
        )

    nav_df = pd.DataFrame(nav_records)
    daily_signal_df = pd.DataFrame(signal_records)
    positions_df = pd.DataFrame(position_records)
    trades_df = pd.DataFrame(trade_records)
    drawdown_recovery_df = build_drawdown_recovery_periods_v2(nav_df, threshold=0.05)
    summary = summarize_v2_backtest(nav_df, trades_df)

    return {
        "nav": nav_df,
        "daily_signal": daily_signal_df,
        "positions": positions_df,
        "trades": trades_df,
        "drawdown_recovery": drawdown_recovery_df,
        "summary": summary,
        "data_path": str(csv_path),
    }


def save_v2_outputs(result: Dict[str, pd.DataFrame | dict], output_dir: Path) -> Path:
    """保存 V2 回测输出文件。"""
    output_dir.mkdir(parents=True, exist_ok=True)

    result["nav"].to_csv(output_dir / "nav.csv", index=False, encoding="utf-8-sig")
    result["daily_signal"].to_csv(output_dir / "daily_signal.csv", index=False, encoding="utf-8-sig")
    result["positions"].to_csv(output_dir / "positions.csv", index=False, encoding="utf-8-sig")
    result["trades"].to_csv(output_dir / "trades.csv", index=False, encoding="utf-8-sig")
    result["drawdown_recovery"].to_csv(output_dir / "drawdown_recovery_over_5pct.csv", index=False, encoding="utf-8-sig")

    summary = result["summary"]
    summary_lines = [
        "双动量策略V2回测摘要",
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
