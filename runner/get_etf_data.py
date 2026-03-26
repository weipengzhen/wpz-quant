"""更新本地 ETF 原始价格和后复权 CSV 的命令行入口。"""

from __future__ import annotations

import argparse

from pipeline.data_loader import default_end_date, get_etf_pool, update_local_etf_csvs


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(description="更新本地 ETF CSV 数据")
    parser.add_argument("--start-date", default="20200101", help="开始日期，格式如 20200101，默认从 2020-01-01 开始")
    parser.add_argument("--end-date", default=default_end_date(), help="结束日期，格式如 20260325，默认使用今天")
    return parser.parse_args()


def main() -> None:
    """执行 ETF 数据更新。"""
    args = parse_args()

    print("ETF pool:")
    for item in get_etf_pool():
        print(f"{item['name']} {item['ts_code']}")

    print(f"\nUpdating ETF data from {args.start_date} to {args.end_date}...")
    result = update_local_etf_csvs(start_date=str(args.start_date), end_date=str(args.end_date))

    print("\nUpdate summary:")
    print(f"message: {result['message']}")
    print(f"raw appended rows: {result['raw_appended_rows']}")
    print(f"post-adjusted appended rows: {result['post_adjusted_appended_rows']}")
    print(f"fallback triggered: {result['fallback_triggered']}")
    print(f"new pool sync triggered: {result['new_pool_sync_triggered']}")
    print(f"final raw rows: {result['final_raw_rows']}")
    print(f"final post-adjusted rows: {result['final_post_adjusted_rows']}")
    print(f"raw csv: {result['raw_path']}")
    print(f"post-adjusted csv: {result['post_adjusted_path']}")


if __name__ == "__main__":
    main()
