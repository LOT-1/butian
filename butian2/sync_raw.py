"""日更：把最新 12 根日线补进 raw/，解决"缓存落到几天前"的缺口

为什么需要
----------
raw/ 停在 2026-11-26 时，今天（12-02）直接打分会让 mom5/vol20 这些窗口少掉 3 个交易日，
排序会系统性偏掉。这个脚本按只补齐缺口，不重抓全历史。

口径
----
腾讯 fqkline 返回 [日期, 开, 收, 高, 低, 成交量(手)]，无成交额，
成交额用均价×成交量估算（(高+低+收)/3 × 手数 × 100）。
"""
import glob
import os
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests

BASE = os.path.dirname(os.path.abspath(__file__))
TODAY = pd.Timestamp(pd.Timestamp.now().date())
MIN_LAST = pd.Timestamp("2026-11-01")
N = 12


def fetch(code):
    mk = "sh" if code[0] in "56" else ("bj" if code[0] in "489" else "sz")
    url = ("https://proxy.finance.qq.com/ifzqgtimg/appstock/app/fqkline/get?param=%s%s,day,,,%d,qfq"
           % (mk, code, N))
    try:
        j = requests.get(url, timeout=8, headers={"Referer": "https://gu.qq.com/"}).json()
    except Exception:
        return code, None
    d = j.get("data", {}).get(mk + code, {})
    k = d.get("qfqday") or d.get("day") or []
    if not k:
        return code, None
    rows = []
    for r in k:
        try:
            o, c, h, l, v = float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])
        except Exception:
            continue
        px = (h + l + c) / 3 if h and l else c
        rows.append(dict(date=pd.Timestamp(r[0]), open=o, close=c, high=h, low=l,
                         volume=v, amount=px * v * 100))
    return code, pd.DataFrame(rows)


def main():
    files = glob.glob(os.path.join(BASE, "raw", "*.parquet"))
    codes = [os.path.basename(f)[:-8] for f in files]
    todo = []
    for code, f in zip(codes, files):
        try:
            last = pd.to_datetime(pd.read_parquet(f, columns=["date"])["date"]).max()
        except Exception:
            continue
        if last >= MIN_LAST:
            todo.append((code, f, last))
    print("需要补的 %d 只（共 %d 只）" % (len(todo), len(codes)), flush=True)

    def work(item):
        code, f, last = item
        c, df = fetch(code)
        if df is None or df.empty:
            return 0
        add = df[(df["date"] > last) & (df["date"] <= TODAY)]
        if add.empty:
            return 0
        old = pd.read_parquet(f)
        old["date"] = pd.to_datetime(old["date"])
        if "name" not in old.columns:
            old["name"] = code
        new = pd.concat([old, add[["date", "open", "close", "high", "low", "volume", "amount"]]],
                        ignore_index=True).drop_duplicates("date", keep="last")
        if "name" in new.columns:
            new["name"] = new["name"].ffill().fillna(code)
        new.to_parquet(f, index=False)
        return len(add)

    added = 0
    with ThreadPoolExecutor(max_workers=12) as ex:
        for i, n in enumerate(ex.map(work, todo), 1):
            added += n or 0
            if i % 500 == 0:
                print("  进度 %d/%d，已补 %d 行" % (i, len(todo), added), flush=True)
    print("完成：补入 %d 行，最新交易日 %s" % (added, str(TODAY.date())), flush=True)

    last_dates = []
    for f in glob.glob(os.path.join(BASE, "raw", "*.parquet"))[:200]:
        pass
    print("抽查：", flush=True)
    for code in ("600000", "002886", "301565"):
        f = os.path.join(BASE, "raw", code + ".parquet")
        if os.path.exists(f):
            d = pd.read_parquet(f)
            print("  %s 最后 3 行：%s" % (code, d.tail(3)[["date", "close", "amount"]].to_dict("records")))


if __name__ == "__main__":
    main()
