"""重建第二步：在全部 A 股上重跑同一套规则，并给出等权基准。

三个问题一次回答：
1. 这套四因子在全市场（5400 只）上还有没有 alpha？还是只在原来那 952 只里成立？
2. 每年跑赢等权全市场多少？（以前从没算过基准，23% 这个数字可能是大盘本身）
3. 交易成本、流动性门槛加上之后还剩多少？

口径：前复权日线、5 日换仓、两只、满仓、buffer 10 / max_rep 2、佣金万3+印花万5+滑点0.1%。
"""
import os

import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(BASE, "raw")
CACHE = os.path.join(BASE, "panel_all.parquet")
MIN_AMT = 2e7      # 20 日均成交额下限 2000 万
MIN_PRICE = 1.0


def build():
    if os.path.exists(CACHE):
        return pd.read_parquet(CACHE)
    files = [f for f in os.listdir(RAW) if f.endswith(".parquet")]
    print("读取 %d 只" % len(files), flush=True)
    parts = []
    for i, f in enumerate(files, 1):
        df = pd.read_parquet(os.path.join(RAW, f))
        df["code"] = f[:-8]
        parts.append(df)
        if i % 500 == 0:
            print("  %d" % i, flush=True)
    p = pd.concat(parts, ignore_index=True)
    p["date"] = pd.to_datetime(p["date"])
    p = p[p["close"] > 0]
    p = p.sort_values(["code", "date"])
    g = p.groupby("code", group_keys=False)
    p["ret"] = g["close"].pct_change()
    p["amt20"] = g["amount"].transform(lambda s: s.rolling(20, min_periods=10).mean())
    p["vol20"] = g["ret"].transform(lambda s: s.rolling(20, min_periods=10).std())
    p["illiq"] = p["ret"].abs() / (p["amt20"] / 1e8)
    p["amt_chg"] = p["amount"] / p["amt20"] - 1.0
    p["size"] = np.log(p["amt20"].clip(lower=1e4))
    p["fwd5"] = g["close"].transform(lambda s: s.shift(-5) / s - 1.0)
    p["is_st"] = p["name"].astype(str).str.upper().str.contains("ST|退", na=False)
    p.to_parquet(CACHE, index=False)
    return p


def sim(p, step=5, top_n=2, buf_mult=10, max_rep=2, expo=1.0, capital=30000.0, start_frac=0.30,
        weights=None):
    wd = weights or {"size": -0.28, "illiq": 0.20, "vol20": -0.24, "amt_chg": -0.08}
    p = p.dropna(subset=["fwd5"]).copy()
    p["date"] = pd.to_datetime(p["date"])
    p["tradable"] = (p["close"] >= MIN_PRICE) & (p["amt20"] >= MIN_AMT) & (~p["is_st"])
    p = p[p["tradable"]]
    dates = sorted(p["date"].unique())
    oos = dates[int(len(dates) * start_frac):]

    p["score"] = 0.0
    for f, wt in wd.items():
        p[f + "_r"] = p.groupby("date")[f].rank(pct=True) - 0.5
        p["score"] += float(wt) * p[f + "_r"].fillna(0.0)
    p = p.sort_values(["date", "score"], ascending=[True, False])

    buf_n = int(round(buf_mult * top_n))
    eq, prev, nav, costs, turns = 1.0, None, [], [], []
    bench = 1.0
    for i in range(0, len(oos), step):
        d = oos[i]
        snap = p[p["date"] == d]
        if snap.empty:
            continue
        bench *= 1.0 + float(snap["fwd5"].mean())           # 等权全市场基准（扣费前）
        ranked = snap["code"].tolist()
        pos = {c: j for j, c in enumerate(ranked)}
        codes = ranked[:top_n]
        if prev:
            held = [c for c in prev if pos.get(c, 10 ** 9) < buf_n]
            dropped = [c for c in prev if c not in held][:max_rep]
            keep = [c for c in held if c not in dropped]
            add = [c for c in ranked if c not in keep][:top_n - len(keep)]
            codes = keep + add
        turn = 1.0 if prev is None else len(set(codes) - set(prev)) / max(len(codes), 1)
        turns.append(turn)
        # 每单位换手总成本 35.4bp：双边 0.00102*2 + 卖出印花 0.0005 + 额外滑点 0.001
        # 注：0.00102 的分项拆解（佣金/过户/滑点）尚未独立复核，改动会影响历史回测口径
        cost = turn * (0.00102 * 2 + 0.0005 + 0.001)
        costs.append(cost)
        rows = p[(p["date"] == d) & (p["code"].isin(codes))]
        f = rows["fwd5"].mean() if len(rows) else np.nan
        if not np.isnan(f):
            eq *= 1.0 + expo * (f - cost)
            nav.append((d, eq))
        prev = codes

    s = pd.Series([v for _, v in nav], index=[k for k, _ in nav])
    yrs = (s.index[-1] - s.index[0]).days / 365.25
    ann = s.iloc[-1] ** (1 / yrs) - 1
    mdd = (s / s.cummax() - 1).min()
    r = s.pct_change().dropna()
    sharpe = r.mean() / r.std() * np.sqrt(252 / step) if r.std() > 0 else 0
    bann = bench ** (1 / yrs) - 1
    half = len(s) // 2
    a1 = (s.iloc[half - 1] / s.iloc[0]) ** (365.25 / max((s.index[half - 1] - s.index[0]).days, 1)) - 1
    a2 = (s.iloc[-1] / s.iloc[half - 1]) ** (365.25 / max((s.index[-1] - s.index[half - 1]).days, 1)) - 1
    return {"期数": len(nav), "年化%": round(ann * 100, 2), "基准年化%": round(bann * 100, 2),
            "超额%": round((ann - bann) * 100, 2), "夏普": round(float(sharpe), 2),
            "回撤%": round(float(mdd) * 100, 1), "换手": round(float(np.mean(turns)), 3),
            "成本%": round(float(np.mean(costs)) * (252.0 / step) * 100, 2),
            "前半段%": round(a1 * 100, 2), "后半段%": round(a2 * 100, 2)}


def main():
    p = build()
    print("面板 %d 行 / %d 只 / %d 日" % (len(p), p["code"].nunique(), p["date"].nunique()))
    q = p.dropna(subset=["amt20", "vol20", "illiq", "amt_chg", "size"])
    print("因子完整 %d 行 / %d 只" % (len(q), q["code"].nunique()))
    rows = []
    for n, label in ((2, "全市场·两只·满仓"), (3, "全市场·三只·满仓"),
                     (4, "全市场·四只·满仓"), (1, "全市场·一只·满仓")):
        r = sim(q, top_n=n)
        r["方案"] = label
        rows.append(r)
        print(r, flush=True)
    out = pd.DataFrame(rows)[["方案", "期数", "年化%", "基准年化%", "超额%", "夏普", "回撤%", "换手", "成本%", "前半段%", "后半段%"]]
    print("\n" + out.to_string(index=False))
    out.to_csv(os.path.join(BASE, "bt_all.csv"), index=False, encoding="utf-8-sig")


if __name__ == "__main__":
    main()
