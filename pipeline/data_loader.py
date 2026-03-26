"""从 Tushare 下载 ETF 日线和复权因子，并落地为本地 CSV 数据集。"""

from __future__ import annotations

from pathlib import Path
from datetime import datetime
import time
from typing import Dict, List

import pandas as pd

from config import etf_pool, initTushare


# Tushare `fund_daily` 接口请求的字段。
FUND_DAILY_FIELDS = "trade_date,open,high,low,close,vol,amount"
# Tushare `fund_adj` 接口请求的字段。
FUND_ADJ_FIELDS = "ts_code,trade_date,adj_factor"
# 单只 ETF 返回空表时的最大重试次数。
MAX_EMPTY_RETRIES = 3
# 项目统一使用的长表字段定义，下载、清洗、回测都基于这套结构。
NORMALIZED_COLUMNS = ["name", "ts_code", "trade_date", "open", "high", "low", "close", "vol", "amount"]


def get_etf_pool() -> List[dict]:
    """读取 `config/etf_pool.py` 中定义的 ETF 池。

    Returns:
        list[dict]: 每个元素都包含 ETF 名称和对应的 Tushare 代码。
    """
    items: List[dict] = []
    for item in etf_pool.ETF_POOL:
        items.append(
            {
                "name": item.name,
                "ts_code": item.value,
            }
        )
    return items


def create_tushare_client():
    """创建当前项目统一使用的 Tushare 客户端。

    Returns:
        Tushare Pro 客户端实例。
    """
    return initTushare.initTushare()


def fetch_etf_daily(
    pro,
    ts_code: str,
    start_date: str,
    end_date: str,
    fields: str = FUND_DAILY_FIELDS,
    max_retries: int = MAX_EMPTY_RETRIES,
) -> pd.DataFrame:
    """下载单只 ETF 的日线数据，空表时自动重试。

    Args:
        pro: 已初始化的 Tushare 客户端。
        ts_code: ETF 的 Tushare 代码，例如 `515450.SH`。
        start_date: 起始日期，格式为 `YYYYMMDD`。
        end_date: 结束日期，格式为 `YYYYMMDD`。
        fields: `fund_daily` 接口请求字段。
        max_retries: 空表时的最大重试次数。

    Returns:
        pd.DataFrame: 原始接口返回结果；如果多次重试仍为空，则返回空表。
    """
    last_df = pd.DataFrame(columns=fields.split(","))

    for attempt in range(1, max_retries + 1):
        df = pro.fund_daily(
            ts_code=ts_code,
            start_date=start_date,
            end_date=end_date,
            fields=fields,
        )
        if df is not None and not df.empty:
            return df

        print(f"[WARN] {ts_code} returned empty data on attempt {attempt}/{max_retries}")
        last_df = pd.DataFrame(columns=fields.split(","))
        if attempt < max_retries:
            time.sleep(0.5)

    print(f"[ERROR] {ts_code} data fetch failed after {max_retries} attempts")
    return last_df


def fetch_etf_adj_factor(
    pro,
    ts_code: str,
    start_date: str,
    end_date: str,
    fields: str = FUND_ADJ_FIELDS,
    max_retries: int = MAX_EMPTY_RETRIES,
) -> pd.DataFrame:
    """下载单只 ETF 的复权因子，空表时自动重试。

    Args:
        pro: 已初始化的 Tushare 客户端。
        ts_code: ETF 的 Tushare 代码。
        start_date: 起始日期，格式为 `YYYYMMDD`。
        end_date: 结束日期，格式为 `YYYYMMDD`。
        fields: `fund_adj` 接口请求字段。
        max_retries: 空表时的最大重试次数。

    Returns:
        pd.DataFrame: 原始复权因子数据；如果多次重试仍为空，则返回空表。
    """
    last_df = pd.DataFrame(columns=fields.split(","))

    for attempt in range(1, max_retries + 1):
        df = pro.fund_adj(
            ts_code=ts_code,
            start_date=start_date,
            end_date=end_date,
            fields=fields,
        )
        if df is not None and not df.empty:
            return df

        print(f"[WARN] {ts_code} adj_factor returned empty data on attempt {attempt}/{max_retries}")
        last_df = pd.DataFrame(columns=fields.split(","))
        if attempt < max_retries:
            time.sleep(0.5)

    print(f"[ERROR] {ts_code} adj_factor fetch failed after {max_retries} attempts")
    return last_df


def normalize_etf_daily(df: pd.DataFrame, name: str, ts_code: str) -> pd.DataFrame:
    """把原始接口结果标准化成项目统一的长表结构。

    Args:
        df: `fund_daily` 接口返回的原始数据。
        name: ETF 中文名称。
        ts_code: ETF 的 Tushare 代码。

    Returns:
        pd.DataFrame: 已按交易日升序排列、字段统一后的长表数据。
    """
    if df is None or df.empty:
        return pd.DataFrame(columns=NORMALIZED_COLUMNS)

    out = df.copy()
    out["name"] = name
    out["ts_code"] = ts_code
    out["trade_date"] = out["trade_date"].astype(str)

    for col in ["open", "high", "low", "close", "vol", "amount"]:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")

    out = out.reindex(columns=NORMALIZED_COLUMNS)
    out = out.sort_values("trade_date", ascending=True).reset_index(drop=True)
    return out


def normalize_etf_adj_factor(df: pd.DataFrame, ts_code: str) -> pd.DataFrame:
    """把复权因子数据标准化为按交易日升序排列的结构。

    Args:
        df: `fund_adj` 返回的原始数据。
        ts_code: ETF 的 Tushare 代码。

    Returns:
        pd.DataFrame: 包含 `ts_code`、`trade_date`、`adj_factor` 三列的数据。
    """
    if df is None or df.empty:
        return pd.DataFrame(columns=["ts_code", "trade_date", "adj_factor"])

    out = df.copy()
    out["ts_code"] = ts_code
    out["trade_date"] = out["trade_date"].astype(str)
    out["adj_factor"] = pd.to_numeric(out["adj_factor"], errors="coerce")
    out = out.reindex(columns=["ts_code", "trade_date", "adj_factor"])
    out = out.sort_values("trade_date", ascending=True).reset_index(drop=True)
    return out


def apply_post_adjustment_to_daily(daily_df: pd.DataFrame, adj_df: pd.DataFrame) -> pd.DataFrame:
    """把原始日线价格转换成后复权价格。

    这里使用最早一个有效复权因子作为基准：
        后复权价格 = 原始价格 * 当日复权因子 / 首日复权因子

    Args:
        daily_df: 原始日线长表。
        adj_df: 复权因子表。

    Returns:
        pd.DataFrame: 价格字段已变成后复权口径的长表。
    """
    if daily_df.empty or adj_df.empty:
        return pd.DataFrame(columns=NORMALIZED_COLUMNS)

    merged = daily_df.merge(adj_df, on=["ts_code", "trade_date"], how="left")
    merged["adj_factor"] = pd.to_numeric(merged["adj_factor"], errors="coerce")
    merged["adj_factor"] = merged["adj_factor"].ffill().bfill()

    if merged["adj_factor"].dropna().empty:
        return pd.DataFrame(columns=NORMALIZED_COLUMNS)

    base_factor = float(merged["adj_factor"].dropna().iloc[0])
    if base_factor <= 0:
        return pd.DataFrame(columns=NORMALIZED_COLUMNS)

    for col in ["open", "high", "low", "close"]:
        merged[col] = pd.to_numeric(merged[col], errors="coerce") * merged["adj_factor"] / base_factor

    merged["vol"] = pd.to_numeric(merged["vol"], errors="coerce")
    merged["amount"] = pd.to_numeric(merged["amount"], errors="coerce")
    return merged.reindex(columns=NORMALIZED_COLUMNS).sort_values("trade_date", ascending=True).reset_index(drop=True)


def load_single_etf(
    pro,
    name: str,
    ts_code: str,
    start_date: str,
    end_date: str,
) -> pd.DataFrame:
    """加载并标准化单只 ETF 的历史日线数据。

    Returns:
        pd.DataFrame: 单只 ETF 的标准长表数据。
    """
    raw = fetch_etf_daily(
        pro=pro,
        ts_code=ts_code,
        start_date=start_date,
        end_date=end_date,
    )
    return normalize_etf_daily(raw, name=name, ts_code=ts_code)


def load_single_etf_post_adjusted(
    pro,
    name: str,
    ts_code: str,
    start_date: str,
    end_date: str,
) -> pd.DataFrame:
    """加载单只 ETF 的后复权日线数据。

    Returns:
        pd.DataFrame: 已转换为后复权价格的标准长表数据。
    """
    daily_df = load_single_etf(
        pro=pro,
        name=name,
        ts_code=ts_code,
        start_date=start_date,
        end_date=end_date,
    )
    adj_raw = fetch_etf_adj_factor(
        pro=pro,
        ts_code=ts_code,
        start_date=start_date,
        end_date=end_date,
    )
    adj_df = normalize_etf_adj_factor(adj_raw, ts_code=ts_code)
    return apply_post_adjustment_to_daily(daily_df=daily_df, adj_df=adj_df)


def load_all_etf_data(
    start_date: str,
    end_date: str,
) -> Dict[str, pd.DataFrame]:
    """按给定日期范围加载 ETF 池中的所有 ETF 数据。

    Returns:
        dict[str, pd.DataFrame]: 以 ETF 名称为 key、以标准长表为 value 的字典。
    """
    pro = create_tushare_client()
    results: Dict[str, pd.DataFrame] = {}

    for item in get_etf_pool():
        df = load_single_etf(
            pro=pro,
            name=item["name"],
            ts_code=item["ts_code"],
            start_date=start_date,
            end_date=end_date,
        )
        results[item["name"]] = df
        if df.empty:
            print(f"[ERROR] 数据获取异常: {item['name']} {item['ts_code']} 在 {start_date}-{end_date} 无数据")
        else:
            print(f"[OK] {item['name']} {item['ts_code']} loaded {len(df)} rows")

    return results


def load_all_etf_post_adjusted_data(
    start_date: str,
    end_date: str,
) -> Dict[str, pd.DataFrame]:
    """按给定日期范围加载 ETF 池中的所有后复权数据。

    Returns:
        dict[str, pd.DataFrame]: 以 ETF 名称为 key、以后复权长表为 value 的字典。
    """
    pro = create_tushare_client()
    results: Dict[str, pd.DataFrame] = {}

    for item in get_etf_pool():
        df = load_single_etf_post_adjusted(
            pro=pro,
            name=item["name"],
            ts_code=item["ts_code"],
            start_date=start_date,
            end_date=end_date,
        )
        results[item["name"]] = df
        if df.empty:
            print(f"[ERROR] 后复权数据获取异常: {item['name']} {item['ts_code']} 在 {start_date}-{end_date} 无数据")
        else:
            print(f"[OK] {item['name']} {item['ts_code']} post-adjusted loaded {len(df)} rows")

    return results


def load_selected_etf_data(
    items: List[dict],
    start_date: str,
    end_date: str,
) -> Dict[str, pd.DataFrame]:
    """加载指定 ETF 列表在给定区间内的原始日线数据。"""
    pro = create_tushare_client()
    results: Dict[str, pd.DataFrame] = {}

    for item in items:
        df = load_single_etf(
            pro=pro,
            name=item["name"],
            ts_code=item["ts_code"],
            start_date=start_date,
            end_date=end_date,
        )
        results[item["name"]] = df
        if df.empty:
            print(f"[ERROR] 数据获取异常: {item['name']} {item['ts_code']} 在 {start_date}-{end_date} 无数据")
        else:
            print(f"[OK] {item['name']} {item['ts_code']} loaded {len(df)} rows")

    return results


def load_selected_etf_post_adjusted_data(
    items: List[dict],
    start_date: str,
    end_date: str,
) -> Dict[str, pd.DataFrame]:
    """加载指定 ETF 列表在给定区间内的后复权日线数据。"""
    pro = create_tushare_client()
    results: Dict[str, pd.DataFrame] = {}

    for item in items:
        df = load_single_etf_post_adjusted(
            pro=pro,
            name=item["name"],
            ts_code=item["ts_code"],
            start_date=start_date,
            end_date=end_date,
        )
        results[item["name"]] = df
        if df.empty:
            print(f"[ERROR] 后复权数据获取异常: {item['name']} {item['ts_code']} 在 {start_date}-{end_date} 无数据")
        else:
            print(f"[OK] {item['name']} {item['ts_code']} post-adjusted loaded {len(df)} rows")

    return results


def merge_all_etf_data(data_map: Dict[str, pd.DataFrame]) -> pd.DataFrame:
    """把逐只 ETF 的长表数据拼接成一张总长表。

    Args:
        data_map: 每只 ETF 对应的标准长表。

    Returns:
        pd.DataFrame: 合并后的总长表。
    """
    if not data_map:
        return pd.DataFrame(columns=NORMALIZED_COLUMNS)
    return pd.concat(data_map.values(), ignore_index=True)


def build_aligned_etf_data(data_map: Dict[str, pd.DataFrame]) -> pd.DataFrame:
    """按全量日期对齐所有 ETF，并把缺失字段补成 0。

    本地 CSV 为了保持矩形结构，会把缺失值写成 `0`。
    后续策略层读取时，会再把这些占位 `0` 转回无效值，避免污染计算。
    """
    if not data_map:
        return pd.DataFrame(columns=NORMALIZED_COLUMNS)

    # pool_df 定义了期望的 ETF 集合；all_dates 是由所有已返回数据推导出的交易日历。
    pool_df = pd.DataFrame(get_etf_pool())
    merged = merge_all_etf_data(data_map)
    if merged.empty:
        return pd.DataFrame(columns=NORMALIZED_COLUMNS)

    all_dates = pd.DataFrame({"trade_date": sorted(merged["trade_date"].astype(str).unique())})
    # full_grid 是完整的 ETF-日期 矩阵，用来保证输出 CSV 是规则的矩形结构。
    full_grid = pool_df.merge(all_dates, how="cross")
    aligned = full_grid.merge(merged, on=["name", "ts_code", "trade_date"], how="left")

    for col in ["open", "high", "low", "close", "vol", "amount"]:
        aligned[col] = pd.to_numeric(aligned[col], errors="coerce").fillna(0.0)

    return aligned.reindex(columns=NORMALIZED_COLUMNS).sort_values(["trade_date", "name"]).reset_index(drop=True)


def save_aligned_csv(df: pd.DataFrame, output_path: Path) -> Path:
    """把对齐后的 ETF 数据保存成 CSV。

    Returns:
        Path: 最终输出路径，便于命令行打印。
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_path, index=False, encoding="utf-8-sig")
    return output_path


def default_csv_path() -> Path:
    """返回本地 ETF 历史数据 CSV 的默认路径。"""
    base_dir = Path(__file__).resolve().parent.parent
    return base_dir / "data" / "etf_daily_20200101_to_present.csv"


def default_post_adjusted_csv_path() -> Path:
    """返回 ETF 后复权历史数据 CSV 的默认路径。"""
    base_dir = Path(__file__).resolve().parent.parent
    return base_dir / "data" / "etf_daily_post_adjusted_20200101_to_present.csv"


def default_end_date() -> str:
    """返回今天的日期字符串，格式为 `YYYYMMDD`。"""
    return datetime.now().strftime("%Y%m%d")


def load_existing_aligned_csv(csv_path: Path) -> pd.DataFrame:
    """读取已经存在的本地对齐 CSV。"""
    if not csv_path.exists():
        return pd.DataFrame(columns=NORMALIZED_COLUMNS)

    df = pd.read_csv(csv_path, dtype={"trade_date": str, "name": str, "ts_code": str})
    if df.empty:
        return pd.DataFrame(columns=NORMALIZED_COLUMNS)

    for col in ["open", "high", "low", "close", "vol", "amount"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    return df.reindex(columns=NORMALIZED_COLUMNS).sort_values(["trade_date", "name"]).reset_index(drop=True)


def merge_aligned_csv(existing_df: pd.DataFrame, new_df: pd.DataFrame) -> pd.DataFrame:
    """把新下载的数据合并到已有对齐 CSV 中，并按主键去重。"""
    frames = [df for df in [existing_df, new_df] if df is not None and not df.empty]
    if not frames:
        return pd.DataFrame(columns=NORMALIZED_COLUMNS)

    merged = pd.concat(frames, ignore_index=True)
    merged = merged.drop_duplicates(subset=["name", "ts_code", "trade_date"], keep="last")

    for col in ["open", "high", "low", "close", "vol", "amount"]:
        merged[col] = pd.to_numeric(merged[col], errors="coerce").fillna(0.0)

    return merged.reindex(columns=NORMALIZED_COLUMNS).sort_values(["trade_date", "name"]).reset_index(drop=True)


def find_missing_pool_items(existing_df: pd.DataFrame) -> List[dict]:
    """找出当前 ETF 池里尚未出现在本地 CSV 中的新增 ETF。"""
    existing_codes = set(existing_df["ts_code"].dropna().astype(str).unique()) if not existing_df.empty else set()
    return [item for item in get_etf_pool() if item["ts_code"] not in existing_codes]


def append_new_rows_to_csv(existing_df: pd.DataFrame, new_df: pd.DataFrame, output_path: Path) -> int:
    """把新增行追加到本地 CSV，不直接覆盖已有文件。"""
    if new_df.empty:
        return 0

    if existing_df.empty:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        new_df.to_csv(output_path, index=False, encoding="utf-8-sig")
        return len(new_df)

    existing_keys = set(zip(existing_df["name"], existing_df["ts_code"], existing_df["trade_date"]))
    append_mask = ~new_df.apply(lambda row: (row["name"], row["ts_code"], row["trade_date"]) in existing_keys, axis=1)
    append_df = new_df.loc[append_mask].copy()
    if append_df.empty:
        return 0

    append_df.to_csv(output_path, mode="a", header=False, index=False, encoding="utf-8-sig")
    return len(append_df)


def has_incomplete_trade_dates(df: pd.DataFrame) -> bool:
    """检查每个交易日是否都具备完整的 ETF 行数。"""
    if df.empty:
        return False

    expected_count = len(get_etf_pool())
    counts = df.groupby("trade_date")["ts_code"].nunique()
    return bool((counts != expected_count).any())


def has_large_date_gaps(df: pd.DataFrame, max_gap_days: int = 15) -> bool:
    """检查本地数据日期序列是否存在明显断档。"""
    if df.empty:
        return False

    dates = pd.to_datetime(pd.Series(sorted(df["trade_date"].astype(str).unique())), format="%Y%m%d", errors="coerce")
    dates = dates.dropna()
    if len(dates) <= 1:
        return False

    gaps = dates.diff().dt.days.dropna()
    return bool((gaps > max_gap_days).any())


def should_fallback_to_full_refresh(raw_df: pd.DataFrame, post_df: pd.DataFrame) -> bool:
    """判断本地 CSV 是否存在明显断档，需要回退到全量重建。"""
    return (
        has_incomplete_trade_dates(raw_df)
        or has_incomplete_trade_dates(post_df)
        or has_large_date_gaps(raw_df)
        or has_large_date_gaps(post_df)
    )


def update_local_etf_csvs(
    start_date: str = "20200101",
    end_date: str | None = None,
    raw_csv_path: Path | None = None,
    post_adjusted_csv_path: Path | None = None,
    fallback_start_date: str = "20200101",
) -> dict:
    """更新本地 ETF 原始价格和后复权 CSV。

    特点：
    1. 不传入参数时，默认从 `20200101` 更新到今天。
    2. 支持通过 `start_date` / `end_date` 指定更新区间。
    3. 正常情况下使用“读取本地 -> 仅追加新增行”的模式更新 CSV。
    4. 如果检测到本地 CSV 日期断档或某些交易日 ETF 行数不完整，
       则自动回退为从 `fallback_start_date` 到今天的全量重建。
    """
    end_date = end_date or default_end_date()
    raw_path = raw_csv_path or default_csv_path()
    post_path = post_adjusted_csv_path or default_post_adjusted_csv_path()

    existing_raw_df = load_existing_aligned_csv(raw_path)
    existing_post_df = load_existing_aligned_csv(post_path)

    raw_data_map = load_all_etf_data(start_date=start_date, end_date=end_date)
    raw_increment_df = build_aligned_etf_data(raw_data_map)
    raw_appended_rows = append_new_rows_to_csv(existing_raw_df, raw_increment_df, raw_path)

    post_data_map = load_all_etf_post_adjusted_data(start_date=start_date, end_date=end_date)
    post_increment_df = build_aligned_etf_data(post_data_map)
    post_appended_rows = append_new_rows_to_csv(existing_post_df, post_increment_df, post_path)

    # 若 ETF 池中新增了本地 CSV 尚未包含的标的，则为新增标的补拉完整历史。
    missing_raw_items = find_missing_pool_items(existing_raw_df)
    missing_post_items = find_missing_pool_items(existing_post_df)
    new_pool_items = {item["ts_code"]: item for item in missing_raw_items + missing_post_items}
    new_pool_items = list(new_pool_items.values())

    new_pool_sync_triggered = False
    if new_pool_items:
        new_pool_sync_triggered = True
        full_end_date = default_end_date()
        print(f"[INFO] 检测到 ETF 池新增标的，补拉完整历史 {fallback_start_date} - {full_end_date}")

        new_raw_map = load_selected_etf_data(new_pool_items, start_date=fallback_start_date, end_date=full_end_date)
        new_raw_df = merge_all_etf_data(new_raw_map)
        raw_appended_rows += append_new_rows_to_csv(existing_raw_df, new_raw_df, raw_path)
        existing_raw_df = load_existing_aligned_csv(raw_path)

        new_post_map = load_selected_etf_post_adjusted_data(new_pool_items, start_date=fallback_start_date, end_date=full_end_date)
        new_post_df = merge_all_etf_data(new_post_map)
        post_appended_rows += append_new_rows_to_csv(existing_post_df, new_post_df, post_path)
        existing_post_df = load_existing_aligned_csv(post_path)

    current_raw_df = load_existing_aligned_csv(raw_path)
    current_post_df = load_existing_aligned_csv(post_path)

    fallback_triggered = False
    if should_fallback_to_full_refresh(current_raw_df, current_post_df):
        fallback_triggered = True
        full_end_date = default_end_date()
        print(f"[WARN] 检测到本地 CSV 日期断档或交易日不完整，回退为全量更新 {fallback_start_date} - {full_end_date}")

        full_raw_map = load_all_etf_data(start_date=fallback_start_date, end_date=full_end_date)
        full_raw_df = build_aligned_etf_data(full_raw_map)
        save_aligned_csv(full_raw_df, raw_path)

        full_post_map = load_all_etf_post_adjusted_data(start_date=fallback_start_date, end_date=full_end_date)
        full_post_df = build_aligned_etf_data(full_post_map)
        save_aligned_csv(full_post_df, post_path)

        current_raw_df = full_raw_df
        current_post_df = full_post_df

    return {
        "start_date": start_date,
        "end_date": end_date,
        "raw_path": str(raw_path),
        "post_adjusted_path": str(post_path),
        "raw_appended_rows": raw_appended_rows,
        "post_adjusted_appended_rows": post_appended_rows,
        "fallback_triggered": fallback_triggered,
        "new_pool_sync_triggered": new_pool_sync_triggered,
        "final_raw_rows": len(current_raw_df),
        "final_post_adjusted_rows": len(current_post_df),
        "message": "数据更新完成",
    }


def remote_trade_date_available(target_date: str) -> bool:
    """检查远程接口是否已经提供指定交易日的数据。"""
    pro = create_tushare_client()
    for item in get_etf_pool():
        df = fetch_etf_daily(
            pro=pro,
            ts_code=item["ts_code"],
            start_date=target_date,
            end_date=target_date,
            max_retries=1,
        )
        if df is not None and not df.empty:
            return True
    return False
