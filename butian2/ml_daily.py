"""步天 v19 线上链路：全市场当日行情 → 补最后一根 K 线 → ML 打分 → 10 只名单

与旧 live_pick 的区别
--------------------
1. 选股从"4 个手工因子线性加权"换成"梯度提升树学出来的排序"，用截至 30 个交易日前的
   全部历史重训，不用当天信息。
2. 行情来源从"离线缓存"换成"当天全市场实时快照"，覆盖 5000+ 只，抓完约 1-2 分钟。
3. 输出同时给线性名单做对照，重叠度低时提醒。

用法：python ml_daily.py            （收盘后跑）
"""
import os
import time

import numpy as np
import pandas as pd
import requests
from sklearn.ensemble import HistGradientBoostingRegressor

import trading_day

BASE = os.path.dirname(os.path.abspath(__file__))
STORE = os.path.join(os.path.dirname(BASE), "quant_store")
COST, TOP_N, MAX_IND, MIN_AMT, MIN_HIST = 0.0035, 10, 1, 2e7, 250
FEAT = ["f_mom5", "f_mom20", "f_mom60", "f_rev1", "f_vol20", "f_vol60", "f_amt_chg",
        "f_illiq", "f_logamt", "f_max20", "f_skew20", "f_pos20", "f_turnchg",
        "f_hi250", "f_lo250", "f_gap"]


def log(m):
    print(m, flush=True)


def qt_batch(codes):
    rows = {}
    for i in range(0, len(codes), 40):
        block = codes[i:i + 40]
        q = "".join(("sh" if c[0] in "56" else "sz") + c + "," for c in block)
        try:
            t = requests.get("https://qt.gtimg.cn/q=" + q, timeout=10,
                             headers={"Referer": "https://gu.qq.com/"}).text
        except Exception:
            continue
        for line in t.split(";"):
            if "=" not in line:
                continue
            body = line.split("=", 1)[1].strip().strip('"')
            f = body.split("~")
            if len(f) < 45:
                continue
            try:
                rows[f[2]] = dict(name=f[1], close=float(f[3]), open=float(f[5]),
                                  high=float(f[33]), low=float(f[34]),
                                  volume=float(f[6]) * 100, amt_wan=float(f[37]) if f[37] else 0.0)
            except Exception:
                continue
    return rows


def feats_from(df):
    c = df["close"].astype(float).values
    o = df["open"].astype(float).values
    h = df["high"].astype(float).values
    lo = df["low"].astype(float).values
    v = df["volume"].astype(float).values
    a = df["amount"].astype(float).values
    r = pd.Series(c).pct_change().values
    out = {}
    out["f_mom5"] = c[-1] / c[-6] - 1 if len(c) > 6 else np.nan
    out["f_mom20"] = c[-1] / c[-21] - 1 if len(c) > 21 else np.nan
    out["f_mom60"] = c[-1] / c[-61] - 1 if len(c) > 61 else np.nan
    out["f_rev1"] = -r[-1] if len(r) > 1 else np.nan
    out["f_vol20"] = np.nanstd(r[-20:], ddof=1)
    out["f_vol60"] = np.nanstd(r[-60:], ddof=1)
    out["f_amt20"] = np.nanmean(a[-20:])
    out["f_amt60"] = np.nanmean(a[-60:])
    out["f_amt_chg"] = out["f_amt20"] / out["f_amt60"] - 1 if out["f_amt60"] else np.nan
    illiq = np.nanmean(np.abs(r[-20:]) / np.maximum(a[-20:] / 1e8, 1e-6))
    out["f_illiq"] = np.log1p(min(max(illiq, 0), 500))
    out["f_logamt"] = np.log(max(out["f_amt20"], 1e6))
    out["f_max20"] = np.nanmax(r[-20:])
    out["f_skew20"] = pd.Series(r[-20:]).skew()
    lo20, hi20 = np.nanmin(lo[-20:]), np.nanmax(h[-20:])
    out["f_pos20"] = (c[-1] - lo20) / (hi20 - lo20) if hi20 > lo20 else np.nan
    v5, v60 = np.nanmean(v[-5:]), np.nanmean(v[-60:])
    out["f_turnchg"] = v5 / v60 - 1 if v60 else np.nan
    out["f_hi250"] = c[-1] / np.nanmax(h[-250:]) - 1
    out["f_lo250"] = c[-1] / np.nanmin(lo[-250:]) - 1
    out["f_gap"] = o[-1] / c[-2] - 1 if len(c) > 1 else np.nan
    out["close"] = c[-1]
    return out


def main():
    t0 = time.time()
    uni = pd.read_csv(os.path.join(BASE, "universe.csv"), dtype={"code": str})
    codes = [c.zfill(6) for c in uni["code"].astype(str)]
    codes = [c for c in codes if c[:3] not in ("900",)]
    log("抓当日行情：%d 只…" % len(codes))
    live = qt_batch(codes)
    log("拿到 %d 只，耗时 %.0f 秒" % (len(live), time.time() - t0))
    # 用最近一个已收市的交易日，不用 now()。夜里补跑时 now() 会给出第二天，
    # 名单被打上非交易日的日期，日期闸反倒会放行。
    today = pd.Timestamp(trading_day.last_closed())
    log("行情日 %s" % today.date())

    # 训练
    p = pd.read_parquet(os.path.join(BASE, "features_ml.parquet"))
    p["date"] = pd.to_datetime(p["date"])
    dates = np.array(sorted(p["date"].unique()))
    embargo = dates[-31]
    tr = p[(p["date"] <= embargo)].dropna(subset=["excess20"])
    log("训练 %d 行（≤%s），拟合…" % (len(tr), str(embargo)[:10]))
    m = HistGradientBoostingRegressor(max_iter=180, learning_rate=0.05, max_depth=6,
                                      min_samples_leaf=300, l2_regularization=1.0,
                                      early_stopping=False, random_state=7)
    m.fit(tr[FEAT].values, tr["excess20"].values)
    log("拟合完成，耗时 %.0f 秒" % (time.time() - t0))

    ind = pd.read_csv(os.path.join(BASE, "industry.csv"), dtype={"code": str})
    ind["code"] = ind["code"].str.zfill(6)
    indmap = dict(zip(ind["code"], ind["industry"]))

    rows = []
    for code, q in live.items():
        path = os.path.join(BASE, "raw", code + ".parquet")
        if not os.path.exists(path):
            continue
        d = pd.read_parquet(path)
        d["date"] = pd.to_datetime(d["date"])
        d = d[d["date"] < today]
        if len(d) < 300 or q["close"] <= 0:
            continue
        if str(q["name"]).upper().find("ST") >= 0:
            continue
        amt = q["amt_wan"] * 1e4 if q["amt_wan"] > 0 else q["volume"] * q["close"]
        d = pd.concat([d, pd.DataFrame([dict(date=today, open=q["open"] or q["close"], high=q["high"] or q["close"],
                                             low=q["low"] or q["close"], close=q["close"],
                                             volume=q["volume"], amount=amt)])], ignore_index=True)
        f = feats_from(d.tail(320))
        f["code"] = code
        f["name"] = q["name"]
        f["industry"] = indmap.get(code, "未分类")
        f["f_hist"] = len(d)
        rows.append(f)

    fdf = pd.DataFrame(rows)
    # 数据体检：日均成交股数 > 2 亿股 的票剔除（腾讯个别标的 volume/amount 存在 100 倍量级错误）
    fdf["f_shares"] = fdf["f_amt20"] / fdf["close"]
    fdf = fdf[(fdf["close"] >= 1) & (fdf["f_amt20"] >= MIN_AMT) & (fdf["f_hist"] >= MIN_HIST)
              & (fdf["f_shares"] <= 2e8)].dropna(subset=FEAT)
    log("可打分 %d 只" % len(fdf))
    fdf["pred"] = m.predict(fdf[FEAT].values)

    fdf = fdf.sort_values("pred", ascending=False)
    pick, cnt = [], {}
    for c, indn in zip(fdf["code"], fdf["industry"]):
        if len(pick) >= TOP_N:
            break
        if cnt.get(indn, 0) >= MAX_IND:
            continue
        pick.append(c)
        cnt[indn] = cnt.get(indn, 0) + 1
    sel = fdf[fdf["code"].isin(pick)].sort_values("pred", ascending=False)

    # 线性对照
    sc = (0.20 * (fdf["f_illiq"].rank(pct=True) - 0.5) - 0.24 * (fdf["f_vol20"].rank(pct=True) - 0.5)
          - 0.28 * (fdf["f_logamt"].rank(pct=True) - 0.5) - 0.08 * (fdf["f_amt_chg"].rank(pct=True) - 0.5))
    ldf = fdf.assign(score=sc).sort_values("score", ascending=False)
    pick2, cnt2 = [], {}
    for c, indn in zip(ldf["code"], ldf["industry"]):
        if len(pick2) >= TOP_N:
            break
        if cnt2.get(indn, 0) >= MAX_IND:
            continue
        pick2.append(c)
        cnt2[indn] = cnt2.get(indn, 0) + 1

    print("\n%s  ML 名单：" % today.date())
    for _, r in sel.iterrows():
        print("  %s %-8s 预测%+.4f  收%6.2f  20日均额%5.0f万  %s"
              % (r["code"], r["name"], r["pred"], r["close"], r["f_amt20"] / 1e4, r["industry"]))
    print("线性名单：" + "、".join("%s%s" % (c, fdf.loc[fdf.code == c, "name"].iloc[0]) for c in pick2))
    print("重叠 %d 只" % len(set(pick) & set(pick2)))

    cap = 30000.0
    res = sel[["code", "name", "close", "f_amt20", "industry", "pred"]].copy()
    res["date"] = str(today.date())
    res["shares"] = (cap / TOP_N / res["close"] / 100).round() * 100
    res["amount"] = res["shares"] * res["close"]
    res.to_csv(os.path.join(STORE, "ml_picks.csv"), index=False, encoding="utf-8-sig")

    # 混合名单：ML 5 只 + 线性 5 只，行业互不重复
    blend, used = [], {}
    for c, indn in zip(fdf["code"], fdf["industry"]):
        if len(blend) >= 5:
            break
        if used.get(indn, 0) >= 1:
            continue
        blend.append((c, "ML"))
        used[indn] = 1
    for c, indn in zip(ldf["code"], ldf["industry"]):
        if len(blend) >= TOP_N:
            break
        if used.get(indn, 0) >= 1:
            continue
        blend.append((c, "LIN"))
        used[indn] = 1
    bdf = fdf[fdf["code"].isin([c for c, _ in blend])].copy()
    bdf["engine"] = bdf["code"].map(dict(blend))
    bdf = bdf.set_index("code").loc[[c for c, _ in blend]].reset_index()
    bdf["date"] = str(today.date())
    bdf["shares"] = (cap / TOP_N / bdf["close"] / 100).round() * 100
    bdf["amount"] = bdf["shares"] * bdf["close"]
    bdf[["date", "code", "name", "engine", "close", "f_amt20", "industry", "shares", "amount"]].to_csv(
        os.path.join(STORE, "picks_blend.csv"), index=False, encoding="utf-8-sig")
    print("\n混合名单（ML5 + 线性5）：")
    for _, r in bdf.iterrows():
        print("  %-6s %-8s %s  收%6.2f  %5.0f股  %5.0f元  %s"
              % (r["code"], r["name"], r["engine"], r["close"], r["shares"], r["amount"], r["industry"]))
    print("合计 %.0f 元，已写 quant_store/picks_blend.csv" % bdf["amount"].sum())
    print("\n合计 %.0f 元（按 3 万、10 只均分）" % res["amount"].sum())
    print("落盘 quant_store/ml_picks.csv，总耗时 %.0f 秒" % (time.time() - t0))


if __name__ == "__main__":
    main()
