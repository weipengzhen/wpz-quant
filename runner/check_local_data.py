"""检查本地 ETF CSV，并生成回测前的数据质量报告。"""

from __future__ import annotations

from pipeline.backtest_data import (
    build_data_quality_report,
    build_price_panels,
    clean_etf_data,
    default_quality_report_path,
    load_local_etf_csv,
    save_data_quality_report,
)


def main() -> None:
    """构建数据面板，并打印便于人工核验的质量摘要。"""
    raw_df = load_local_etf_csv()
    cleaned_df = clean_etf_data(raw_df)
    panels = build_price_panels(cleaned_df)
    report_df = build_data_quality_report(raw_df, cleaned_df)
    report_path = save_data_quality_report(report_df, default_quality_report_path())

    print("Local CSV check summary:")
    print(f"raw rows: {len(raw_df)}")
    print(f"cleaned valid bars: {int(cleaned_df['is_valid_bar'].fillna(False).sum())}")
    print(f"close panel shape: {panels['close'].shape}")
    print(f"quality report: {report_path}")
    print("\nQuality preview:")
    print(report_df)


if __name__ == "__main__":
    main()
