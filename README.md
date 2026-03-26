# ETF Rotation Lab

这是一个基于 `Tushare` 数据源的 ETF 轮动回测工程，当前已经落地了第一版“双动量 ETF 策略”。

这个工程的目标很简单：
- 从 `config/etf_pool.py` 读取 ETF 池
- 通过 `fund_daily` 和 `fund_adj` 下载 ETF 历史数据
- 生成本地原始价格与后复权价格 CSV
- 基于后复权数据运行双动量回测
- 输出净值、交易记录、持仓动作表和每日策略计算日志

如果你是第一次接触这个项目，按下面的“首次运行步骤”执行，就可以直接把策略跑起来。

## 1. 当前策略简介

当前主策略是：
- [`strategy/dual_momentum_strategy.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/strategy/dual_momentum_strategy.py)

策略来源参考：
- [`1000个量化策略第22例：基于双动量的ETF策略已付费.md`](/Users/weipengzhen/Desktop/学习/量化投资/1000个量化策略第22例：基于双动量的ETF策略已付费.md)

核心逻辑：
- 每个交易日对 ETF 池做一次排名
- 排名指标是 `3日均线相对20日均线涨幅`
- 排名第一的 ETF 还必须满足 `24日涨幅 > 1.7%`
- 单标的满仓持有
- 持仓中若出现新的更强 ETF，允许换仓
- 触发以下任一条件则卖出：
  - 近 23 个交易日高点回撤超过阈值
  - `MA3` 相对 `MA10` 偏离过大
  - 相对买入成本亏损超过阈值
- 无有效买入标的时允许空仓

## 2. 项目目录说明

### `config/`

配置层，主要放数据源和 ETF 池相关配置。

- [`config/etf_pool.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/config/etf_pool.py)
  - 定义 ETF 轮动池
  - 后续下载和回测都会从这里读取 ETF 列表
- [`config/initTushare.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/config/initTushare.py)
  - 初始化 Tushare 数据接口
- [`config/tushare-api.md`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/config/tushare-api.md)
  - 记录本项目实际用到的 Tushare 接口、入参、出参

### `pipeline/`

数据处理层，负责“把原始数据变成可回测输入”。

- [`pipeline/data_loader.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/pipeline/data_loader.py)
  - 下载 ETF 原始日线
  - 下载复权因子
  - 生成后复权价格
  - 输出本地 CSV
- [`pipeline/backtest_data.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/pipeline/backtest_data.py)
  - 读取本地 CSV
  - 清洗异常值
  - 构建 `close/high/open/low/valid_bar` 等宽表

### `strategy/`

策略和回测核心层。

- [`strategy/dual_momentum_strategy.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/strategy/dual_momentum_strategy.py)
  - 定义双动量策略规则
  - 包括排名逻辑、买入条件、卖出条件
- [`strategy/backtest_dual_momentum.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/strategy/backtest_dual_momentum.py)
  - 定义回测主循环
  - 逐日推进持仓
  - 输出净值、交易、持仓动作和每日策略日志

### `runner/`

脚本入口层，日常使用主要跑这里。

- [`runner/get_etf_data.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/runner/get_etf_data.py)
  - 下载 ETF 数据并生成本地 CSV
- [`runner/check_local_data.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/runner/check_local_data.py)
  - 检查本地数据质量
- [`runner/run_dual_momentum_backtest.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/runner/run_dual_momentum_backtest.py)
  - 运行双动量回测
  - 保存结果
  - 直接绘制净值曲线
- [`runner/debug_dual_momentum_recent_month.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/runner/debug_dual_momentum_recent_month.py)
  - 导出最近一个月的每日策略审计表
- [`runner/plot_etf_pool_navs.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/runner/plot_etf_pool_navs.py)
  - 绘制 ETF 池后复权归一化净值曲线
- [`runner/plot_single_etf_nav.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/runner/plot_single_etf_nav.py)
  - 按 ETF 名称绘制单只 ETF 净值曲线

### `data/`

本地数据缓存目录。

- [`data/etf_daily_20200101_to_present.csv`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/data/etf_daily_20200101_to_present.csv)
  - 原始价格数据
- [`data/etf_daily_post_adjusted_20200101_to_present.csv`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/data/etf_daily_post_adjusted_20200101_to_present.csv)
  - 后复权价格数据
- [`data/etf_data_quality_report.csv`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/data/etf_data_quality_report.csv)
  - 数据质量报告
- [`data/dual_momentum_recent_month_debug.csv`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/data/dual_momentum_recent_month_debug.csv)
  - 最近一个月策略调试表

### `outputs/`

回测输出目录。

当前双动量策略的结果默认会写到：
- [`outputs/dual_momentum_v1`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/outputs/dual_momentum_v1)

## 3. 首次运行步骤

### 第一步：安装依赖

如果你还没有创建虚拟环境，可以先执行：

```bash
cd /Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt
```

如果项目里的 `.venv` 已经存在，只需要安装或更新依赖：

```bash
cd /Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab
./.venv/bin/pip install -r requirements.txt
```

### 第二步：确认 ETF 池

先看这个文件：

[`config/etf_pool.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/config/etf_pool.py)

这里定义了本次回测使用的 ETF 列表。  
如果你想替换标的池，直接改这个文件即可。

### 第三步：确认 Tushare 配置

检查：

[`config/initTushare.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/config/initTushare.py)

本项目当前通过这个文件初始化数据源。  
如果你使用的是自定义 Tushare 地址或 token，也是在这里配置。

### 第四步：下载 ETF 历史数据

运行：

```bash
cd /Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab
PYTHONPATH=/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab ./.venv/bin/python runner/get_etf_data.py
```

这一步会：
- 从 `config.etf_pool` 读取 ETF 池
- 下载 `2020-01-01` 至今的 ETF 日线
- 下载复权因子
- 生成原始价格 CSV
- 生成后复权价格 CSV

### 第五步：检查本地数据质量

运行：

```bash
cd /Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab
PYTHONPATH=/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab ./.venv/bin/python runner/check_local_data.py
```

这一步会输出：
- 控制台摘要
- [`data/etf_data_quality_report.csv`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/data/etf_data_quality_report.csv)

### 第六步：运行双动量回测

运行：

```bash
cd /Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab
PYTHONPATH=/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab ./.venv/bin/python runner/run_dual_momentum_backtest.py
```

这一步会：
- 读取本地后复权 CSV
- 运行双动量策略
- 保存回测结果
- 直接弹出净值曲线图

## 4. 回测输出文件说明

执行完回测后，重点看这个目录：

[`outputs/dual_momentum_v1`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/outputs/dual_momentum_v1)

主要文件如下：

- `nav.csv`
  - 每日组合净值
- `positions.csv`
  - 每日最终持仓状态
- `trades.csv`
  - 买卖交易记录
- `holding_actions.csv`
  - 历史上所有持仓、调仓动作表
- `daily_strategy_log.csv`
  - 每天的策略计算结果明细表
- `summary.txt`
  - 回测摘要，包括总收益、年化、最大回撤等

### `holding_actions.csv` 适合看什么

适合快速回答这些问题：
- 历史上哪天买入了什么 ETF
- 哪天发生了换仓
- 哪天卖出后进入空仓
- 每次动作之后账户最终持仓是什么

### `daily_strategy_log.csv` 适合看什么

适合详细审计策略是否算对了，里面会记录：
- 每天排名第一的是谁
- 动量值是多少
- 24 日涨幅是多少
- 当天买入候选是谁
- 是否触发卖出
- 最终动作是什么
- 每只 ETF 当天的 `MA3 / MA10 / MA20 / 动量 / 24日涨幅 / 有效K线`

## 5. 常用辅助脚本

### 查看最近一个月的策略审计表

```bash
cd /Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab
PYTHONPATH=/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab ./.venv/bin/python runner/debug_dual_momentum_recent_month.py
```

输出：
- [`data/dual_momentum_recent_month_debug.csv`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/data/dual_momentum_recent_month_debug.csv)

### 绘制 ETF 池归一化净值曲线

```bash
cd /Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab
PYTHONPATH=/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab ./.venv/bin/python runner/plot_etf_pool_navs.py
```

### 绘制单只 ETF 净值曲线

默认脚本里已经写了一个示例，直接运行即可：

```bash
cd /Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab
PYTHONPATH=/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab ./.venv/bin/python runner/plot_single_etf_nav.py
```

如果你要在代码里自己调用，可以这样写：

```python
from runner.plot_single_etf_nav import plot_single_etf_nav

plot_single_etf_nav("红利")
```

## 6. 这个项目现在默认的回测口径

当前默认约定如下：
- 使用 `config/etf_pool.py` 中的 ETF 池
- 使用 Tushare `fund_daily` + `fund_adj`
- 回测默认使用后复权价格
- 缺失价格不会参与排名与指标计算
- 支持持仓中换仓，不会再把仓位错误锁死在旧 ETF 上

## 7. 如果回测结果异常，优先检查什么

建议按这个顺序检查：

1. 先看 ETF 池是否正确  
看 [`config/etf_pool.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/config/etf_pool.py)

2. 再看本地 CSV 是否已经更新  
看：
- [`data/etf_daily_20200101_to_present.csv`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/data/etf_daily_20200101_to_present.csv)
- [`data/etf_daily_post_adjusted_20200101_to_present.csv`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/data/etf_daily_post_adjusted_20200101_to_present.csv)

3. 再看数据质量报告  
看 [`data/etf_data_quality_report.csv`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/data/etf_data_quality_report.csv)

4. 再看最近一个月调试表  
看 [`data/dual_momentum_recent_month_debug.csv`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/data/dual_momentum_recent_month_debug.csv)

5. 最后看回测输出的两张核心审计表  
看：
- [`outputs/dual_momentum_v1/holding_actions.csv`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/outputs/dual_momentum_v1/holding_actions.csv)
- [`outputs/dual_momentum_v1/daily_strategy_log.csv`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/outputs/dual_momentum_v1/daily_strategy_log.csv)

## 8. 推荐的最短执行路径

如果你只是想最快跑通一次，按这个顺序走：

1. 安装依赖
2. 运行 [`runner/get_etf_data.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/runner/get_etf_data.py)
3. 运行 [`runner/run_dual_momentum_backtest.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/runner/run_dual_momentum_backtest.py)
4. 查看：
   - 净值曲线
   - `summary.txt`
   - `holding_actions.csv`
   - `daily_strategy_log.csv`

这样你就可以完整理解这个工程，并开始检查策略表现。

## 9. 典型工作流示例

下面是这个工程最常见的几种使用方式，可以直接照着执行。

### 场景一：第一次把整个工程跑通

适合第一次接手项目，目标是确认数据、策略和回测都能正常执行。

执行顺序：

1. 安装依赖
2. 检查 [`config/initTushare.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/config/initTushare.py) 是否可用
3. 运行 [`runner/get_etf_data.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/runner/get_etf_data.py)
4. 运行 [`runner/check_local_data.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/runner/check_local_data.py)
5. 运行 [`runner/run_dual_momentum_backtest.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/runner/run_dual_momentum_backtest.py)
6. 查看：
   - `summary.txt`
   - `holding_actions.csv`
   - `daily_strategy_log.csv`

### 场景二：你修改了 ETF 池，想重新回测

适合你调整了轮动池，比如新增、删除或替换 ETF。

执行顺序：

1. 修改 [`config/etf_pool.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/config/etf_pool.py)
2. 重新运行 [`runner/get_etf_data.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/runner/get_etf_data.py)
3. 再运行 [`runner/check_local_data.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/runner/check_local_data.py)
4. 最后运行 [`runner/run_dual_momentum_backtest.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/runner/run_dual_momentum_backtest.py)

原因：
- ETF 池变了，本地 CSV 也必须同步重建
- 否则回测读取的还是旧数据

### 场景三：你修改了策略参数或买卖逻辑，想重新验证

适合你改动了：
- `strategy/dual_momentum_strategy.py`
- `strategy/backtest_dual_momentum.py`

执行顺序：

1. 修改策略代码
2. 直接运行 [`runner/run_dual_momentum_backtest.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/runner/run_dual_momentum_backtest.py)
3. 查看：
   - 净值曲线
   - `summary.txt`
   - `holding_actions.csv`
   - `daily_strategy_log.csv`

如果你怀疑逻辑有问题，再补一步：

4. 运行 [`runner/debug_dual_momentum_recent_month.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/runner/debug_dual_momentum_recent_month.py)

### 场景四：回测结果异常，怀疑数据有问题

常见异常包括：
- 净值突然暴涨暴跌
- 持仓明显不合理
- 某只 ETF 长时间不参与排名

建议顺序：

1. 看 [`data/etf_data_quality_report.csv`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/data/etf_data_quality_report.csv)
2. 看 [`data/etf_daily_post_adjusted_20200101_to_present.csv`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/data/etf_daily_post_adjusted_20200101_to_present.csv)
3. 运行 [`runner/plot_etf_pool_navs.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/runner/plot_etf_pool_navs.py)
4. 运行 [`runner/debug_dual_momentum_recent_month.py`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/runner/debug_dual_momentum_recent_month.py)

### 场景五：你只想审计最近一个月为什么会买卖

适合排查：
- 为什么这天买了某只 ETF
- 为什么没换仓
- 为什么触发止损

直接运行：

```bash
cd /Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab
PYTHONPATH=/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab ./.venv/bin/python runner/debug_dual_momentum_recent_month.py
```

重点查看：
- [`data/dual_momentum_recent_month_debug.csv`](/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab/data/dual_momentum_recent_month_debug.csv)

### 场景六：你只想快速看某只 ETF 本身走势

适合先判断：
- ETF 池里某只标的是不是本身就不适合做轮动
- 策略是不是频繁切进弱势资产

可以直接运行：

```bash
cd /Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab
PYTHONPATH=/Users/weipengzhen/Desktop/学习/量化投资/etf-rotation-lab ./.venv/bin/python runner/plot_single_etf_nav.py
```

或者自己在代码里指定 ETF 名称：

```python
from runner.plot_single_etf_nav import plot_single_etf_nav

plot_single_etf_nav("纳指")
```
