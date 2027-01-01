# coding=utf-8
r"""市场状态闸门的历史探针（C 级探索，预注册于本文件头）。

目的：butian2/market_state.py 的四档风险预算使用换手比、两融趋势、ETF 流向、
板块比价，这些序列不在 P2 样本内。本模块只能回答一个更窄的问题：
「用样本内可得的市场状态变量（动量、宽度）做 PIT 闸门，历史上是否会改善
简化信号的收益/回撤？」——它检验的是「状态闸门」这一设计思想，不是
market_state.py 的具体参数。

预注册判定规则（写于跑数据之前，避免事后挑选）：
  - 候选闸门仅两个：mkt_mom20（横截面 mom20 等权均值）、breadth20
    （收盘价高于自身 20 日均线的股票占比）；方向各正反两用，共 4 个假设。
  - 阈值用 expanding 中位数（仅用该日及之前数据，PIT），不用全样本分位。
  - 判定：若存在闸门使按日 t 绝对值提高 ≥50% 且最大回撤下降 ≥20%，
    记「支持状态闸门思想」；否则记「不支持」。显式 C 级：单一市场、
    非随机子集、未按多重检验校正、网格即全部假设空间。

用法：
  python butian2/regime_probe.py --cache-dir <私有样本目录> --out <报告.json>
  python butian2/regime_probe.py --self-test
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from p2_empirical import HOLD, build_trades, read_panel  # noqa: E402
from execution_model import CostModel  # noqa: E402

GATES = ("mkt_mom20", "breadth20")


def _limit_up_price(code, prev_close):
    rate = 0.20 if code.startswith(("sh688", "sz30")) else 0.10
    return round(prev_close * (1.0 + rate) + 1e-9, 2)


def build_rebalance_returns(panel):
    """与 p2_empirical 相同的信号与选择逻辑，返回每调仓日组合收益（close_next，显式成本）。"""
    from p2_empirical import _features, _z, MIN_CROSS, TOP_N, WARMUP  # noqa: E402
    feats = {code: _features(rows) for code, rows in panel.items()}
    closes = {code: np.array([r[2] for r in rows], dtype=float)
              for code, rows in panel.items()}
    opens = {code: np.array([r[1] for r in rows], dtype=float)
             for code, rows in panel.items()}
    idx_of = {code: {r[0]: i for i, r in enumerate(rows)}
              for code, rows in panel.items()}
    all_dates = sorted({r[0] for rows in panel.values() for r in rows})
    ready_cnt = {}
    for rows in panel.values():
        for r in rows[WARMUP:]:
            ready_cnt[r[0]] = ready_cnt.get(r[0], 0) + 1
    eligible = [d for d in all_dates if ready_cnt.get(d, 0) >= MIN_CROSS]
    start_i = all_dates.index(eligible[0]) if eligible else 0
    sig_dates = all_dates[start_i:-HOLD - 2:20]
    cost = CostModel().round_trip_bp("2026-01-01") / 10000.0
    out = {}
    for t in sig_dates:
        items = [(code, f) for code, fd in feats.items() if t in fd for f in (fd[t],)]
        if len(items) < MIN_CROSS:
            continue
        m = np.array([f["mom20"] for _, f in items])
        vl = np.array([f["vol20"] for _, f in items])
        lq = np.array([f["logliq"] for _, f in items])
        rv = np.array([f["rev5"] for _, f in items])
        score = _z(m) - _z(vl) + _z(lq) - _z(rv)
        liq_cut = float(np.quantile(lq, 0.30))
        elig = [i for i, (_, f) in enumerate(items) if f["logliq"] >= liq_cut]
        elig.sort(key=lambda i: score[i], reverse=True)
        rets = []
        for i in elig[:TOP_N]:
            code = items[i][0]
            k = idx_of[code][t]
            if k + HOLD + 1 >= len(closes[code]):
                continue
            prev_close = closes[code][k]
            lim_up = _limit_up_price(code, prev_close)
            if opens[code][k + 1] >= lim_up - 0.001:
                continue
            rets.append(closes[code][k + HOLD + 1] / prev_close - 1.0 - cost)
        if rets:
            out[t] = float(np.mean(rets))
    return out


def gate_variables(panel):
    """每个信号日的闸门变量（仅用信号日及之前数据）。

    日期索引只建一次（原实现在信号日循环内重建，为 O(信号日×股票×行数)）。
    """
    from p2_empirical import MIN_CROSS, WARMUP  # noqa: E402
    all_dates = sorted({r[0] for rows in panel.values() for r in rows})
    ready_cnt = {}
    for rows in panel.values():
        for r in rows[WARMUP:]:
            ready_cnt[r[0]] = ready_cnt.get(r[0], 0) + 1
    eligible = [d for d in all_dates if ready_cnt.get(d, 0) >= MIN_CROSS]
    start_i = all_dates.index(eligible[0]) if eligible else 0
    sig_dates = all_dates[start_i:-HOLD - 2:20]
    idx_of = {code: {r[0]: i for i, r in enumerate(rows)}
              for code, rows in panel.items()}
    closes = {code: np.array([r[2] for r in rows], dtype=float)
              for code, rows in panel.items()}
    out = {}
    for t in sig_dates:
        mom, br, n = [], 0, 0
        for code in panel:
            if t not in idx_of[code]:
                continue
            k = idx_of[code][t]
            if k < 20:
                continue
            c = closes[code][k - 19:k + 1]
            mom.append(c[-1] / c[0] - 1.0)
            n += 1
            if c[-1] > float(np.mean(c)):
                br += 1
        if n >= MIN_CROSS:
            out[t] = {"mkt_mom20": float(np.mean(mom)),
                      "breadth20": br / n}
    return out


def expanding_median_budget(vals):
    """PIT 预算序列：当日值 >= 此前 expanding 中位数 → 1.0，否则 0.5。

    首日（无历史中位数）默认 1.0。
    """
    out, hist = {}, []
    for i, (d, v) in enumerate(sorted(vals.items())):
        med = float(np.median(hist)) if hist else None
        out[d] = 1.0 if (med is None or v >= med) else 0.5
        hist.append(v)
    return out


def _perf(dates, rets, budgets):
    """预算加权后的收益统计：均值、t、复利最大回撤。rets 为每次调仓收益。"""
    d = np.array(dates)
    r = np.array(rets, dtype=float)
    b = np.array([budgets.get(x, 0.0) for x in d])
    g = r * b
    mu = float(np.mean(g))
    sd = float(np.std(g, ddof=1)) if len(g) > 1 else math.nan
    t = mu / (sd / math.sqrt(len(g))) if sd and sd > 0 else math.nan
    eq = np.cumprod(1.0 + g)
    peak = np.maximum.accumulate(np.concatenate([[1.0], eq]))
    mdd = float(np.min(eq / peak[1:] - 1.0))
    return {"n": len(g), "mean": mu, "t": t, "max_drawdown": mdd}


def run(cache_dir):
    panel, meta = read_panel(cache_dir)
    rets = build_rebalance_returns(panel)
    gv = gate_variables(panel)
    dates = sorted(set(rets) & set(gv))
    r_list = [rets[d] for d in dates]
    base = _perf(dates, r_list, {x: 1.0 for x in dates})
    probes = {}
    for g in GATES:
        vals = {d: gv[d][g] for d in dates}
        series = expanding_median_budget(vals)
        for name, bud in (("ge_median_1.0_else_0.5", series),):
            probes["%s:%s" % (g, name)] = _perf(dates, r_list, bud)
    # 反方向：>= median → 0.5，否则 1.0
    for g in GATES:
        vals = {d: gv[d][g] for d in dates}
        series = expanding_median_budget(vals)
        inv = {d: (0.5 if b == 1.0 else 1.0) for d, b in series.items()}
        probes["%s:inverse" % g] = _perf(dates, r_list, inv)
    # 预注册判定（mdd 为负值：「下降≥20%」即 |mdd| 缩至 0.8 倍以内）
    verdict = "unsupported"
    for name, p in probes.items():
        if base["t"] and p["t"] and abs(p["t"]) >= 1.5 * abs(base["t"]) \
                and p["max_drawdown"] >= 0.8 * base["max_drawdown"]:
            verdict = "supported_by_%s" % name
            break
    return {
        "dataset": {"n_codes": len(meta["codes"]), "start": meta["start"],
                    "end": meta["end"], "dataset_sha256": meta["dataset_sha256"]},
        "preregistration": {
            "hypotheses": 4, "threshold": "expanding median（PIT）",
            "decision_rule": "某闸门使 |t| 提高≥50% 且最大回撤下降≥20% → 支持状态闸门思想",
            "grade": "C（单市场非随机子集、未做多重检验校正、网格即全部假设空间）",
        },
        "baseline": base,
        "probes": probes,
        "verdict": verdict,
        "scope_warning": "只检验「状态闸门」设计思想；不能验证 market_state.py 的具体参数",
    }


def _self_test():
    """合成面板：坏状态期收益为负 → mkt_mom20 闸门应改善均值与回撤（算术路径）。"""
    rng = np.random.default_rng(20261225)
    n_days, n_codes = 700, 40
    dates = ["d%04d" % i for i in range(n_days)]
    state = np.concatenate([np.full(350, 0.002), np.full(350, -0.003)])
    panel = {}
    for j in range(n_codes):
        code = "sh60%02d" % j
        c = np.empty(n_days)
        c[0] = 10.0
        for i in range(1, n_days):
            c[i] = c[i - 1] * (1 + state[i] + rng.normal(scale=0.01))
        v = rng.uniform(1e5, 1e6, size=n_days)
        panel[code] = [(dates[i], c[i] * 0.99, c[i], c[i] * 1.01, c[i] * 0.98,
                        float(v[i])) for i in range(n_days)]
    meta = {"codes": sorted(panel), "start": dates[0], "end": dates[-1],
            "dataset_sha256": "selftest", "source": "selftest",
            "captured_at": "selftest", "seed": 0, "adjust": "qfq",
            "scope_warning": ""}
    # monkeypatch read_panel 以复用 run 的完整管线
    import regime_probe as rp
    orig = rp.read_panel
    rp.read_panel = lambda _: (panel, meta)
    try:
        rep = rp.run("unused")
    finally:
        rp.read_panel = orig
    base, probes = rep["baseline"], rep["probes"]
    # 坏状态后半段：动量闸门应把后期预算压到 0.5，均值与回撤都应优于基准
    gate = probes["mkt_mom20:ge_median_1.0_else_0.5"]
    assert gate["mean"] > base["mean"], (base, gate)
    assert gate["max_drawdown"] > base["max_drawdown"], (base, gate)
    # expanding 中位数是 PIT 的：首日预算必为 1.0
    vals = {d: i * 0.001 for i, d in enumerate(dates[:10])}
    bud = expanding_median_budget(vals)
    assert list(bud.values())[0] == 1.0
    return {"ok": True, "base_mean": base["mean"], "gate_mean": gate["mean"],
            "base_mdd": base["max_drawdown"], "gate_mdd": gate["max_drawdown"]}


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
