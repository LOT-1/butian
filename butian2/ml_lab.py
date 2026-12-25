"""步天 v19：机器学习排序（滚动重训，严格无未来函数）

为什么要做这件事
----------------
现有模型是 4 个人工因子的线性加权，年化 15.56%。所有试验（宽度闸门、趋势闸门、
波动目标、等权因子、5 日换仓、单票集中）都失败——但"学出来的模型"从来没测过。
这个脚本把"预测"交给梯度提升树：每年用截至上一年底的数据重训一次，
只预测当年，绝不使用当年信息。

防泄漏三条
----------
1. 特征全部是 t 日及之前的滚动量（无 shift(-n)）。
2. 训练集剔除最后 30 个交易日（这 30 天的 fwd20 尚未实现）。
3. 每年重训，预测当年；首个可模拟年份 2020（2018-19 用于训练）。

预测目标用「超额」而不是「绝对涨幅」：目标 = fwd20 - 当日全市场等权 fwd20，
这样模型学的是选股，不是猜大盘。
"""
import argparse
import os
import time

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from execution_model import apply_execution_caliber, cost_decomposition_report

BASE = os.path.dirname(os.path.abspath(__file__))
COST = 0.0035
TOP_N, STEP, MAX_IND = 10, 20, 1
MIN_AMT = 2e7

# 成本情景：legacy 为历史回测口径，其余为 execution_model 的显式分项
_EXP = cost_decomposition_report()
COST_PROFILES = {
    "legacy": COST,
    "explicit_post": _EXP["explicit_round_trip_bp_post_20230828"] / 10000.0,
    "explicit_pre": _EXP["explicit_round_trip_bp_pre_20230828"] / 10000.0,
    "slip20": (_EXP["explicit_round_trip_bp_post_20230828"] + 10.0) / 10000.0,
    "slip30": (_EXP["explicit_round_trip_bp_post_20230828"] + 20.0) / 10000.0,
}


def log(msg):
    print(msg, flush=True)


def build_features():
    fp = os.path.join(BASE, "features_ml.parquet")
    if os.path.exists(fp):
        cached = pd.read_parquet(fp)
        if "f_hist" not in cached.columns:
            # 兼容旧缓存：按 code 内行序补出交易日计数，避免 KeyError
            cached = cached.sort_values(["code", "date"]).reset_index(drop=True)
            cached["f_hist"] = cached.groupby("code", observed=True).cumcount() + 1
        log("复用特征缓存 features_ml.parquet")
        return cached

    log("读取面板…")
    p = pd.read_parquet(os.path.join(BASE, "panel_all.parquet"),
                        columns=["date", "code", "name", "open", "high", "low", "close",
                                 "volume", "amount", "is_st"])
    p["date"] = pd.to_datetime(p["date"])
    p = p.sort_values(["code", "date"]).reset_index(drop=True)
    for c in ("open", "high", "low", "close", "volume", "amount"):
        p[c] = p[c].astype("float64")

    g = p.groupby("code", observed=True)
    p["f_hist"] = g.cumcount() + 1  # 上市至今交易日数，供新股过滤使用（与 ml_daily.py 一致）
    log("计算特征…")
    ret = p["close"].pct_change()
    p["ret1"] = ret
    p["f_mom5"] = p["close"] / g["close"].shift(5) - 1
    p["f_mom20"] = p["close"] / g["close"].shift(20) - 1
    p["f_mom60"] = p["close"] / g["close"].shift(60) - 1
    p["f_rev1"] = -p["ret1"]

    r = p["ret1"]
    p["f_vol20"] = r.groupby(p["code"], observed=True).transform(lambda s: s.rolling(20, min_periods=15).std())
    p["f_vol60"] = r.groupby(p["code"], observed=True).transform(lambda s: s.rolling(60, min_periods=40).std())
    p["f_amt20"] = p["amount"].groupby(p["code"], observed=True).transform(lambda s: s.rolling(20, min_periods=15).mean())
    p["f_amt60"] = p["amount"].groupby(p["code"], observed=True).transform(lambda s: s.rolling(60, min_periods=40).mean())
    p["f_amt_chg"] = p["f_amt20"] / p["f_amt60"] - 1
    illiq = (r.abs() / (p["amount"] / 1e8)).groupby(p["code"], observed=True).transform(lambda s: s.rolling(20, min_periods=15).mean())
    p["f_illiq"] = np.log1p(illiq.clip(0, 500))
    p["f_logamt"] = np.log(p["f_amt20"].clip(lower=1e6))
    p["f_max20"] = r.groupby(p["code"], observed=True).transform(lambda s: s.rolling(20, min_periods=15).max())
    p["f_skew20"] = r.groupby(p["code"], observed=True).transform(lambda s: s.rolling(20, min_periods=15).skew())
    l20 = p["low"].groupby(p["code"], observed=True).transform(lambda s: s.rolling(20, min_periods=15).min())
    h20 = p["high"].groupby(p["code"], observed=True).transform(lambda s: s.rolling(20, min_periods=15).max())
    p["f_pos20"] = (p["close"] - l20) / (h20 - l20).replace(0, np.nan)
    p["f_turnchg"] = p["volume"].groupby(p["code"], observed=True).transform(
        lambda s: s.rolling(5, min_periods=5).mean() / s.rolling(60, min_periods=40).mean() - 1)
    p["f_hi250"] = p["close"] / p["high"].groupby(p["code"], observed=True).transform(
        lambda s: s.rolling(250, min_periods=120).max()) - 1
    p["f_lo250"] = p["close"] / p["low"].groupby(p["code"], observed=True).transform(
        lambda s: s.rolling(250, min_periods=120).min()) - 1
    p["f_gap"] = p["open"] / g["close"].shift(1) - 1

    log("计算标签…")
    p["fwd20"] = g["close"].shift(-20) / p["close"] - 1
    mkt20 = p.groupby("date", observed=True)["fwd20"].transform("mean")
    p["excess20"] = p["fwd20"] - mkt20

    feat = ["f_mom5", "f_mom20", "f_mom60", "f_rev1", "f_vol20", "f_vol60", "f_amt_chg",
            "f_illiq", "f_logamt", "f_max20", "f_skew20", "f_pos20", "f_turnchg", "f_hi250", "f_lo250", "f_gap"]
    p = p[["date", "code", "close", "amount", "fwd20", "excess20", "is_st", "f_amt20", "f_hist"] + feat]
    p.to_parquet(fp, index=False)
    log("特征写入 %s，行数 %d" % (fp, len(p)))
    return p


def _caliber_report(pr, panel_path):
    """若提供含次日 OHLC 的面板，按三套执行口径复核预测前 TOP_N 名单。"""
    if not panel_path:
        return None
    cols = ["date", "code", "close", "next_open", "next_close", "next_low", "limit_up_next"]
    pan = pd.read_parquet(panel_path)
    miss = [c for c in cols if c not in pan.columns]
    if miss:
        log("执行口径复核跳过：面板缺列 %s" % miss)
        return None
    pan = pan[cols].copy()
    pan["code"] = pan["code"].astype(str).str.zfill(6)
    pan["date"] = pd.to_datetime(pan["date"])
    sel = pr[["date", "code", "pred"]].copy()
    sel["date"] = pd.to_datetime(sel["date"])
    sel["code"] = sel["code"].astype(str).str.zfill(6)
    m = sel.merge(pan, on=["date", "code"], how="inner")
    m = m.sort_values(["date", "pred"], ascending=[True, False])
    picks = m.groupby("date", group_keys=False).head(TOP_N)
    rows = picks.to_dict("records")
    out = {c: apply_execution_caliber(rows, c) for c in
           ("close_next", "next_open", "limit_price_fill")}
    log("\n【执行口径对照】%s ~ %s（%d 个持仓行）" %
        (str(picks["date"].min())[:10], str(picks["date"].max())[:10], len(rows)))
    for k, v in out.items():
        log("  %-16s 成交率 %.1f%%  均值 %.3f%%  拒单 %s" %
            (k, v["fill_rate"] * 100, v["mean_ret"] * 100, v["reject_reasons"]))
    return {k: {kk: vv for kk, vv in v.items() if kk != "returns"} for k, v in out.items()}


def main(argv=None):
    ap = argparse.ArgumentParser(description="步天 ML 离线滚动重训与模拟")
    ap.add_argument("--cost-profile", choices=sorted(COST_PROFILES), default="legacy",
                    help="成本口径；默认 legacy 保持历史结果不变")
    ap.add_argument("--caliber-panel", default="",
                    help="含 close/next_open/next_close/next_low/limit_up_next 的面板路径，用于三口径复核")
    args = ap.parse_args(argv)
    cost_rate = COST_PROFILES[args.cost_profile]
    t0 = time.time()
    p = build_features()
    ind = pd.read_csv(os.path.join(BASE, "industry.csv"), dtype={"code": str})
    ind_map = dict(zip(ind["code"].str.zfill(6), ind["industry"]))
    p["industry"] = p["code"].map(ind_map).fillna("未分类")

    feat = [c for c in p.columns if c.startswith("f_") and c != "f_hist"]
    # 可交易域：剔除上市不满 250 个交易日的新股（新股打新效应会污染 ML 排序）
    trad = p[(p["close"] >= 1) & (p["f_amt20"] >= MIN_AMT) & (~p["is_st"].astype(bool))
             & (p["f_hist"] >= 250)].copy()
    trad = trad.dropna(subset=feat)
    log("可交易行 %d，日期 %s ~ %s" % (len(trad), trad["date"].min().date(), trad["date"].max().date()))

    dates = np.array(sorted(trad["date"].unique()))
    year_of = pd.Series(pd.to_datetime(dates).year, index=dates)
    preds = []
    for y in range(2020, 2027):
        tr_end = dates[year_of == y - 1]
        if len(tr_end) == 0:
            continue
        tr_end = tr_end[-31] if len(tr_end) > 31 else tr_end[0]  # 剔除最后 30 个交易日，切断目标泄漏
        train = trad[(trad["date"] <= tr_end)].dropna(subset=["excess20"])
        test = trad[(trad["date"] >= dates[year_of == y][0]) & (trad["date"] <= dates[year_of == y][-1])]
        if len(train) < 10000 or len(test) < 1000:
            continue
        m = HistGradientBoostingRegressor(max_iter=180, learning_rate=0.05, max_depth=6,
                                          min_samples_leaf=300, l2_regularization=1.0,
                                          early_stopping=False, random_state=7)
        m.fit(train[feat].values, train["excess20"].values)
        test = test.copy()
        test["pred"] = m.predict(test[feat].values)
        preds.append(test[["date", "code", "pred", "fwd20", "industry", "close", "f_amt20"]])
        log("  %d 训练 %d 行 → 预测 %d 行" % (y, len(train), len(test)))

    pr = pd.concat(preds) if preds else pd.DataFrame()
    if len(pr) == 0:
        log("没有可用预测，退出")
        return
    pr.to_parquet(os.path.join(BASE, "ml_pred.parquet"), index=False)

    # 分层检验：预测分 10 档，看实际超额是否单调
    pr["q"] = pr.groupby("date", observed=True)["pred"].transform(lambda s: pd.qcut(s.rank(method="first"), 10, labels=False))
    lay = pr.groupby("q")["fwd20"].mean() * 100
    log("\n预测分 10 档的实际 20 日收益（%）：")
    log("  " + "  ".join("%d:%.2f" % (k, v) for k, v in lay.items()))
    mkt = p.groupby("date")["fwd20"].mean()
    log("  同期全市场等权平均 20 日收益 %.2f%%" % (mkt.loc[pr["date"].unique()].mean() * 100))

    # 组合模拟（含随机基准对照）
    rebal = dates[year_of >= 2020][::STEP]
    prev, nav, bench_nav, rows = [], 1.0, 1.0, []
    rng = np.random.default_rng(11)
    rand_nav = 1.0
    for d in rebal:
        snap = pr[pr["date"] == d].dropna(subset=["fwd20"])
        if len(snap) < 50:
            continue
        snap = snap.sort_values("pred", ascending=False)
        pick, ind_cnt = [], {}
        for c, ind_name in zip(snap["code"], snap["industry"]):
            if len(pick) >= TOP_N:
                break
            if MAX_IND and ind_cnt.get(ind_name, 0) >= MAX_IND:
                continue
            pick.append(c)
            ind_cnt[ind_name] = ind_cnt.get(ind_name, 0) + 1
        hold = snap[snap["code"].isin(pick)]
        r = float(hold["fwd20"].mean())
        turn = len(set(pick) - set(prev)) / max(len(pick), 1)
        net = r - turn * cost_rate
        nav *= (1 + net)

        # 随机对照：同一批股票里随机抽 10 只，行业限制同样生效
        shuf = snap.sample(frac=1.0, random_state=int(rng.integers(1 << 30)))
        rp, rc = [], {}
        for c0, ind0 in zip(shuf["code"], shuf["industry"]):
            if len(rp) >= TOP_N:
                break
            if MAX_IND and rc.get(ind0, 0) >= MAX_IND:
                continue
            rp.append(c0)
            rc[ind0] = rc.get(ind0, 0) + 1
        rand_nav *= (1 + float(snap[snap["code"].isin(rp)]["fwd20"].mean()) - 0.89 * cost_rate)

        bench_nav *= (1 + float(snap["fwd20"].mean()))
        rows.append((d, r, turn, nav, rand_nav))
        prev = pick

    c = pd.DataFrame(rows, columns=["date", "ret", "turn", "nav", "rand_nav"])
    yrs = (pd.Timestamp(c["date"].iloc[-1]) - pd.Timestamp(c["date"].iloc[0])).days / 365.25
    ann = c["nav"].iloc[-1] ** (1 / yrs) - 1
    b_ann = bench_nav ** (1 / yrs) - 1
    dd = (c["nav"] / c["nav"].cummax() - 1).min()
    shp = c["ret"].mean() / c["ret"].std() * np.sqrt(252 / STEP)
    log("\n【机器学习组合】%s ~ %s（%.2f 年）｜成本口径 %s = %.1fbp" %
        (c["date"].iloc[0].date(), c["date"].iloc[-1].date(), yrs,
         args.cost_profile, cost_rate * 10000))
    _caliber_report(pr, args.caliber_panel)
    log("  年化 %.2f%%  基准 %.2f%%  超额 %.2f%%  最大回撤 %.1f%%  夏普 %.2f  年均换手 %.0f%%"
        % (ann * 100, b_ann * 100, (ann - b_ann) * 100, dd * 100, shp, c["turn"].mean() * 100))
    rann = c["rand_nav"].iloc[-1] ** (1 / yrs) - 1
    rdd = (c["rand_nav"] / c["rand_nav"].cummax() - 1).min()
    log("  随机对照（同域随机抽 10 只）年化 %.2f%%  回撤 %.1f%%" % (rann * 100, rdd * 100))
    c.to_csv(os.path.join(BASE, "ml_sim.csv"), index=False, encoding="utf-8-sig")

    c["year"] = pd.to_datetime(c["date"]).dt.year
    for y, d in c.groupby("year"):
        yr_ret = (1 + d["ret"]).prod() ** (252 / STEP / len(d)) - 1
        log("  %d  %+.1f%%  （%d 期）" % (y, yr_ret * 100, len(d)))

    # 最近一期名单，供人工核对
    nm = pd.read_parquet(os.path.join(BASE, "panel_all.parquet"), columns=["code", "name"]).drop_duplicates("code")
    nm["code"] = nm["code"].astype(str).str.zfill(6)
    nmap = dict(zip(nm["code"], nm["name"]))
    last = pr[pr["date"] == pr["date"].max()].sort_values("pred", ascending=False).head(12)
    log("\n最近一期（%s）预测前 12：" % str(pr["date"].max())[:10])
    for _, r0 in last.iterrows():
        log("  %s %-8s pred=%+.3f" % (r0["code"], nmap.get(r0["code"], ""), r0["pred"]))
    log("耗时 %.0f 秒" % (time.time() - t0))


if __name__ == "__main__":
    main()
