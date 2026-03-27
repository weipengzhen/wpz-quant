import os

import tushare as ts

# tushare版本 1.4.24

def initTushare():
    # token = os.getenv("TUSHARE_TOKEN", "").strip()
    token="fd7275a44dc3b0c39b9348380538e88635f1f4b2e9604d0ad4d3db1cbb1d"
    if not token:
        raise ValueError("缺少 TUSHARE_TOKEN 环境变量，无法初始化 Tushare")

    pro = ts.pro_api(token)

    pro._DataApi__token = token  # 保证有这个代码，不然不可以获取
    # pro._DataApi__http_url = "http://lianghua.nanyangqiankun.top"  # 保证有这个代码，不然不可以获取
    pro._DataApi__http_url = "http://139.196.25.182"  # 保证有这个代码，不然不可以获取
    print("Tushare 初始化成功", pro,ts.__version__)
    df = pro.daily(ts_code='000001.SZ', start_date='20240101', end_date='20240131')

    print(df)
    if pro is None:
        raise ValueError("Tushare 初始化失败")
    return pro
