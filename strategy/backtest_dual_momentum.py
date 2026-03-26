"""基于本地 ETF CSV 运行双动量回测，并输出结果文件。

本文件负责双动量策略的回测执行层，不定义策略规则本身。
具体规则由 `strategy/dual_momentum_strategy.py` 提供，本文件负责把规则
应用到本地后复权 ETF 历史数据上，生成净值、持仓、交易和逐日诊断结果。

回测执行流程概述：
1. 从本地 CSV 读取 ETF 历史数据，并完成清洗与宽表转换。
2. 调用策略模块预先计算均线、动量、24日涨幅、阶段高点等指标。
3. 按交易日逐日推进，维护当前持仓、持仓成本与组合净值。
4. 每个交易日按以下顺序执行：
   - 先更新当前持仓对应的当日净值变化；
   - 再检查当前持仓是否触发卖出条件；
   - 若出现新的有效候选 ETF，则允许执行换仓；
   - 若当前为空仓且存在有效候选，则执行买入。
5. 最终输出：
   - 净值曲线；
   - 每日持仓状态；
   - 买卖和换仓交易记录；
   - 持仓调仓动作表；
   - 每日策略计算日志；
   - 汇总绩效指标。

默认数据口径：
- 优先使用本地后复权 ETF 数据；
- 若通过参数显式指定其他 CSV，则按传入路径执行回测。
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
from typing import Dict, List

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


@dataclass
class BacktestConfig:
    """与策略规则无关的回测层参数。"""
    initial_capital: float = 1.0
    use_post_adjusted: bool = True
    csv_path: Path | None = None


def run_dual_momentum_backtest(
    strategy_cfg: DualMomentumConfig | None = None,
    backtest_cfg: BacktestConfig | None = None,
) -> Dict[str, pd.DataFrame | dict]:
    """使用清洗后的本地 CSV 数据执行完整双动量回测。

    Returns:
        dict: 包含 `nav`、`positions`、`trades`、`summary` 四类结果。
    """
    strategy_cfg = strategy_cfg or DualMomentumConfig()
    backtest_cfg = backtest_cfg or BacktestConfig()

    # 优先使用后复权数据；若显式指定 csv_path，则以指定路径为准。
    csv_path = backtest_cfg.csv_path or default_backtest_csv_path(use_post_adjusted=backtest_cfg.use_post_adjusted)

    # raw_df 保留本地 CSV 原始内容；cleaned_df 会标出必须跳过的无效 bar。
    raw_df = load_local_etf_csv(csv_path)
    cleaned_df = clean_etf_data(raw_df)
    panels = build_price_panels(cleaned_df)
    metadata = build_symbol_metadata()
    inputs = prepare_strategy_inputs(
        close_panel=panels["close"],
        high_panel=panels["high"],
        valid_panel=panels["valid_bar"],
        cfg=strategy_cfg,
    )

    # trade_dates 是所有宽表共用的交易日历。
    trade_dates = inputs["close"].index.tolist()
    start_index = minimum_start_index(panels["valid_bar"], strategy_cfg)

    # nav 表示单标的持仓模型下的组合净值。
    nav = backtest_cfg.initial_capital
    holding_code: str | None = None
    entry_price: float | None = None

    # 这几张表会直接输出成回测结果文件。
    nav_records: List[dict] = []
    position_records: List[dict] = []
    trade_records: List[dict] = []
    daily_strategy_records: List[dict] = []

    for idx in range(start_index, len(trade_dates)):
        trade_date = trade_dates[idx]
        prev_trade_date = trade_dates[idx - 1]

        # prev_close_row 和 current_close_row 是当前日期前后两天的全市场收盘价快照。
        prev_close_row = inputs["close"].loc[prev_trade_date]
        current_close_row = inputs["close"].loc[trade_date]

        # 只有存在持仓且前后两天价格都有效时，daily_ret 才会非零。
        daily_ret = 0.0
        if holding_code is not None:
            prev_close = prev_close_row.get(holding_code)
            current_close = current_close_row.get(holding_code)
            if pd.notna(prev_close) and prev_close > 0 and pd.notna(current_close) and current_close > 0:
                daily_ret = float((current_close / prev_close) - 1.0)
                nav *= 1.0 + daily_ret

        action = "hold_cash"
        signal_reason = "空仓等待"
        candidate_code, candidate_reason = select_top_candidate(
            trade_date=trade_date,
            inputs=inputs,
            metadata=metadata,
            cfg=strategy_cfg,
        )
        top_rank_row = inputs["ma_gain"].loc[trade_date].dropna().sort_values(ascending=False)
        ranking_text = " | ".join(
            [
                f"{rank}.{metadata[ts_code]['name']}({float(value):.4f})"
                for rank, (ts_code, value) in enumerate(top_rank_row.items(), start=1)
            ]
        )
        top_rank_code = top_rank_row.index[0] if not top_rank_row.empty else None
        top_rank_name = metadata[top_rank_code]["name"] if top_rank_code else ""
        top_rank_momentum = float(top_rank_row.iloc[0]) if not top_rank_row.empty else None
        top_rank_24d_return = inputs["gain_24d"].loc[trade_date, top_rank_code] if top_rank_code else None
        sell_triggered = False
        sell_reason = ""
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

            should_sell, signal_reason = evaluate_sell_signal(
                trade_date=trade_date,
                holding_code=holding_code,
                entry_price=entry_price or 0.0,
                inputs=inputs,
                metadata=metadata,
                cfg=strategy_cfg,
            )
            sell_triggered = should_sell
            sell_reason = signal_reason
            if should_sell:
                trade_records.append(
                    {
                        "trade_date": trade_date,
                        "action": "sell",
                        "name": metadata[holding_code]["name"],
                        "ts_code": holding_code,
                        "price": current_close_row.get(holding_code),
                        "reason": signal_reason,
                    }
                )
                holding_code = None
                entry_price = None
                action = "sell"
            elif candidate_code is not None and candidate_code != holding_code:
                trade_records.append(
                    {
                        "trade_date": trade_date,
                        "action": "sell",
                        "name": metadata[holding_code]["name"],
                        "ts_code": holding_code,
                        "price": current_close_row.get(holding_code),
                        "reason": f"换仓卖出，切换至 {metadata[candidate_code]['name']}",
                    }
                )
                holding_code = None
                entry_price = None
                action = "switch_sell"
                signal_reason = candidate_reason
            else:
                action = "hold_position"

        if holding_code is None and candidate_code is not None:
            buy_price = current_close_row.get(candidate_code)
            if pd.notna(buy_price) and buy_price > 0:
                holding_code = candidate_code
                entry_price = float(buy_price)
                trade_records.append(
                    {
                        "trade_date": trade_date,
                        "action": "buy",
                        "name": metadata[candidate_code]["name"],
                        "ts_code": candidate_code,
                        "price": buy_price,
                        "reason": candidate_reason,
                    }
                )
                action = "buy" if action != "switch_sell" else "switch_buy"
                signal_reason = candidate_reason

        # position_records 记录的是每个交易日信号判断完成后的最终状态。
        position_records.append(
            {
                "trade_date": trade_date,
                "holding_name": metadata[holding_code]["name"] if holding_code else "空仓",
                "holding_ts_code": holding_code or "",
                "entry_price": entry_price if entry_price is not None else 0.0,
                "action": action,
                "reason": signal_reason,
            }
        )
        nav_records.append(
            {
                "trade_date": trade_date,
                "nav": nav,
                "daily_return": daily_ret,
                "holding_ts_code": holding_code or "",
            }
        )
        daily_row = {
            "交易日期": trade_date,
            "当日ETF排名": ranking_text,
            "排名第一ETF名称": top_rank_name,
            "排名第一ETF代码": top_rank_code or "",
            "排名第一ETF动量": top_rank_momentum,
            "排名第一ETF24日涨幅": top_rank_24d_return,
            "买入候选ETF名称": metadata[candidate_code]["name"] if candidate_code else "",
            "买入候选ETF代码": candidate_code or "",
            "买入判断原因": candidate_reason,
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
            "最终动作原因": signal_reason,
        }
        for ts_code, meta in metadata.items():
            daily_row[f"{meta['name']}_收盘价"] = inputs["close"].loc[trade_date, ts_code]
            daily_row[f"{meta['name']}_MA3"] = inputs["ma_short"].loc[trade_date, ts_code]
            daily_row[f"{meta['name']}_MA10"] = inputs["ma_medium"].loc[trade_date, ts_code]
            daily_row[f"{meta['name']}_MA20"] = inputs["ma_long"].loc[trade_date, ts_code]
            daily_row[f"{meta['name']}_动量"] = inputs["ma_gain"].loc[trade_date, ts_code]
            daily_row[f"{meta['name']}_排名"] = (
                int(top_rank_row.index.get_loc(ts_code) + 1) if ts_code in top_rank_row.index else pd.NA
            )
            daily_row[f"{meta['name']}_24日涨幅"] = inputs["gain_24d"].loc[trade_date, ts_code]
            daily_row[f"{meta['name']}_有效K线"] = inputs["valid"].loc[trade_date, ts_code]
        daily_strategy_records.append(daily_row)

    nav_df = pd.DataFrame(nav_records)
    positions_df = pd.DataFrame(position_records)
    trades_df = pd.DataFrame(trade_records)
    daily_strategy_df = pd.DataFrame(daily_strategy_records)
    drawdown_recovery_df = build_drawdown_recovery_periods(nav_df, threshold=0.05)
    summary = summarize_backtest(nav_df=nav_df, trades_df=trades_df)

    return {
        "nav": nav_df,
        "positions": positions_df,
        "trades": trades_df,
        "daily_strategy": daily_strategy_df,
        "drawdown_recovery": drawdown_recovery_df,
        "summary": summary,
        "data_path": str(csv_path),
    }


def summarize_backtest(nav_df: pd.DataFrame, trades_df: pd.DataFrame) -> dict:
    """根据净值曲线和交易记录计算核心回测指标。

    Returns:
        dict: 便于日志输出和文件落地的扁平摘要结果。
    """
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

    nav_series = nav_df["nav"]
    peak = nav_series.cummax()
    drawdown = (nav_series / peak) - 1.0
    trading_days = len(nav_df)
    final_nav = float(nav_series.iloc[-1])
    total_return = final_nav - 1.0
    annual_return = final_nav ** (252 / trading_days) - 1.0 if trading_days > 0 else 0.0
    daily_returns = pd.to_numeric(nav_df["daily_return"], errors="coerce").fillna(0.0)
    daily_std = float(daily_returns.std(ddof=1)) if len(daily_returns) > 1 else 0.0
    annual_volatility = daily_std * (252 ** 0.5) if daily_std > 0 else 0.0
    sharpe_ratio = (
        float(daily_returns.mean()) / daily_std * (252 ** 0.5)
        if daily_std > 0
        else 0.0
    )
    win_rate = calculate_trade_win_rate(trades_df)
    recovery_periods_df = build_drawdown_recovery_periods(nav_df, threshold=0.05)
    recovery_stats = summarize_drawdown_recovery_periods(recovery_periods_df)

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


def calculate_trade_win_rate(trades_df: pd.DataFrame) -> float:
    """按完整买卖对计算交易胜率。"""
    if trades_df.empty:
        return 0.0

    trades = trades_df.copy().reset_index(drop=True)
    completed_returns: list[float] = []
    open_trade: dict | None = None

    for _, row in trades.iterrows():
        action = row.get("action", "")
        if action == "buy":
            open_trade = row.to_dict()
        elif action == "sell" and open_trade is not None:
            buy_price = pd.to_numeric(open_trade.get("price"), errors="coerce")
            sell_price = pd.to_numeric(row.get("price"), errors="coerce")
            if pd.notna(buy_price) and buy_price > 0 and pd.notna(sell_price):
                completed_returns.append(float(sell_price / buy_price - 1.0))
            open_trade = None

    if not completed_returns:
        return 0.0

    wins = sum(ret > 0 for ret in completed_returns)
    return wins / len(completed_returns)


def build_drawdown_recovery_periods(nav_df: pd.DataFrame, threshold: float = 0.05) -> pd.DataFrame:
    """提取历史上回撤超过阈值的区间及恢复时间明细。"""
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


def summarize_drawdown_recovery_periods(periods_df: pd.DataFrame) -> dict:
    """汇总回撤超过阈值区间的恢复统计。"""
    if periods_df.empty:
        return {"count": 0, "avg_recovery_days": 0.0, "max_recovery_days": 0}

    recovered_days = pd.to_numeric(
        periods_df.loc[periods_df["是否已恢复"], "恢复天数"],
        errors="coerce",
    ).dropna()

    return {
        "count": int(len(periods_df)),
        "avg_recovery_days": float(recovered_days.mean()) if not recovered_days.empty else 0.0,
        "max_recovery_days": int(recovered_days.max()) if not recovered_days.empty else 0,
    }


def build_holding_action_log(positions_df: pd.DataFrame) -> pd.DataFrame:
    """整理完整的持仓与调仓动作表，便于人工复核历史信号。"""
    if positions_df.empty:
        return pd.DataFrame(
            columns=[
                "交易日期",
                "动作",
                "动作说明",
                "持仓名称",
                "持仓代码",
                "持仓比例",
                "持仓成本",
            ]
        )

    action_name_map = {
        "buy": "买入",
        "sell": "卖出",
        "switch_sell": "换仓卖出",
        "switch_buy": "换仓买入",
        "hold_position": "持仓继续",
        "hold_cash": "空仓等待",
    }

    action_log_df = positions_df.copy()
    action_log_df = action_log_df[action_log_df["action"].isin(action_name_map.keys())].copy()
    action_log_df["holding_weight"] = action_log_df["holding_ts_code"].apply(lambda code: 1.0 if code else 0.0)
    action_log_df["action_cn"] = action_log_df["action"].map(action_name_map)

    return action_log_df.rename(
        columns={
            "trade_date": "交易日期",
            "action_cn": "动作",
            "reason": "动作说明",
            "holding_name": "持仓名称",
            "holding_ts_code": "持仓代码",
            "holding_weight": "持仓比例",
            "entry_price": "持仓成本",
        }
    )[
        [
            "交易日期",
            "动作",
            "动作说明",
            "持仓名称",
            "持仓代码",
            "持仓比例",
            "持仓成本",
        ]
    ]


def save_backtest_outputs(result: Dict[str, pd.DataFrame | dict], output_dir: Path) -> Path:
    """保存一次回测的净值、持仓、交易和摘要文件。

    Returns:
        Path: 实际接收输出文件的目录。
    """
    output_dir.mkdir(parents=True, exist_ok=True)

    nav_df = result["nav"]
    positions_df = result["positions"]
    trades_df = result["trades"]
    daily_strategy_df = result["daily_strategy"]
    drawdown_recovery_df = result["drawdown_recovery"]
    summary = result["summary"]
    holding_actions_df = build_holding_action_log(positions_df)

    nav_df.to_csv(output_dir / "nav.csv", index=False, encoding="utf-8-sig")
    positions_df.to_csv(output_dir / "positions.csv", index=False, encoding="utf-8-sig")
    trades_df.to_csv(output_dir / "trades.csv", index=False, encoding="utf-8-sig")
    holding_actions_df.to_csv(output_dir / "holding_actions.csv", index=False, encoding="utf-8-sig")
    daily_strategy_df.to_csv(output_dir / "daily_strategy_log.csv", index=False, encoding="utf-8-sig")
    drawdown_recovery_df.to_csv(output_dir / "drawdown_recovery_over_5pct.csv", index=False, encoding="utf-8-sig")

    summary_lines = [
        "双动量策略回测摘要",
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


def resolve_output_dir(relative_path: str = "outputs/dual_momentum_v1") -> Path:
    """选择一个可写的回测输出目录。

    解析顺序：
        1. 优先使用 `ETF_BACKTEST_OUTPUT_DIR` 环境变量。
        2. 其次使用项目相对路径下的输出目录。
        3. 再退回当前工作目录下的输出目录。
        4. 最后退回 `/tmp`，兼容受限环境。
    """
    base_dir = Path(__file__).resolve().parent.parent
    override_root = Path.cwd() / "outputs" / "dual_momentum_v1"
    env_root = Path(os.getenv("ETF_BACKTEST_OUTPUT_DIR", "")).expanduser() if os.getenv("ETF_BACKTEST_OUTPUT_DIR", "").strip() else None

    candidates = []
    if env_root is not None:
        candidates.append(env_root)
    candidates.extend([base_dir / relative_path, override_root, Path("/tmp/etf_rotation_lab") / relative_path])

    for candidate in candidates:
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            return candidate
        except OSError:
            continue

    raise RuntimeError("Unable to create backtest output directory")
