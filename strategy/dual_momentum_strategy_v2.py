"""实现第二版低回撤双动量 ETF 策略规则。

V2 的设计目标不是追求极致收益，而是优先控制回撤。

核心规则：
1. 每个交易日对 ETF 池计算动量 `(MA3 - MA20) / MA20`。
2. 候选 ETF 必须同时满足：
   - 动量大于 0；
   - 24 日涨幅超过阈值；
   - 20 日波动率不超过阈值；
   - 不属于只参与排序、不允许持仓的标的。
3. 在满足条件的 ETF 中，按动量排序，最多取前 2 名。
4. 对入选 ETF 等权配置；若不足 2 只，不强行补齐，剩余仓位留空。
5. 任一持仓 ETF 若收盘价跌破 MA20，则下一次调仓时退出该标的。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict

import pandas as pd

from strategy.dual_momentum_strategy import (
    RANK_ONLY_NAMES,
    _rolling_gain_with_validity,
    _rolling_mean_with_validity,
    build_symbol_metadata,
)


@dataclass
class DualMomentumV2Config:
    """第二版双动量策略参数。"""

    ma_short_window: int = 3
    ma_long_window: int = 20
    volatility_window: int = 20
    lookback_gain_window: int = 23
    top_n: int = 2
    min_momentum: float = 0.01
    min_gain_24d: float = 0.03
    max_volatility_20d: float = 0.03


def prepare_v2_inputs(
    close_panel: pd.DataFrame,
    high_panel: pd.DataFrame,
    valid_panel: pd.DataFrame,
    cfg: DualMomentumV2Config,
) -> Dict[str, pd.DataFrame]:
    """预先计算 V2 策略所需的全部指标。"""
    ma_short = _rolling_mean_with_validity(close_panel, valid_panel, cfg.ma_short_window)
    ma_long = _rolling_mean_with_validity(close_panel, valid_panel, cfg.ma_long_window)
    momentum = ((ma_short - ma_long) / ma_long).where(ma_long > 0)
    gain_24d = _rolling_gain_with_validity(close_panel, valid_panel, cfg.lookback_gain_window)

    daily_returns = close_panel.pct_change()
    rolling_valid = valid_panel.rolling(window=cfg.volatility_window, min_periods=cfg.volatility_window).sum()
    volatility_20d = daily_returns.rolling(window=cfg.volatility_window, min_periods=cfg.volatility_window).std()
    volatility_20d = volatility_20d.where(rolling_valid == cfg.volatility_window)

    trend_break = (close_panel < ma_long).where(valid_panel == 1)

    return {
        "close": close_panel,
        "high": high_panel,
        "valid": valid_panel,
        "ma_short": ma_short,
        "ma_long": ma_long,
        "momentum": momentum,
        "gain_24d": gain_24d,
        "volatility_20d": volatility_20d,
        "trend_break": trend_break,
    }


def select_v2_candidates(
    trade_date: str,
    inputs: Dict[str, pd.DataFrame],
    metadata: Dict[str, dict] | None = None,
    cfg: DualMomentumV2Config | None = None,
) -> tuple[pd.DataFrame, str]:
    """选出指定交易日满足条件的前 N 个 ETF。"""
    metadata = metadata or build_symbol_metadata()
    cfg = cfg or DualMomentumV2Config()

    candidate_rows = []
    for ts_code, meta in metadata.items():
        if meta["name"] in RANK_ONLY_NAMES or meta.get("rank_only"):
            continue

        momentum = inputs["momentum"].loc[trade_date, ts_code]
        gain_24d = inputs["gain_24d"].loc[trade_date, ts_code]
        volatility_20d = inputs["volatility_20d"].loc[trade_date, ts_code]

        close_value = inputs["close"].loc[trade_date, ts_code]
        ma_long_value = inputs["ma_long"].loc[trade_date, ts_code]

        if pd.isna(momentum) or momentum <= cfg.min_momentum:
            continue
        if pd.isna(gain_24d) or gain_24d <= cfg.min_gain_24d:
            continue
        if pd.isna(volatility_20d) or volatility_20d > cfg.max_volatility_20d:
            continue
        if pd.isna(close_value) or pd.isna(ma_long_value) or close_value <= ma_long_value:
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
            "无满足条件的候选ETF，保持空仓",
        )

    candidate_df = pd.DataFrame(candidate_rows).sort_values("momentum", ascending=False).head(cfg.top_n).reset_index(drop=True)
    candidate_df["weight"] = 1.0 / len(candidate_df)
    return candidate_df, f"共有 {len(candidate_df)} 只ETF满足严格条件，按等权持有"


def build_v2_trade_date_signal(
    trade_date: str,
    inputs: Dict[str, pd.DataFrame],
    current_positions: Dict[str, float] | None = None,
    metadata: Dict[str, dict] | None = None,
    cfg: DualMomentumV2Config | None = None,
) -> dict:
    """计算指定交易日的 V2 策略结果。"""
    metadata = metadata or build_symbol_metadata()
    cfg = cfg or DualMomentumV2Config()
    current_positions = current_positions or {}

    candidate_df, candidate_reason = select_v2_candidates(
        trade_date=trade_date,
        inputs=inputs,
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
        "应退出标的": " | ".join(exited_positions),
        "目标持仓代码": " | ".join(target_positions.keys()) if target_positions else "",
        "目标持仓权重": " | ".join([f"{w:.2%}" for w in target_positions.values()]) if target_positions else "",
    }
