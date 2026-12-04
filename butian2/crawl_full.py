"""全量抓取（多主机、多线程、断点续跑）。

主力换成 proxy.finance.qq.com（另一个 CDN，同一套 qfq 数据，实测 0.49 秒/只），
web.ifzq.gtimg.cn 作为备用。抓不到的票记进 missing.csv，附原因，后面单独补。
"""
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd
import requests

BASE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(BASE, "raw")
START = "2018-01-01"
END = time.strftime("%Y-%m-%d")
WORKERS = 10
HOSTS = [
    "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/fqkline/get?param=%s,day,%s,%s,640,qfq",
    "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=%s,day,%s,%s,640,qfq",
]
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/120.0 Safari/537.36",
     "Referer": "https://gu.qq.com/"}


def fetch(url, s):
    try:
        r = s.get(url, timeout=12)
        if r.status_code == 200 and r.text.lstrip().startswith("{"):
            return r.json()
    except Exception:
        pass
    return None


def bars(sym):
    out, e = [], END
    s = requests.Session()
    s.headers.update(H)
    for _ in range(9):
        j = None
        for host in HOSTS:
            j = fetch(host % (sym, START, e), s)
            if j:
                break
            time.sleep(0.6)
        if not j:
            return None
        d = (j.get("data") or {}).get(sym) or {}
        k = [x for x in d.keys() if x.endswith("day")]
        if not k:
            return []
        b = d[k[0]]
        if not b:
            return []
        out = b + out
        if b[0][0] <= START or len(b) < 600:
            break
        e = b[0][0]
    return out


def one(row):
    code, sym, name = row
    f = os.path.join(RAW, code + ".parquet")
    if os.path.exists(f):
        return (code, "skip", 0)
    b = bars(sym)
    if b is None:
        return (code, "fail", 0)
    if not b:
        return (code, "empty", 0)
    df = pd.DataFrame([x[:6] for x in b if len(x) >= 6],
                      columns=["date", "open", "close", "high", "low", "volume"])
    for c in ("open", "close", "high", "low", "volume"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["amount"] = df["volume"] * 100 * df["close"]
    df["name"] = name
    df.to_parquet(f, index=False)
    return (code, "ok", len(df))


def main():
    u = pd.read_csv(os.path.join(BASE, "universe.csv"), dtype={"code": str})
    todo = [(r["code"].zfill(6), r["symbol"], r["name"]) for _, r in u.iterrows()]
    have = set(f[:-8] for f in os.listdir(RAW) if f.endswith(".parquet"))
    left = [t for t in todo if t[0] not in have]
    print("全市场 %d 只，已有 %d，待抓 %d" % (len(todo), len(have), len(left)), flush=True)
    t0 = time.time()
    ok = fail = empty = 0
    miss = []
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = {ex.submit(one, t): t for t in left}
        for i, fu in enumerate(as_completed(futs), 1):
            code, st, rows = fu.result()
            if st == "ok":
                ok += 1
            elif st == "fail":
                fail += 1
                miss.append((code, futs[fu][2], "fail"))
            elif st == "empty":
                empty += 1
                miss.append((code, futs[fu][2], "empty"))
            if i % 300 == 0:
                print("  %d/%d ok=%d fail=%d empty=%d %.0fs"
                      % (i, len(left), ok, fail, empty, time.time() - t0), flush=True)
    if miss:
        pd.DataFrame(miss, columns=["code", "name", "reason"]).to_csv(
            os.path.join(BASE, "missing.csv"), index=False, encoding="utf-8-sig")
    n = len([f for f in os.listdir(RAW) if f.endswith(".parquet")])
    print("完成：ok=%d fail=%d empty=%d，库内共 %d / %d，用时 %.1f 分钟"
          % (ok, fail, empty, n, len(todo), (time.time() - t0) / 60))


if __name__ == "__main__":
    main()
