r"""把本地退市股日线并入 butian2/raw，修掉幸存者偏差。

为什么单独一步
--------------
抓取只拿到"今天还活着"的票。八年回测里，退市的那批从未出现，
等于每年都提前知道了谁会活下来——这是最典型、也最难自察的幸存者偏差。
274 只退市股的日线要单独备一份（2015 起，字段
date,close,volume,amount,open,high,low,turnover），本脚本把它们统一成
与抓取一致的 parquet 结构：date/open/close/high/low/volume/amount/name。
volume 由成交额反推（手），口径与腾讯日线一致。
"""
import os

import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(os.path.dirname(BASE), "delist_csv")
DST = os.path.join(BASE, "raw")

n = 0
for f in os.listdir(SRC):
    if not f.endswith(".csv"):
        continue
    code = f[:-4].zfill(6)
    out = os.path.join(DST, code + ".parquet")
    if os.path.exists(out):
        continue
    try:
        df = pd.read_csv(os.path.join(SRC, f), encoding="utf-8")
    except Exception:
        continue
    df = df.rename(columns={"turnover": "turn"})
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date", "close"])
    df = df[df["date"] >= "2018-01-01"]
    if df.empty:
        continue
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce").fillna(0)
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    df["volume"] = (df["amount"] / (df["close"] * 100).replace(0, pd.NA)).fillna(0)
    df["name"] = code
    df[["date", "open", "close", "high", "low", "volume", "amount", "name"]].to_parquet(out, index=False)
    n += 1

print("并入退市股 %d 只" % n)
print("raw 总数 %d" % len([x for x in os.listdir(DST) if x.endswith(".parquet")]))
