"""实现第三版更保守的双动量 ETF 策略规则。

V2.1 在 V2 的基础上新增三类更严格的风控：
1. 连续确认：候选 ETF 必须连续若干个交易日满足条件。
2. 冷却期：ETF 卖出后若干个交易日内不允许重新买回。
3. 总仓位上限：即使有候选标的，也不再满仓，剩余仓位保持现金。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict

import pandas as pd

from strategy.dual_momentum_strategy import _rolling_mean_with_validity, build_symbol_metadata
from strategy.dual_momentum_strategy_v2 import DualMomentumV2Config, prepare_v2_inputs


@dataclass
class DualMomentumV21Config(DualMomentumV2Config):
    """第三版双动量策略参数。"""

    ma_medium_window: int = 10
    confirmation_days: int = 2
    cooldown_days: int = 5
    max_total_exposure: float = 0.80
    single_day_drop_limit: float = 0.05
    peak_drawdown_limit: float = 0.08
    rank_exit_threshold: int = 3
    rank_exit_confirmation_days: int = 3


def prepare_v21_inputs(
    close_panel: pd.DataFrame,
    high_panel: pd.DataFrame,
    valid_panel: pd.DataFrame,
    cfg: DualMomentumV21Config,
) -> Dict[str, pd.DataFrame]:
    """预先计算 V2.1 所需指标。"""
    inputs = prepare_v2_inputs(
        close_panel=close_panel,
        high_panel=high_panel,
        valid_panel=valid_panel,
        cfg=cfg,
    )
    ma_medium = _rolling_mean_with_validity(close_panel, valid_panel, cfg.ma_medium_window)
    daily_returns = close_panel.pct_change().where(valid_panel == 1)

    eligible = (
        (inputs["momentum"] > cfg.min_momentum)
        & (inputs["gain_24d"] > cfg.min_gain_24d)
        & (inputs["volatility_20d"] <= cfg.max_volatility_20d)
        & (inputs["close"] > inputs["ma_long"])
        & (inputs["valid"] == 1)
    )
    confirmation = eligible.rolling(window=cfg.confirmation_days, min_periods=cfg.confirmation_days).sum()
    inputs["eligible"] = eligible
    inputs["confirmed"] = confirmation == cfg.confirmation_days
    inputs["ma_medium"] = ma_medium
    inputs["daily_returns"] = daily_returns
    rank_panel = inputs["momentum"].rank(axis=1, ascending=False, method="min")
    rank_weak = (rank_panel > cfg.rank_exit_threshold).where(valid_panel == 1)
    rank_weak_confirmation = rank_weak.rolling(
        window=cfg.rank_exit_confirmation_days,
        min_periods=cfg.rank_exit_confirmation_days,
    ).sum()
    inputs["rank_panel"] = rank_panel
    inputs["rank_exit_signal"] = rank_weak_confirmation == cfg.rank_exit_confirmation_days
    return inputs


def select_v21_candidates(
    trade_date: str,
    inputs: Dict[str, pd.DataFrame],
    cooldown_tracker: Dict[str, int] | None = None,
    metadata: Dict[str, dict] | None = None,
    cfg: DualMomentumV21Config | None = None,
) -> tuple[pd.DataFrame, str]:
    """选出指定交易日满足连续确认和冷却期要求的前 N 个 ETF。"""
    metadata = metadata or build_symbol_metadata()
    cfg = cfg or DualMomentumV21Config()
    cooldown_tracker = cooldown_tracker or {}

    candidate_rows = []
    for ts_code, meta in metadata.items():
        if meta.get("rank_only"):
            continue
        if cooldown_tracker.get(ts_code, 0) > 0:
            continue

        confirmed = inputs["confirmed"].loc[trade_date, ts_code]
        momentum = inputs["momentum"].loc[trade_date, ts_code]
        gain_24d = inputs["gain_24d"].loc[trade_date, ts_code]
        volatility_20d = inputs["volatility_20d"].loc[trade_date, ts_code]

        if not bool(confirmed):
            continue

        candidate_rows.append(
            {
                "name": meta["name"],
                "ts_code": ts_code,
                "momentum": float(momentum),
                "gain_24d": float(gain_24d),
                "volatility_20d": float(volatility_20d),
            }
        )

    if not candidate_rows:
        return (
            pd.DataFrame(columns=["name", "ts_code", "momentum", "gain_24d", "volatility_20d", "weight"]),
            "无满足连续确认和冷却期要求的候选ETF，保持空仓",
        )

    candidate_df = (
        pd.DataFrame(candidate_rows)
        .sort_values("momentum", ascending=False)
        .head(cfg.top_n)
        .reset_index(drop=True)
    )
    candidate_df["weight"] = cfg.max_total_exposure / len(candidate_df)
    return candidate_df, f"共有 {len(candidate_df)} 只ETF通过连续确认，按总仓位 {cfg.max_total_exposure:.0%} 等权持有"


def build_v21_trade_date_signal(
    trade_date: str,
    inputs: Dict[str, pd.DataFrame],
    current_positions: Dict[str, float] | None = None,
    cooldown_tracker: Dict[str, int] | None = None,
    metadata: Dict[str, dict] | None = None,
    cfg: DualMomentumV21Config | None = None,
) -> dict:
    """计算指定交易日的 V2.1 策略结果。"""
    metadata = metadata or build_symbol_metadata()
    cfg = cfg or DualMomentumV21Config()
    current_positions = current_positions or {}
    cooldown_tracker = cooldown_tracker or {}

    candidate_df, candidate_reason = select_v21_candidates(
        trade_date=trade_date,
        inputs=inputs,
        cooldown_tracker=cooldown_tracker,
        metadata=metadata,
        cfg=cfg,
    )
    target_positions = {row["ts_code"]: float(row["weight"]) for _, row in candidate_df.iterrows()}

    exited_positions = []
    for ts_code in current_positions:
        trend_break = inputs["trend_break"].loc[trade_date, ts_code]
        if bool(trend_break) or ts_code not in target_positions:
            exited_positions.append(ts_code)

    ranking_series = inputs["momentum"].loc[trade_date].dropna().sort_values(ascending=False)
    ranking_text = " | ".join(
        [
            f"{rank}.{metadata[ts_code]['name']}({float(value):.4f})"
            for rank, (ts_code, value) in enumerate(ranking_series.items(), start=1)
        ]
    )
    cooldown_text = " | ".join(
        [
            f"{metadata[ts_code]['name']}({days})"
            for ts_code, days in cooldown_tracker.items()
            if days > 0 and ts_code in metadata
        ]
    )

    return {
        "交易日期": trade_date,
        "当日ETF排名": ranking_text,
        "候选ETF数量": len(candidate_df),
        "候选ETF名称": " | ".join(candidate_df["name"].tolist()) if not candidate_df.empty else "",
        "候选ETF代码": " | ".join(candidate_df["ts_code"].tolist()) if not candidate_df.empty else "",
        "候选ETF权重": " | ".join([f"{w:.2%}" for w in candidate_df["weight"]]) if not candidate_df.empty else "",
        "候选判断原因": candidate_reason,
        "当前持仓代码": " | ".join(current_positions.keys()) if current_positions else "",
        "当前持仓权重": " | ".join([f"{w:.2%}" for w in current_positions.values()]) if current_positions else "",
        "冷却中标的": cooldown_text,
        "应退出标的": " | ".join(exited_positions),
        "目标持仓代码": " | ".join(target_positions.keys()) if target_positions else "",
        "目标持仓权重": " | ".join([f"{w:.2%}" for w in target_positions.values()]) if target_positions else "",
        "剩余现金比例": 1.0 - sum(target_positions.values()),
    }


def apply_v21_risk_controls(
    trade_date: str,
    inputs: Dict[str, pd.DataFrame],
    current_positions: Dict[str, float],
    target_positions: Dict[str, float],
    peak_close_tracker: Dict[str, float],
    metadata: Dict[str, dict] | None = None,
    cfg: DualMomentumV21Config | None = None,
) -> tuple[Dict[str, float], list[str]]:
    """对目标仓位应用 V2.1 的反转风控规则。"""
    metadata = metadata or build_symbol_metadata()
    cfg = cfg or DualMomentumV21Config()

    adjusted_positions = dict(target_positions)
    risk_notes: list[str] = []

    for ts_code, current_weight in current_positions.items():
        if ts_code not in adjusted_positions:
            continue

        close_value = inputs["close"].loc[trade_date, ts_code]
        ma_short = inputs["ma_short"].loc[trade_date, ts_code]
        ma_medium = inputs["ma_medium"].loc[trade_date, ts_code]
        daily_return = inputs["daily_returns"].loc[trade_date, ts_code]
        peak_close = peak_close_tracker.get(ts_code, close_value)

        if pd.notna(close_value) and pd.notna(peak_close) and peak_close > 0:
            peak_drawdown = float(close_value / peak_close - 1.0)
            if peak_drawdown <= -cfg.peak_drawdown_limit:
                adjusted_positions.pop(ts_code, None)
                risk_notes.append(f"{metadata[ts_code]['name']} 持仓高点回撤超过 {cfg.peak_drawdown_limit:.0%}，立即退出")
                continue

        rank_exit_signal = inputs["rank_exit_signal"].loc[trade_date, ts_code]
        if bool(rank_exit_signal):
            adjusted_positions.pop(ts_code, None)
            risk_notes.append(
                f"{metadata[ts_code]['name']} 连续 {cfg.rank_exit_confirmation_days} 天跌出前 {cfg.rank_exit_threshold} 名，立即退出"
            )
            continue

        if pd.notna(ma_short) and pd.notna(ma_medium) and ma_short < ma_medium:
            adjusted_positions[ts_code] = min(adjusted_positions[ts_code], current_weight * 0.5)
            risk_notes.append(f"{metadata[ts_code]['name']} MA3 跌破 MA10，仓位减半")

        if pd.notna(daily_return) and daily_return <= -cfg.single_day_drop_limit:
            adjusted_positions[ts_code] = min(adjusted_positions.get(ts_code, 0.0), current_weight * 0.5)
            risk_notes.append(f"{metadata[ts_code]['name']} 单日跌幅超过 {cfg.single_day_drop_limit:.0%}，次日减半")

    return adjusted_positions, risk_notes
