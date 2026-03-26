"""实现第一版双动量 ETF 策略的规则逻辑。

本文件对应的原始策略说明来源于：
`1000个量化策略第22例：基于双动量的ETF策略已付费.md`

策略主逻辑概述：
1. 使用 `config.etf_pool` 中定义的 ETF 作为轮动池。
2. 每个交易日对 ETF 池计算 `3日均线相对20日均线涨幅`，
   即 `(MA3 - MA20) / MA20`，并按该指标从高到低排序。
3. 排名第一的 ETF 必须同时满足以下条件才允许买入：
   - 动量值大于 0；
   - 不属于“只参与排序、不允许持仓”的观察标的；
   - `24日涨幅` 高于预设阈值。
4. 策略采用单标的满仓持有模式：
   - 空仓时买入当前满足条件的排名第一 ETF；
   - 持仓中若出现新的、更强且满足条件的 ETF，则执行换仓。
5. 持仓期间每日检查卖出条件，任一条件满足即卖出：
   - 最近约 23 个交易日内，相对阶段高点回撤超过阈值；
   - `MA3` 相对 `MA10` 偏离过大，触发止盈；
   - 当前价格相对买入成本亏损超过阈值。
6. 若没有满足条件的可买标的，则允许空仓等待。

数据使用约定：
- 回测默认基于 ETF 后复权日线数据；
- 若某只 ETF 在某日缺少有效价格，则该日不参与排名与指标计算；
- 滚动均线、24日涨幅、阶段高点等指标都要求对应窗口数据完整有效。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

import pandas as pd


# 这些 ETF 只参与相对强弱排序，不允许实际买入。
RANK_ONLY_NAMES = {"恒生"}


@dataclass
class DualMomentumConfig:
    """原始策略文章中使用的核心参数。

    Attributes:
        ma_short_window: 排名因子中的短期均线窗口。
        ma_medium_window: 均线偏离止盈使用的中期均线窗口。
        ma_long_window: 排名因子中的长期均线窗口。
        lookback_gain_window: 24 日涨幅和阶段高点共用的回看窗口。
        min_gain_24d: 买入前要求的最小 24 日涨幅。
        stop_drawdown_limit: 从近期高点回撤的最大容忍值。
        take_profit_deviation: 短期均线相对中期均线的最大偏离阈值。
        stop_loss_limit: 相对买入价的最大亏损容忍值。
    """
    ma_short_window: int = 3
    ma_medium_window: int = 10
    ma_long_window: int = 20
    lookback_gain_window: int = 23
    min_gain_24d: float = 0.017
    stop_drawdown_limit: float = 0.09
    take_profit_deviation: float = 0.08
    stop_loss_limit: float = 0.06


def build_symbol_metadata() -> Dict[str, dict]:
    """构建 ETF 的名称和是否只参与排序的元信息。"""
    from config.etf_pool import ETF_POOL

    metadata: Dict[str, dict] = {}
    for item in ETF_POOL:
        metadata[item.value] = {
            "name": item.name,
            "ts_code": item.value,
            "rank_only": item.name in RANK_ONLY_NAMES,
        }
    return metadata


def _rolling_mean_with_validity(close_panel: pd.DataFrame, valid_panel: pd.DataFrame, window: int) -> pd.DataFrame:
    """只在整个窗口都有效时才计算滚动均值。"""
    rolling_close = close_panel.rolling(window=window, min_periods=window).mean()
    rolling_valid = valid_panel.rolling(window=window, min_periods=window).sum()
    return rolling_close.where(rolling_valid == window)


def _rolling_gain_with_validity(close_panel: pd.DataFrame, valid_panel: pd.DataFrame, window: int) -> pd.DataFrame:
    """只在首尾和整个窗口都有效时才计算回看收益率。"""
    prev_close = close_panel.shift(window - 1)
    current_valid = valid_panel == 1
    prev_valid = valid_panel.shift(window - 1) == 1
    window_valid = valid_panel.rolling(window=window, min_periods=window).sum() == window
    gain = (close_panel / prev_close) - 1.0
    return gain.where(current_valid & prev_valid & window_valid)


def prepare_strategy_inputs(
    close_panel: pd.DataFrame,
    high_panel: pd.DataFrame,
    valid_panel: pd.DataFrame,
    cfg: DualMomentumConfig,
) -> Dict[str, pd.DataFrame]:
    """预先计算策略需要的全部指标。

    Returns:
        dict[str, pd.DataFrame]: 以指标名为 key、以日期和 ETF 为索引的宽表字典。
    """
    # ma_gain 就是原文里的核心排序因子：MA3 相对 MA20 的涨幅。
    ma_short = _rolling_mean_with_validity(close_panel, valid_panel, cfg.ma_short_window)
    ma_medium = _rolling_mean_with_validity(close_panel, valid_panel, cfg.ma_medium_window)
    ma_long = _rolling_mean_with_validity(close_panel, valid_panel, cfg.ma_long_window)
    ma_gain = ((ma_short - ma_long) / ma_long).where(ma_long > 0)
    gain_24d = _rolling_gain_with_validity(close_panel, valid_panel, cfg.lookback_gain_window)

    # rolling_high 表示近期阶段高点，用于回撤止损判断。
    rolling_high = high_panel.rolling(window=cfg.lookback_gain_window, min_periods=cfg.lookback_gain_window).max()
    rolling_high_valid = valid_panel.rolling(window=cfg.lookback_gain_window, min_periods=cfg.lookback_gain_window).sum()
    rolling_high = rolling_high.where(rolling_high_valid == cfg.lookback_gain_window)

    # deviation 表示短期均线相对中期均线的偏离程度，用于止盈。
    deviation = ((ma_short - ma_medium) / ma_medium).where(ma_medium > 0)

    return {
        "close": close_panel,
        "valid": valid_panel,
        "ma_short": ma_short,
        "ma_medium": ma_medium,
        "ma_long": ma_long,
        "ma_gain": ma_gain,
        "gain_24d": gain_24d,
        "rolling_high": rolling_high,
        "deviation": deviation,
    }


def select_top_candidate(
    trade_date: str,
    inputs: Dict[str, pd.DataFrame],
    metadata: Dict[str, dict],
    cfg: DualMomentumConfig,
) -> tuple[str | None, str]:
    """为指定日期选出排名第一的 ETF，并返回原因说明。

    Returns:
        tuple[str | None, str]: `(ts_code 或 None, 原因文本)`。
    """
    ma_gain_row = inputs["ma_gain"].loc[trade_date].dropna()
    if ma_gain_row.empty:
        return None, "无可用于排序的ETF"

    # ranked 只保留当前日期在指标窗口上有效的 ETF。
    ranked = ma_gain_row.sort_values(ascending=False)
    top_code = ranked.index[0]
    top_gain = float(ranked.iloc[0])
    if top_gain < 0:
        return None, "排名第一ETF的3日均线相对20日均线涨幅为负"

    top_meta = metadata[top_code]
    if top_meta["rank_only"]:
        return None, f"排名第一ETF {top_meta['name']} 仅参与排序，不参与持仓"

    gain_24d = inputs["gain_24d"].loc[trade_date, top_code]
    if pd.isna(gain_24d) or float(gain_24d) <= cfg.min_gain_24d:
        return None, f"排名第一ETF {top_meta['name']} 的24日涨幅未超过 {cfg.min_gain_24d:.2%}"

    return top_code, f"排名第一ETF {top_meta['name']} 满足买入条件"


def evaluate_sell_signal(
    trade_date: str,
    holding_code: str,
    entry_price: float,
    inputs: Dict[str, pd.DataFrame],
    metadata: Dict[str, dict],
    cfg: DualMomentumConfig,
) -> tuple[bool, str]:
    """判断当前持仓在指定日期是否应当卖出。

    Returns:
        tuple[bool, str]: `(是否卖出, 原因文本)`。
    """
    close_value = inputs["close"].loc[trade_date, holding_code]
    rolling_high = inputs["rolling_high"].loc[trade_date, holding_code]
    deviation = inputs["deviation"].loc[trade_date, holding_code]

    if pd.isna(close_value):
        return False, f"{metadata[holding_code]['name']} 当日无有效收盘价，跳过卖出判断"

    if not pd.isna(rolling_high) and rolling_high > 0:
        drawdown = (close_value / rolling_high) - 1.0
        if drawdown <= -cfg.stop_drawdown_limit:
            return True, f"{metadata[holding_code]['name']} 触发回撤止损"

    if not pd.isna(deviation) and deviation >= cfg.take_profit_deviation:
        return True, f"{metadata[holding_code]['name']} 触发均线偏离止盈"

    if entry_price > 0 and close_value < entry_price * (1 - cfg.stop_loss_limit):
        return True, f"{metadata[holding_code]['name']} 触发总止损"

    return False, f"{metadata[holding_code]['name']} 持仓继续"


def minimum_start_index(valid_panel: pd.DataFrame, cfg: DualMomentumConfig) -> int:
    """返回满足全部指标窗口要求的最早起始位置。"""
    min_window = max(cfg.ma_long_window, cfg.lookback_gain_window)
    return max(min_window - 1, 1)


def calculate_trade_date_signal(
    trade_date: str,
    inputs: Dict[str, pd.DataFrame],
    metadata: Dict[str, dict] | None = None,
    cfg: DualMomentumConfig | None = None,
    current_holding_code: str | None = None,
    entry_price: float | None = None,
) -> dict:
    """计算指定交易日的双动量策略结果。

    这个函数用于回答“今天按策略应该关注哪个标的”。
    常见用法是：收盘后基于后复权 ETF 数据调用本函数，
    查看当天排名第一的 ETF、是否满足买入条件、若已有持仓是否应卖出或换仓。

    Args:
        trade_date: 需要计算的交易日，格式为 `YYYYMMDD`。
        inputs: `prepare_strategy_inputs(...)` 返回的指标宽表字典。
        metadata: ETF 元信息，默认自动从 `config.etf_pool` 构建。
        cfg: 策略参数，默认使用 `DualMomentumConfig()`。
        current_holding_code: 当前已有持仓代码，可选。
        entry_price: 当前持仓成本价，可选；若传入则会同时判断卖出信号。

    Returns:
        dict: 指定日期的策略计算结果摘要，适合直接打印、保存或用于明日决策。
    """
    metadata = metadata or build_symbol_metadata()
    cfg = cfg or DualMomentumConfig()

    if trade_date not in inputs["close"].index:
        raise ValueError(f"交易日 {trade_date} 不在当前数据中")

    ma_gain_row = inputs["ma_gain"].loc[trade_date].dropna().sort_values(ascending=False)
    top_rank_code = ma_gain_row.index[0] if not ma_gain_row.empty else None
    top_rank_name = metadata[top_rank_code]["name"] if top_rank_code else ""
    top_rank_momentum = float(ma_gain_row.iloc[0]) if not ma_gain_row.empty else None
    top_rank_24d_return = inputs["gain_24d"].loc[trade_date, top_rank_code] if top_rank_code else None

    candidate_code, candidate_reason = select_top_candidate(
        trade_date=trade_date,
        inputs=inputs,
        metadata=metadata,
        cfg=cfg,
    )

    sell_triggered = False
    sell_reason = ""
    drawdown_value = None
    deviation_value = None
    total_loss_value = None
    recommended_action = "空仓等待"

    if current_holding_code:
        close_value = inputs["close"].loc[trade_date, current_holding_code]
        rolling_high = inputs["rolling_high"].loc[trade_date, current_holding_code]
        deviation_value = inputs["deviation"].loc[trade_date, current_holding_code]

        if pd.notna(close_value) and pd.notna(rolling_high) and rolling_high > 0:
            drawdown_value = float((close_value / rolling_high) - 1.0)
        if entry_price and entry_price > 0 and pd.notna(close_value):
            total_loss_value = float((close_value / entry_price) - 1.0)

        sell_triggered, sell_reason = evaluate_sell_signal(
            trade_date=trade_date,
            holding_code=current_holding_code,
            entry_price=entry_price or 0.0,
            inputs=inputs,
            metadata=metadata,
            cfg=cfg,
        )

        if sell_triggered:
            recommended_action = "卖出"
        elif candidate_code is not None and candidate_code != current_holding_code:
            recommended_action = f"换仓至 {metadata[candidate_code]['name']}"
        else:
            recommended_action = f"继续持有 {metadata[current_holding_code]['name']}"
    else:
        if candidate_code is not None:
            recommended_action = f"买入 {metadata[candidate_code]['name']}"

    return {
        "交易日期": trade_date,
        "排名第一ETF名称": top_rank_name,
        "排名第一ETF代码": top_rank_code or "",
        "排名第一ETF动量": top_rank_momentum,
        "排名第一ETF24日涨幅": top_rank_24d_return,
        "买入候选ETF名称": metadata[candidate_code]["name"] if candidate_code else "",
        "买入候选ETF代码": candidate_code or "",
        "买入判断原因": candidate_reason,
        "当前持仓名称": metadata[current_holding_code]["name"] if current_holding_code else "空仓",
        "当前持仓代码": current_holding_code or "",
        "当前持仓成本": entry_price if entry_price is not None else 0.0,
        "持仓回撤值": drawdown_value,
        "持仓均线偏离值": deviation_value,
        "持仓盈亏比": total_loss_value,
        "是否触发卖出": sell_triggered,
        "卖出判断原因": sell_reason,
        "建议动作": recommended_action,
    }
