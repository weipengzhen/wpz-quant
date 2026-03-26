"""把本地 CSV 清洗成可回测的数据面板，并生成数据质量报告。"""

from __future__ import annotations

from pathlib import Path
from typing import Dict

import pandas as pd

from pipeline.data_loader import NORMALIZED_COLUMNS, default_csv_path, default_post_adjusted_csv_path


# 策略计算和数据校验会用到的价格字段。
PRICE_COLUMNS = ["open", "high", "low", "close"]
# 本地 CSV 中应被解析为数值的字段。
NUMERIC_COLUMNS = PRICE_COLUMNS + ["vol", "amount"]
# 本地长表 CSV 必须包含的字段。
REQUIRED_COLUMNS = set(NORMALIZED_COLUMNS)
# 用来过滤明显异常日线的简单阈值。
MAX_ABS_DAILY_MOVE = 0.60


def load_local_etf_csv(csv_path: Path | None = None) -> pd.DataFrame:
    """读取本地 ETF CSV，并检查字段是否完整。

    Args:
        csv_path: 可选的自定义 CSV 路径，默认读取项目缓存文件。

    Returns:
        pd.DataFrame: 原始长表数据，字段顺序与项目规范一致。
    """
    path = csv_path or default_csv_path()
    df = pd.read_csv(path, dtype={"trade_date": str, "name": str, "ts_code": str})
    missing = REQUIRED_COLUMNS.difference(df.columns)
    if missing:
        raise ValueError(f"Missing required columns in {path}: {sorted(missing)}")

    for col in NUMERIC_COLUMNS:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df["trade_date"] = df["trade_date"].astype(str)
    return df.reindex(columns=NORMALIZED_COLUMNS).sort_values(["trade_date", "name"]).reset_index(drop=True)


def clean_etf_data(df: pd.DataFrame) -> pd.DataFrame:
    """把占位 0 和异常数据转换成策略不可用的无效值。

    处理规则：
        1. 占位 `0` 会被转成缺失值。
        2. 负数成交量或成交额会被转成缺失值。
        3. 单日异常跳变会被标记并剔除。

    Returns:
        pd.DataFrame: 保留原始行，但会标记哪些 bar 可用于策略计算。
    """
    cleaned = df.copy()

    for col in PRICE_COLUMNS:
        cleaned.loc[cleaned[col] <= 0, col] = pd.NA

    cleaned.loc[cleaned["vol"] < 0, "vol"] = pd.NA
    cleaned.loc[cleaned["amount"] < 0, "amount"] = pd.NA

    # 如果收盘价无效，则这一整根 bar 都不应参与策略计算。
    close_invalid = cleaned["close"].isna()
    cleaned.loc[close_invalid, ["open", "high", "low"]] = pd.NA

    # trade_date_dt 只用于保证每只 ETF 的数据按时间顺序处理。
    cleaned["trade_date_dt"] = pd.to_datetime(cleaned["trade_date"], format="%Y%m%d", errors="coerce")
    cleaned = cleaned.sort_values(["ts_code", "trade_date_dt"]).reset_index(drop=True)

    # prev_close 用于识别不合理的单日跳变，这类数据更可能是脏数据而不是可交易行情。
    prev_close = cleaned.groupby("ts_code")["close"].shift(1)
    abs_move = ((cleaned["close"] / prev_close) - 1.0).abs()
    abnormal_move = prev_close.notna() & cleaned["close"].notna() & (abs_move > MAX_ABS_DAILY_MOVE)
    cleaned.loc[abnormal_move, PRICE_COLUMNS] = pd.NA
    cleaned["abnormal_move"] = abnormal_move.fillna(False)
    cleaned["is_valid_bar"] = cleaned["close"].notna() & cleaned["high"].notna()

    return cleaned


def build_price_panels(cleaned_df: pd.DataFrame) -> Dict[str, pd.DataFrame]:
    """把清洗后的长表转换成回测使用的宽表面板。

    Returns:
        dict[str, pd.DataFrame]: 以字段名为 key 的宽表字典。
        每张宽表都以 `trade_date` 为索引、`ts_code` 为列。
    """
    panels: Dict[str, pd.DataFrame] = {}
    base = cleaned_df.pivot(index="trade_date", columns="ts_code", values="close").sort_index()
    panels["close"] = base

    for field in ["high", "open", "low", "vol", "amount"]:
        panels[field] = cleaned_df.pivot(index="trade_date", columns="ts_code", values=field).sort_index()

    # valid_bar 用 0/1 表示，便于后面做滚动窗口完整性判断。
    valid_bar = cleaned_df.assign(valid_bar=cleaned_df["is_valid_bar"].astype(int))
    panels["valid_bar"] = valid_bar.pivot(index="trade_date", columns="ts_code", values="valid_bar").sort_index()
    return panels


def build_data_quality_report(raw_df: pd.DataFrame, cleaned_df: pd.DataFrame) -> pd.DataFrame:
    """汇总每只 ETF 的缺失和异常数据情况。

    Returns:
        pd.DataFrame: 每只 ETF 一行，帮助解释为什么某些日期不会参与策略计算。
    """
    merged = raw_df.merge(
        cleaned_df[["name", "ts_code", "trade_date", "close", "is_valid_bar", "abnormal_move"]],
        on=["name", "ts_code", "trade_date"],
        how="left",
        suffixes=("_raw", "_clean"),
    )

    summary = (
        merged.groupby(["name", "ts_code"], dropna=False)
        .agg(
            total_rows=("trade_date", "size"),
            raw_zero_close_rows=("close_raw", lambda s: int((pd.to_numeric(s, errors="coerce").fillna(0) <= 0).sum())),
            valid_close_rows=("close_clean", lambda s: int(s.notna().sum())),
            invalid_rows=("is_valid_bar", lambda s: int((~s.fillna(False)).sum())),
            abnormal_move_rows=("abnormal_move", lambda s: int(s.fillna(False).sum())),
            first_trade_date=("trade_date", "min"),
            last_trade_date=("trade_date", "max"),
        )
        .reset_index()
    )

    valid_dates = (
        cleaned_df[cleaned_df["is_valid_bar"]]
        .groupby(["name", "ts_code"], dropna=False)
        .agg(
            first_valid_trade_date=("trade_date", "min"),
            last_valid_trade_date=("trade_date", "max"),
        )
        .reset_index()
    )

    summary = summary.merge(valid_dates, on=["name", "ts_code"], how="left")
    return summary.sort_values(["name", "ts_code"]).reset_index(drop=True)


def save_data_quality_report(report_df: pd.DataFrame, output_path: Path) -> Path:
    """把数据质量报告保存成 CSV。"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    report_df.to_csv(output_path, index=False, encoding="utf-8-sig")
    return output_path


def default_quality_report_path() -> Path:
    """返回数据质量报告的默认输出路径。"""
    base_dir = Path(__file__).resolve().parent.parent
    return base_dir / "data" / "etf_data_quality_report.csv"


def default_backtest_csv_path(use_post_adjusted: bool = True) -> Path:
    """返回回测默认使用的 CSV 路径。

    Args:
        use_post_adjusted: 为 True 时返回后复权数据路径，否则返回原始价格路径。

    Returns:
        Path: 回测默认读取的数据文件路径。
    """
    if use_post_adjusted:
        return default_post_adjusted_csv_path()
    return default_csv_path()
