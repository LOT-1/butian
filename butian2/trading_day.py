"""交易日历：只回答一个问题——最近一个已经收市的交易日是哪天。

为什么不能直接用 now()
----------------------
流水线在 15:10 跑，用 now() 没错。但人会手补：晚上十一点想起来没跑，
或者跑完一场复盘已经过了零点。这时候 now() 给的是第二天，
而行情还是前一天的收盘价——名单会被打上第二天（可能是周六）的日期，
日期闸因为两边都是"今天"而放行，于是产生一份看着合法、实际不存在的计划。

所以日历从数据里读：几只从不长期停牌的大票，raw 里最后一根 K 线的日期，
就是最近一个已收市的交易日。
"""
import os

RAW = os.path.join(os.path.dirname(os.path.abspath(__file__)), "raw")

# 取样票：银行、保险、白酒、地产各一只，历史上没长期停过牌。
SAMPLE = ("000001", "600000", "600519", "000002", "601318")


def _from_raw():
    best = ""
    for code in SAMPLE:
        p = os.path.join(RAW, code + ".parquet")
        if not os.path.exists(p):
            continue
        try:
            import pandas as pd
            d = pd.read_parquet(p, columns=["date"])
            if len(d):
                s = str(pd.Timestamp(d["date"].iloc[-1]).date())
                if s > best:
                    best = s
        except Exception:
            continue
    return best


def _from_clock():
    """兜底：往前退到最近的工作日。不认节假日——认错了会让日期闸误报，
    但不会让一份假计划通过。"""
    import datetime
    d = datetime.date.today()
    while d.weekday() >= 5:
        d -= datetime.timedelta(days=1)
    return d.isoformat()


def last_closed():
    return _from_raw() or _from_clock()


def today_str():
    return last_closed()


if __name__ == "__main__":
    print(last_closed())
