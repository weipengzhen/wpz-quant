# Tushare API 说明

当前项目使用的 ETF 日线数据接口是 `fund_daily`。

后续本项目中的策略回测、指标计算、净值分析等数据源，统一从 `fund_daily` 接口获取。

## 接口名称

`fund_daily`

## 输入参数

| 名称 | 类型 | 必选 | 描述 |
| --- | --- | --- | --- |
| `ts_code` | `str` | 否 | 基金代码 |
| `trade_date` | `str` | 否 | 交易日期，格式为 `YYYYMMDD` |
| `start_date` | `str` | 否 | 开始日期，格式为 `YYYYMMDD` |
| `end_date` | `str` | 否 | 结束日期，格式为 `YYYYMMDD` |

## 输出参数

| 名称 | 类型 | 默认显示 | 描述 |
| --- | --- | --- | --- |
| `ts_code` | `str` | 是 | TS 代码 |
| `trade_date` | `str` | 是 | 交易日期 |
| `open` | `float` | 是 | 开盘价，单位：元 |
| `high` | `float` | 是 | 最高价，单位：元 |
| `low` | `float` | 是 | 最低价，单位：元 |
| `close` | `float` | 是 | 收盘价，单位：元 |
| `pre_close` | `float` | 是 | 昨收盘价，单位：元 |
| `change` | `float` | 是 | 涨跌额，单位：元 |
| `pct_chg` | `float` | 是 | 涨跌幅，单位：% |
| `vol` | `float` | 是 | 成交量，单位：手 |
| `amount` | `float` | 是 | 成交额，单位：千元 |

## 当前项目中的使用约定

- 时间字段使用 `trade_date`
- 价格相关计算主要使用 `close`
- 回撤、止损类计算可使用 `high`
- 成交量和流动性分析可使用 `vol`、`amount`
- 如果需要收益率，可优先使用 `close` 自行计算，也可以参考 `pct_chg`


接口：fund_adj
描述：获取基金复权因子，用于计算基金复权行情
限量：单次最大提取2000行记录，可循环提取，数据总量不限制
积分：用户积600积分可调取，超过5000积分以上频次相对较高。具体请参阅积分获取办法





输入参数

名称	类型	必选	描述
ts_code	str	N	TS基金代码（支持多只基金输入）
trade_date	str	N	交易日期（格式：yyyymmdd，下同）
start_date	str	N	开始日期
end_date	str	N	结束日期
offset	str	N	开始行数
limit	str	N	最大行数




输出参数

名称	类型	默认显示	描述
ts_code	str	Y	ts基金代码
trade_date	str	Y	交易日期
adj_factor	float	Y	复权因子

接口使用案例：
pro = ts.pro_api()

df = pro.fund_adj(ts_code='513100.SH', start_date='20190101', end_date='20190926')
  ts_code    trade_date  adj_factor
0    513100.SH   20190926         1.0
1    513100.SH   20190925         1.0
2    513100.SH   20190924         1.0
3    513100.SH   20190923         1.0
4    513100.SH   20190920         1.0
5    513100.SH   20190919         1.0
6    513100.SH   20190918         1.0
7    513100.SH   20190917         1.0
