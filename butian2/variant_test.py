# coding=utf-8
r"""P2D/P2E 预注册变体检验：同一信号日集合上的信号构成变体对照。

背景（来自 P2A 归因与 P2B 配置排名，均为同一样本内的观察）：
  - 四因子合成式 z(mom20) - z(vol20) + z(logliq) - z(rev5) 中，+z(logliq)
    与该因子自身 rank IC 方向（显著为负）冲突，抵消了低波动贡献；
  - 纯 -z(vol20) 方向拥有最强单一因子 IC（t=-4.64）。

预注册假设（2027-01-01 记入 theory 仓 research/trial_ledger.csv，先记账后跑数）：
  P2D：去掉 +z(logliq) 项（保留流动性 70% 筛选）相对原始合成式有正向配对差；
  P2E：纯低波动组合自身 mean>0 且 t>=2 为弱证据，相对原始配对差 t>=2 为强证据。

诚实边界（必须在结论中携带）：
  1. 两条假设都从同一样本的观察衍生而来，在原样本上检验**不是样本外**；
     选择效应折减应计入（P2B 的 27 个配置 + 本次 2 个新试验）。
  2. 样本为 86 只非随机子集（创业板层缺失），禁止外推为全市场。
  3. 无论支持与否，结果只回填账本，不得据此直接改生产参数。

用法：
  python butian2/variant_test.py --cache-dir <私有样本目录> --out <报告.json>
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from execution_model import CostModel  # noqa: E402
from p2_empirical import (BLOCK, HOLD, MIN_CROSS, N_BOOT, SEED, STEP, TOP_N,
                          WARMUP, _features, _limit_up_price, _z,
                          build_trades)
from p2_sample import read_panel  # noqa: E402

VARIANTS = {
    # name -> (是否保留流动性筛选, score 构造函数(z 值字典 -> 分数数组))
    "orig": (True, lambda z: z["mom"] - z["vol"] + z["liq"] - z["rev"]),
    "no_liq": (True, lambda z: z["mom"] - z["vol"] - z["rev"]),      # P2D
    "lowvol": (True, lambda z: -z["vol"]),                            # P2E
}
COST_SCENARIOS = ("explicit_post_31_2bp", "explicit_post_plus_20bp")
CALIBERS = ("close_next", "next_open", "limit_price_fill")


def build_trades_variant(panel, variant):
    """与 p2_empirical.build_trades 完全同构，仅信号构成可替换。

    保持：共同起点规则、流动性前 70% 筛选、TOP_N、三口径买入价、涨停代理。
    """
    keep_liq, score_fn = VARIANTS[variant]
    assert keep_liq, "本轮全部变体均保留流动性筛选"
    feats = {code: _features(rows) for code, rows in panel.items()}
    by_date = {code: {r[0]: i for i, r in enumerate(rows)}
               for code, rows in panel.items()}
    all_dates = sorted({r[0] for rows in panel.values() for r in rows})
    ready_cnt = {}
    for rows in panel.values():
        for r in rows[WARMUP:]:
            ready_cnt[r[0]] = ready_cnt.get(r[0], 0) + 1
    eligible = [d for d in all_dates if ready_cnt.get(d, 0) >= MIN_CROSS]
    start_i = all_dates.index(eligible[0]) if eligible else 0
    sig_dates = all_dates[start_i:-HOLD - 2:STEP]
    records = []
    for t in sig_dates:
        cross = [(code, f) for code, fd in feats.items() if t in fd
                 for f in (fd[t],)]
        if len(cross) < MIN_CROSS:
            continue
        score = score_fn({
            "mom": _z([f["mom20"] for _, f in cross]),
            "vol": _z([f["vol20"] for _, f in cross]),
            "liq": _z([f["logliq"] for _, f in cross]),
            "rev": _z([f["rev5"] for _, f in cross]),
        })
        lq = [f["logliq"] for _, f in cross]
        liq_cut = float(np.quantile(lq, 0.30))
        elig = [i for i in range(len(cross)) if lq[i] >= liq_cut]
        elig.sort(key=lambda i: score[i], reverse=True)
        for i in elig[:TOP_N]:
            code, _ = cross[i]
            rows = panel[code]
            idx = by_date[code]
            if t not in idx:
                continue
            k = idx[t]
            if k + HOLD + 1 >= len(rows):
                continue
            s0, n1 = rows[k], rows[k + 1]
            n2 = rows[k + HOLD + 1]
            prev_close = s0[2]
            lim_up = _limit_up_price(code, prev_close)
            lp = min(n1[1], round(prev_close * 1.005, 2))
            locked = n1[1] >= lim_up - 0.001
            touched = n1[4] <= lp
            records.append({
                "date": t, "code": code,
                "buy": {
                    "close_next": prev_close if not locked else math.nan,
                    "next_open": n1[1] if not locked else math.nan,
                    "limit_price_fill": (min(n1[1], lp)
                                         if (not locked and touched) else math.nan),
                },
                "sell": n2[2], "locked": locked, "touched": touched,
            })
    return records, sig_dates


def _composite_ic(panel, sig_dates, variant, n_boot=2000):
    """变体合成分在信号日上的 Spearman rank IC（fwd20 超额收益，无成本）。"""
    keep_liq, score_fn = VARIANTS[variant]
    feats = {code: _features(rows) for code, rows in panel.items()}
    closes = {code: np.array([r[2] for r in rows], dtype=float)
              for code, rows in panel.items()}
    idx_of = {code: {r[0]: i for i, r in enumerate(rows)}
              for code, rows in panel.items()}
    ics = []
    for t in sig_dates:
        cross = [(code, f) for code, fd in feats.items() if t in fd
                 for f in (fd[t],)]
        if len(cross) < MIN_CROSS:
            continue
        score = score_fn({
            "mom": _z([f["mom20"] for _, f in cross]),
            "vol": _z([f["vol20"] for _, f in cross]),
            "liq": _z([f["logliq"] for _, f in cross]),
            "rev": _z([f["rev5"] for _, f in cross]),
        })
        fwd, keep = [], []
        for j, (code, _) in enumerate(cross):
            k = idx_of[code][t]
            if k + 20 < len(closes[code]):
                fwd.append(closes[code][k + 20] / closes[code][k] - 1.0)
                keep.append(j)
        if len(fwd) < MIN_CROSS:
            continue
        fwd = np.array(fwd)
        fwd = fwd - float(np.mean(fwd))     # 横截面超额
        sc = score[keep]
        # Spearman：秩相关
        rs = np.argsort(np.argsort(sc, kind="mergesort")).astype(float)
        rf = np.argsort(np.argsort(fwd, kind="mergesort")).astype(float)
        rs -= rs.mean(); rf -= rf.mean()
        denom = math.sqrt(float(rs @ rs) * float(rf @ rf))
        ics.append(float(rs @ rf) / denom if denom > 0 else math.nan)
    x = np.asarray([v for v in ics if np.isfinite(v)])
    if len(x) < 5 or float(np.std(x, ddof=1)) <= 0:
        return {"n_dates": len(x), "ic_mean": float(np.mean(x)) if len(x) else math.nan,
                "t": math.nan}
    return {"n_dates": len(x), "ic_mean": float(np.mean(x)),
            "t": float(np.mean(x))
            / (float(np.std(x, ddof=1)) / math.sqrt(len(x)))}


def _diff_stats(diffs):
    """配对差序列（每调仓日一个值）：按日 t 与环形块状 bootstrap 区间。"""
    x = np.asarray([v for v in diffs if np.isfinite(v)])
    if len(x) < 5:
        return {"n_days": len(x), "mean": math.nan, "t": math.nan,
                "boot_lo": math.nan, "boot_hi": math.nan}
    mu = float(np.mean(x))
    t = mu / (float(np.std(x, ddof=1)) / math.sqrt(len(x)))
    rng = np.random.default_rng(SEED)
    n = len(x)
    blk = min(BLOCK, max(1, n // 2))
    nb = max(2, int(math.ceil(n / blk)))
    starts = rng.integers(0, n, size=(N_BOOT, nb))
    idx = ((starts[:, :, None] + np.arange(blk)[None, None, :]) % n)\
        .reshape(N_BOOT, -1)[:, :n]
    boots = np.mean(x[idx], axis=1)
    return {"n_days": n, "mean": mu, "t": t,
            "boot_lo": float(np.quantile(boots, 0.025)),
            "boot_hi": float(np.quantile(boots, 0.975))}


def run_panel(panel, meta):
    cm = CostModel()
    cost = cm.round_trip_bp("2026-01-01") / 10000.0      # 显式双边 31.2bp
    scenarios = {s: cost + (20.0 if "plus_20" in s else 0.0) / 10000.0
                 for s in COST_SCENARIOS}
    # 回归一致性：orig 变体与 p2_empirical.build_trades 必须选出同一批标的
    orig_records, sig_dates = build_trades_variant(panel, "orig")
    ref = build_trades(panel, meta)
    orig_keys = [(r["date"], r["code"]) for r in orig_records]
    ref_keys = [(r["date"], r["code"]) for r in ref]
    regression_match = orig_keys == ref_keys

    per_variant = {}
    daily_by_variant = {}
    for name in VARIANTS:
        recs, _ = (build_trades_variant(panel, name) if name != "orig"
                   else (orig_records, sig_dates))
        cal_out, daily_map = {}, {}
        for cal in CALIBERS:
            sc_out = {}
            for sname, c in scenarios.items():
                by_day = {}
                for tr in recs:
                    b = tr["buy"][cal]
                    if not np.isfinite(b) or b <= 0 or tr["sell"] <= 0:
                        continue
                    r = tr["sell"] / b - 1.0 - c
                    by_day.setdefault(tr["date"], []).append(r)
                daily = [float(np.mean(v)) for _, v in sorted(by_day.items())]
                sc_out[sname] = {
                    "n_rebalances": len(daily),
                    "mean_per_rebalance": float(np.mean(daily)) if daily else math.nan,
                    "t": (float(np.mean(daily))
                          / (float(np.std(daily, ddof=1)) / math.sqrt(len(daily)))
                          if len(daily) > 1 and float(np.std(daily, ddof=1)) > 0
                          else math.nan),
                    "annualized": (float(np.mean(daily)) * 252 / STEP
                                   if daily else math.nan),
                }
                daily_map[(cal, sname)] = dict(zip(sorted(by_day), daily))
            cal_out[cal] = sc_out
        per_variant[name] = {
            "n_orders": len(recs),
            "fill_rate_close_next": (sum(1 for r in recs
                                         if np.isfinite(r["buy"]["close_next"]))
                                     / max(len(recs), 1)),
            "calibers": cal_out,
            "composite_ic_fwd20": _composite_ic(panel, sig_dates, name),
        }
        daily_by_variant[name] = daily_map

    # 预注册配对差（close_next × explicit_post_31_2bp，同一调仓日集合）
    base = ("close_next", "explicit_post_31_2bp")
    d_orig = daily_by_variant["orig"][base]
    pairs = {}
    for name in ("no_liq", "lowvol"):
        d_v = daily_by_variant[name][base]
        common = sorted(set(d_orig) & set(d_v))
        diffs = [d_v[d] - d_orig[d] for d in common]
        pairs["%s_minus_orig" % name] = _diff_stats(diffs)
    pairs["no_liq_minus_lowvol"] = _diff_stats(
        [daily_by_variant["no_liq"][base][d] - daily_by_variant["lowvol"][base][d]
         for d in sorted(set(daily_by_variant["no_liq"][base])
                         & set(daily_by_variant["lowvol"][base]))])

    # 预注册判定（口径见模块 docstring / 账本 decision_rule）
    d_nl = pairs["no_liq_minus_orig"]
    verdict_pd = ("supported" if (d_nl["mean"] > 0 and d_nl["t"] >= 2.0
                                  and d_nl["boot_lo"] > 0) else "not_supported")
    lv_self = per_variant["lowvol"]["calibers"]["close_next"]\
        ["explicit_post_31_2bp"]
    d_pe = pairs["lowvol_minus_orig"]
    verdict_pe = ("strong" if (lv_self["mean_per_rebalance"] > 0
                               and lv_self["t"] >= 2.0 and d_pe["t"] >= 2.0)
                  else ("weak" if (lv_self["mean_per_rebalance"] > 0
                                   and lv_self["t"] >= 2.0) else "none"))

    return {
        "preregistration": {
            "ledger": "theory仓 research/trial_ledger.csv P2D-PREREG/P2E-PREREG",
            "date": "2027-01-01",
            "honesty_note": "两条假设均由同一样本观察衍生，本检验非样本外；"
                            "选择效应折减计入 P2B 27 配置 + 本次 2 试验",
        },
        "regression_match_p2_empirical": regression_match,
        "dataset": {"n_codes": len(meta["codes"]), "start": meta["start"],
                    "end": meta["end"], "dataset_sha256": meta["dataset_sha256"]},        "n_sig_dates": len(sig_dates),
        "variants": per_variant,
        "paired_diffs": pairs,
        "verdicts": {"P2D_no_liq": verdict_pd, "P2E_lowvol": verdict_pe},
    }


def _self_test():
    """合成面板：高波动股票未来收益更低 → lowvol/no_liq 应优于 orig。"""
    rng = np.random.default_rng(SEED)
    n_days, n_codes = 700, 40
    dates = ["d%04d" % i for i in range(n_days)]
    # 每只股票一个固定波动档位：低波动有正漂移，高波动有负漂移
    # （漂移幅度收敛在 ±0.02 内，避免乘性路径溢出/价格转负）
    vols = np.linspace(0.004, 0.020, n_codes)
    drifts = 0.002 - 0.75 * vols           # 波动越高漂移越低（低波动异象）
    panel = {}
    for j in range(n_codes):
        code = "sh60%02d" % j
        c = np.empty(n_days)
        c[0] = 10.0
        for i in range(1, n_days):
            r = drifts[j] + vols[j] * rng.standard_normal()
            c[i] = c[i - 1] * (1.0 + r)
        v = np.full(n_days, 5e5 - j * 1e4)   # 成交额与波动负相关（模拟真实截面）
        panel[code] = [(dates[i], c[i] * 0.99, c[i], c[i] * 1.01, c[i] * 0.98,
                        float(v[i])) for i in range(n_days)]
    meta = {"codes": sorted(panel), "start": dates[0], "end": dates[-1],
            "source": "synthetic", "seed": SEED, "adjust": "qfq",
            "dataset_sha256": "test", "scope_warning": "synthetic",
            "failures": [], "captured_at": "test"}
    # 回归一致性：orig 变体与 p2_empirical.build_trades 选出同一批标的
    a, _ = build_trades_variant(panel, "orig")
    b = build_trades(panel, meta)
    assert [(r["date"], r["code"]) for r in a] == \
        [(r["date"], r["code"]) for r in b], "orig 变体与基线选出标的不一致"
    assert len(a) > 0
    rep = run_panel(panel, meta)
    assert rep["regression_match_p2_empirical"] is True
    # 低波动异象成立的方向性：纯低波动 IC 应为正（-vol 组合分与未来收益正相关）
    ic_lv = rep["variants"]["lowvol"]["composite_ic_fwd20"]
    assert ic_lv["ic_mean"] > 0, ic_lv
    # 配对差结构完整
    for k in ("no_liq_minus_orig", "lowvol_minus_orig", "no_liq_minus_lowvol"):
        assert "mean" in rep["paired_diffs"][k]
    return {"ok": True, "n_orders_orig": len(a),
            "ic_lowvol": round(ic_lv["ic_mean"], 4)}


def run(cache_dir):
    panel, meta = read_panel(cache_dir)
    return run_panel(panel, meta)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache-dir", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        print(json.dumps(_self_test(), ensure_ascii=False))
        return 0
    if not a.cache_dir:
        ap.error("--cache-dir 为必填（--self-test 除外）")
    rep = run(os.path.abspath(a.cache_dir))
    txt = json.dumps(rep, ensure_ascii=False, indent=2)
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(txt + "\n")
        print("WROTE", a.out)
    else:
        print(txt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
