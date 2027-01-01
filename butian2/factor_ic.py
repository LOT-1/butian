# coding=utf-8
r"""P2 简化四因子信号的归因分析：rank IC、期限衰减、年际与市场状态分解。

目的：p2_empirical.py 只回答「组合层面换成本/口径改变多少」，本模块回答
「收益来自哪个因子、随时间是否稳定、在什么市场状态下更好」。全部为样本内
描述统计，不构成新策略假设，不改变生产模型。

口径边界（与 p2_empirical.py 一致的沿用，新增的在此声明）：
  1. 信号与横截面选择逻辑复用 p2_empirical.build_trades 的同一规则，
     避免出现两套「同一信号」。
  2. IC 用信号日收盘 t 到 t+h 收盘的 close-to-close 超额收益
     （减当日横截面均值），不含成本与执行口径；与组合口径（t+1 买入）
     相差一天的建仓延迟，此处 IC 只做因子排序能力归因，不用于收益预测。
  3. 样本仍为 86 只非随机子集，结论禁止外推为全市场。

用法：
  python butian2/factor_ic.py --cache-dir <私有样本目录> --out <报告.json>
  python butian2/factor_ic.py --self-test
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from p2_empirical import (  # noqa: E402
    HOLD, MIN_CROSS, STEP, TOP_N, WARMUP, _features, _z, build_trades, read_panel,
)
from execution_model import CostModel  # noqa: E402

FACTORS = ("mom20", "vol20", "logliq", "rev5")
IC_HORIZONS = (5, 10, 20)


def _rank(x):
    """平均秩（并列取平均），返回 float 数组。"""
    x = np.asarray(x, dtype=float)
    order = np.argsort(x, kind="mergesort")
    ranks = np.empty(len(x), dtype=float)
    sx = x[order]
    i = 0
    while i < len(x):
        j = i
        while j + 1 < len(x) and sx[j + 1] == sx[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2.0 + 1.0
        i = j + 1
    return ranks


def rank_ic(factor, fwd):
    """单日 Spearman rank IC：因子秩与前向超额收益秩的 Pearson 相关。"""
    fr, rr = _rank(factor), _rank(fwd)
    fr -= fr.mean()
    rr -= rr.mean()
    d = float(np.sqrt((fr * fr).sum() * (rr * rr).sum()))
    if d <= 0:
        return math.nan
    return float((fr * rr).sum() / d)


def _ic_stats(ics):
    x = np.asarray(ics, dtype=float)
    x = x[np.isfinite(x)]
    if len(x) < 3:
        return {"n_dates": len(x), "ic_mean": math.nan, "icir": math.nan,
                "t": math.nan, "pct_positive": math.nan}
    sd = float(np.std(x, ddof=1))
    icir = float(np.mean(x) / sd) if sd > 0 else math.nan
    t = icir * math.sqrt(len(x)) if np.isfinite(icir) else math.nan
    return {"n_dates": len(x), "ic_mean": float(np.mean(x)), "icir": icir,
            "t": t, "pct_positive": float(np.mean(x > 0))}


def _daily_stats(daily, step=STEP):
    x = np.asarray(daily, dtype=float)
    x = x[np.isfinite(x)]
    if len(x) < 5:
        return {"n": len(x), "mean": math.nan, "annualized": math.nan, "t": math.nan}
    mu = float(np.mean(x))
    sd = float(np.std(x, ddof=1)) if len(x) > 1 else math.nan
    t = mu / (sd / math.sqrt(len(x))) if sd and sd > 0 else math.nan
    return {"n": len(x), "mean": mu, "annualized": mu * 252 / step, "t": t}


def build_forward(panel, meta):
    """每个信号日的横截面：因子值与各期限前向超额收益。

    前向超额 = c[k+h]/c[k] - 1 - 当日横截面均值（同一期限）。
    """
    feats = {code: _features(rows) for code, rows in panel.items()}
    all_dates = sorted({r[0] for rows in panel.values() for r in rows})
    ready_cnt = {}
    for rows in panel.values():
        for r in rows[WARMUP:]:
            ready_cnt[r[0]] = ready_cnt.get(r[0], 0) + 1
    eligible = [d for d in all_dates if ready_cnt.get(d, 0) >= MIN_CROSS]
    start_i = all_dates.index(eligible[0]) if eligible else 0
    sig_dates = all_dates[start_i:-IC_HORIZONS[-1] - 2:STEP]
    closes = {code: np.array([r[2] for r in rows], dtype=float)
              for code, rows in panel.items()}
    idx_of = {code: {r[0]: i for i, r in enumerate(rows)}
              for code, rows in panel.items()}
    snaps = []
    for t in sig_dates:
        items = [(code, f) for code, fd in feats.items() if t in fd for f in (fd[t],)]
        if len(items) < MIN_CROSS:
            continue
        rec = {"date": t, "n": len(items), "factors": {}, "fwd": {}}
        for f in FACTORS:
            rec["factors"][f] = np.array([fx[f] for _, fx in items])
        codes = [c for c, _ in items]
        for h in IC_HORIZONS:
            raw = []
            for code in codes:
                k = idx_of[code][t]
                if k + h >= len(closes[code]):
                    raw.append(math.nan)
                    continue
                raw.append(closes[code][k + h] / closes[code][k] - 1.0)
            arr = np.array(raw)
            m = float(np.nanmean(arr))
            rec["fwd"][h] = arr - m
        snaps.append(rec)
    return snaps


def ic_report(snaps):
    out = {}
    for f in FACTORS:
        stats = {}
        for h in IC_HORIZONS:
            ics = [rank_ic(s["factors"][f], s["fwd"][h]) for s in snaps]
            stats["h%d" % h] = _ic_stats(ics)
        out[f] = stats
    # 合成信号 IC（z 相加，符号与 p2_empirical 一致）
    ics_comp = []
    for s in snaps:
        comp = (_z(s["factors"]["mom20"]) - _z(s["factors"]["vol20"])
                + _z(s["factors"]["logliq"]) - _z(s["factors"]["rev5"]))
        ics_comp.append(rank_ic(comp, s["fwd"][IC_HORIZONS[-1]]))
    out["composite_h20"] = _ic_stats(ics_comp)
    return out


def yearly_report(panel, meta, trades=None):
    """组合层面按日历年分解（close_next 口径，显式双边成本）。"""
    trades = trades if trades is not None else build_trades(panel, meta)
    cost = CostModel().round_trip_bp("2026-01-01") / 10000.0
    by_year = {}
    for tr in trades:
        b = tr["buy"]["close_next"]
        if not np.isfinite(b) or b <= 0 or tr["sell"] <= 0:
            continue
        by_year.setdefault(tr["date"][:4], []).append(
            (tr["date"], tr["sell"] / b - 1.0 - cost))
    out = {}
    for y in sorted(by_year):
        rows = sorted(by_year[y])
        daily = [r for _, r in rows]
        out[y] = _daily_stats(daily)
    return out


def regime_report(snaps, panel, meta, trades=None):
    """按市场状态（横截面 mom20 均值的中位数分割）分解组合收益。

    状态变量在信号日仅用过去数据（mom20 本身即过去 20 日动量），
    分割点为全样本中位数——属于样本内描述，不构成可交易规则。
    """
    trades = trades if trades is not None else build_trades(panel, meta)
    cost = CostModel().round_trip_bp("2026-01-01") / 10000.0
    by_day = {}
    for tr in trades:
        b = tr["buy"]["close_next"]
        if not np.isfinite(b) or b <= 0 or tr["sell"] <= 0:
            continue
        by_day.setdefault(tr["date"], []).append(tr["sell"] / b - 1.0 - cost)
    daily = {d: float(np.mean(v)) for d, v in by_day.items()}
    mkt = {}
    for s in snaps:
        mkt[s["date"]] = float(np.mean(s["factors"]["mom20"]))
    common = sorted(set(daily) & set(mkt))
    vals = np.array([mkt[d] for d in common])
    med = float(np.median(vals))
    bull = [daily[d] for d in common if mkt[d] >= med]
    bear = [daily[d] for d in common if mkt[d] < med]
    return {"state_var": "横截面 mom20 等权均值（信号日可得）",
            "split": "样本中位数 %.4f" % med,
            "bull": _daily_stats(bull), "bear": _daily_stats(bear),
            "n_bull": len(bull), "n_bear": len(bear)}


def run(cache_dir):
    panel, meta = read_panel(cache_dir)
    snaps = build_forward(panel, meta)
    trades = build_trades(panel, meta)  # 年际与状态分解共用同一份交易记录
    return {
        "dataset": {"n_codes": len(meta["codes"]), "start": meta["start"],
                    "end": meta["end"], "dataset_sha256": meta["dataset_sha256"]},
        "method": {
            "ic": "单日 Spearman rank IC（因子秩 vs fwd 超额收益秩），按信号日等权",
            "icir_t": "t = ICIR * sqrt(n_dates)，未按周期重叠校正，仅作排序参考",
            "horizons": list(IC_HORIZONS),
            "scope": "86 只非随机子集；IC 为 close-to-close 无成本口径；样本内描述统计",
        },
        "ic": ic_report(snaps),
        "yearly_close_next_explicit": yearly_report(panel, meta, trades),
        "regime": regime_report(snaps, panel, meta, trades),
    }


def _self_test():
    """合成面板：植入动量因子真实排序能力，验证 IC 方向与年际/状态分解。"""
    rng = np.random.default_rng(SEED := 20261225)
    n_days, n_codes = 420, 40
    dates = ["d%04d" % i for i in range(n_days)]
    panel = {}
    latent = rng.normal(size=(n_days, n_codes))  # 潜在动量，逐日横截面
    for j in range(n_codes):
        code = "sh60%02d" % j
        c = np.empty(n_days)
        c[0] = 10.0
        mom_signal = np.cumsum(latent[:, j] * 0.0)  # 占位
        for i in range(1, n_days):
            # 收益 = 0.002 * 20 日前潜在动量排序分位（植入 IC）+ 噪声
            past = latent[max(0, i - 20):i, j].mean()
            r = 0.01 * past + rng.normal(scale=0.02)
            c[i] = max(c[i - 1] * (1 + r), 0.1)
        v = rng.uniform(1e5, 1e6, size=n_days)
        panel[code] = [(dates[i], c[i] * 0.99, c[i], c[i] * 1.01, c[i] * 0.98,
                        float(v[i])) for i in range(n_days)]
    meta = {"codes": sorted(panel), "start": dates[0], "end": dates[-1],
            "dataset_sha256": "selftest", "source": "selftest",
            "captured_at": "selftest", "seed": 0, "adjust": "qfq",
            "scope_warning": ""}
    snaps = build_forward(panel, meta)
    rep = ic_report(snaps)
    assert rep["mom20"]["h20"]["ic_mean"] > 0, rep["mom20"]["h20"]
    yr = yearly_report(panel, meta)
    assert yr and all("mean" in v for v in yr.values())
    rg = regime_report(snaps, panel, meta)
    assert rg["n_bull"] + rg["n_bear"] >= 3
    # rank_ic 对常数输入应返回 nan
    assert math.isnan(rank_ic(np.ones(10), np.arange(10.0)))
    return {"ok": True, "mom20_h20_ic": rep["mom20"]["h20"]["ic_mean"]}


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
        ap.error("--cache-dir 必填（或使用 --self-test）")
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
