"""全市场实时快照。

东财 push2 clist 一次返回 5564 只，耗时 0.1 秒上下——这是之前记错的结论。
有了它，涨停家数、跌停家数、上涨占比可以按真实全市场算，不再是 495 只抽样。

输出两处：
  quant_store/spot_latest.csv   给界面读
  quant_store/spot_YYYYMMDD_HHMM.csv  留档，供盘后复盘
"""

import io
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests

BASE = os.path.dirname(os.path.abspath(__file__))
STORE = os.path.join(BASE, "quant_store")

# 东财的行情集群有编号域名，各个入口不是同时可用的。只用 push2 一个，
# 赶上它抽风就是"没有拿到数据"，而原站其实好好的——12-05 就是这样。
# 按顺序试，谁先通就用谁，别把一次断连当成数据源死了。
HOSTS = ("push2", "82.push2", "1.push2", "push2delay")

URL = ("https://%s.eastmoney.com/api/qt/clist/get?pn=%d&pz=100&po=1&np=1"
       "&fltt=2&invt=2&fid=f3&fs=m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23,m:0+t:81+s:2048"
       "&fields=f12,f14,f2,f3,f4,f5,f6,f7,f8,f9,f10,f15,f16,f17,f18,f20,f21,f100,f124")

HEAD = {"User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/120.0 Safari/537.36"),
        "Referer": "https://quote.eastmoney.com/"}

COLS = {"f12": "code", "f14": "name", "f2": "close", "f3": "pct", "f4": "chg",
        "f5": "vol", "f6": "amt", "f7": "amp", "f8": "turn", "f9": "pe",
        "f10": "vr", "f15": "high", "f16": "low", "f17": "open",
        "f18": "pre", "f20": "mcap", "f21": "fcap", "f100": "industry", "f124": "t"}


def _one(pn, tries=3):
    """取一页。换域名重试，而不是同一个域名空转。

    tries 轮，每轮过一遍 HOSTS；三个域名全挂才认输。
    """
    for i in range(tries):
        for host in HOSTS:
            try:
                r = requests.get(URL % (host, pn), headers=HEAD, timeout=8)
                d = json.loads(r.text)["data"]
                return d.get("diff") or [], int(d.get("total") or 0)
            except Exception:
                continue
        if i < tries - 1:
            time.sleep(0.4 * (i + 1))
    return [], 0


def fetch(pages=None, workers=6):
    """clist 每页硬上限 100 条，全市场 5900 只得翻 60 页。

    串行要 12 秒，六路并发压到 2 秒上下。限流不严重，但保留 0.02 秒间隔。
    """
    rows, total = _one(1)
    if not rows:
        return None
    n_pages = pages or ((total + 99) // 100)
    all_rows = list(rows)
    if n_pages > 1:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            res = list(ex.map(lambda p: _one(p)[0], range(2, n_pages + 1)))
        for r in res:
            all_rows.extend(r)
    if not all_rows:
        return None
    df = pd.DataFrame(all_rows).rename(columns=COLS)
    keep = [c for c in COLS.values() if c in df.columns]
    return df[keep].copy()


def zt_limit(code):
    """涨跌停幅度按板块分。ST 拿不到 isST 字段，这里按非 ST 处理。"""
    if code[:3] in ("300", "301", "688"):
        return 19.5
    if code[:2] in ("83", "87", "88", "43"):
        return 29.0
    return 9.7


def summarize(df):
    lim = df["code"].map(zt_limit)
    zt = df["pct"] >= lim
    dt = df["pct"] <= -lim
    live = df["pct"].notna() & (df["close"].notna())
    d = df[live]
    out = {
        "n": int(len(d)),
        "zt_n": int(zt[live].sum()),
        "dt_n": int(dt[live].sum()),
        "up_n": int((d["pct"] > 0).sum()),
        "dn_n": int((d["pct"] < 0).sum()),
        "up_ratio": float((d["pct"] > 0).mean()),
        "amt": float(d["amt"].sum()),
        "med_pct": float(d["pct"].median()),
        "mean_pct": float(d["pct"].mean()),
        "strong5": int((d["pct"] >= 5).sum()),
        "weak5": int((d["pct"] <= -5).sum()),
    }
    return out


def main():
    t0 = time.time()
    df = fetch()
    if df is None or df.empty:
        print("没有拿到数据")
        return 1
    for c in ("close", "pct", "chg", "vol", "amt", "amp", "turn", "pe", "vr",
              "high", "low", "open", "pre", "mcap", "fcap"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")

    s = summarize(df)

    # f124 是每只票的数据时间戳。它是"这份行情属于哪个收盘"的唯一可靠来源：
    # 周六抓到的仍是周五 15:34 的数据，如果只记抓取时间，底栏会写成"行情 11-22"，
    # 而 11-22 根本没开盘。取众数日期，再记抓取时刻，两个都写清楚。
    quote_day = ""
    if "t" in df.columns:
        dd = pd.to_datetime(df["t"], unit="s", errors="coerce")
        dd = dd[dd.dt.year > 2000]
        if len(dd):
            quote_day = dd.dt.strftime("%Y-%m-%d").mode().iloc[0]
    s["quote_day"] = quote_day
    stamp = time.strftime("%Y%m%d_%H%M")
    day = time.strftime("%Y%m%d")
    os.makedirs(STORE, exist_ok=True)
    df.to_csv(os.path.join(STORE, "spot_%s.csv" % stamp), index=False,
              encoding="utf-8-sig")

    head = pd.Series({"stamp": time.strftime("%Y-%m-%d %H:%M:%S")}).to_frame("v").T
    pd.Series(s).to_json(os.path.join(STORE, "spot_sum.json"), force_ascii=False)
    with io.open(os.path.join(STORE, "spot_stamp.txt"), "w",
                 encoding="utf-8") as f:
        if quote_day:
            f.write("%s 收盘  ·  抓取 %s  ·  %d 只"
                    % (quote_day[5:], time.strftime("%m-%d %H:%M"), s["n"]))
        else:
            f.write(time.strftime("%m-%d %H:%M") + "  %d 只" % s["n"])
    df.to_parquet(os.path.join(STORE, "spot_latest.parquet"), index=False)

    print("拉到 %d 只  耗时 %.2fs" % (s["n"], time.time() - t0))
    print("涨停 %d  跌停 %d  上涨 %d  下跌 %d  上涨占比 %.1f%%"
          % (s["zt_n"], s["dt_n"], s["up_n"], s["dn_n"], s["up_ratio"] * 100))
    print("成交额 %.0f 亿  涨跌中位 %+.2f%%  涨跌均值 %+.2f%%  涨超5%% %d  跌超5%% %d"
          % (s["amt"] / 1e8, s["med_pct"], s["mean_pct"], s["strong5"], s["weak5"]))
    ind = df["industry"].value_counts().head(6) if "industry" in df else None
    if ind is not None:
        print("行业家数前六：%s" % "  ".join("%s %d" % (k, v) for k, v in ind.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
