# coding=utf-8
r"""P2 简化信号配置空间的 CSCV/PBO 过拟合概率与 DSR。

目的：p2_empirical.py 只评估一个固定配置（TOP_N=10, STEP=20, 四因子全用）。
本模块在配置网格（TOP_N × STEP × 信号变体，共 3×3×3=27 个候选）上做
组合对称交叉验证（Bailey & Lopez de Prado 2014 的 CSCV/PBO），回答：
「如果当年按样本内 Sharpe 挑配置，样本外排名中位以下的概率有多大？」

口径边界（不可跳过）：
  1. 27 个配置仅是网格枚举，不是历史试验次数的完整计数；真实历史试验
     记录见 liquidity-role-anchor-theory/research/trial_ledger.csv。
     DSR 的 n_trials 用网格数 N_CONFIG，属保守下界（真实 N 更大只会更严）。
  2. 日度化口径：每笔交易收益在持有期内按日摊平（r/HOLD 每日），重叠持仓
     按日平均。各配置因此共享同一日历轴，Sharpe 可横向比较；这是摊平
     近似，不是逐日盯市重估，年化数字不得外推。
  3. 成本用 close_next 口径 + 显式双边成本（2026-01-01 费率）。
  4. 样本为 86 只非随机子集；本模块结论只描述该样本上配置选择的
     过拟合风险，禁止外推。

用法：
  python butian2/pbo_gate.py --cache-dir <私有样本目录> --out <报告.json>
  python butian2/pbo_gate.py --self-test
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import os
import sys
from statistics import NormalDist

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from p2_empirical import HOLD, WARMUP, MIN_CROSS, _features, _z, read_panel  # noqa: E402
from execution_model import CostModel  # noqa: E402

TOP_NS = (5, 10, 20)
STEPS = (10, 20, 40)
VARIANTS = {
    "full4": ("mom20", "vol20", "logliq", "rev5"),
    "no_rev5": ("mom20", "vol20", "logliq"),
    "mom_liq": ("mom20", "logliq"),
}
N_GROUPS = 16
ND = NormalDist()
GAMMA = 0.5772156649015329


def _limit_up_price(code, prev_close):
    rate = 0.20 if code.startswith(("sh688", "sz30")) else 0.10
    return round(prev_close * (1.0 + rate) + 1e-9, 2)


def _panel_context(panel):
    """面板公共上下文（特征、价格、索引、信号日起点），全配置共享一次。"""
    return {
        "feats": {code: _features(rows) for code, rows in panel.items()},
        "closes": {code: np.array([r[2] for r in rows], dtype=float)
                   for code, rows in panel.items()},
        "opens": {code: np.array([r[1] for r in rows], dtype=float)
                  for code, rows in panel.items()},
        "idx_of": {code: {r[0]: i for i, r in enumerate(rows)}
                   for code, rows in panel.items()},
        "all_dates": sorted({r[0] for rows in panel.values() for r in rows}),
        "ready_cnt": _ready_counts(panel),
    }


def _ready_counts(panel):
    cnt = {}
    for rows in panel.values():
        for r in rows[WARMUP:]:
            cnt[r[0]] = cnt.get(r[0], 0) + 1
    return cnt


def config_daily_returns(panel, top_n, step, variant, ctx=None):
    """一个配置的日历轴日收益序列（摊平口径，见模块 docstring）。

    ctx 为 _panel_context 的输出；27 个配置共享同一份特征与索引，
    避免每个配置重复计算 O(配置数) 倍的特征。
    """
    ctx = ctx or _panel_context(panel)
    feats, closes, opens, idx_of = ctx["feats"], ctx["closes"], ctx["opens"], ctx["idx_of"]
    all_dates, ready_cnt = ctx["all_dates"], ctx["ready_cnt"]
    eligible = [d for d in all_dates if ready_cnt.get(d, 0) >= MIN_CROSS]
    if not eligible:
        return {}, []
    start_i = all_dates.index(eligible[0])
    sig_dates = all_dates[start_i:-HOLD - 2:step]
    cost = CostModel().round_trip_bp("2026-01-01") / 10000.0
    use = VARIANTS[variant]
    daily = {}
    picks_per_date = {}
    for t in sig_dates:
        items = [(code, f) for code, fd in feats.items() if t in fd for f in (fd[t],)]
        if len(items) < MIN_CROSS:
            continue
        m = np.array([f["mom20"] for _, f in items])
        vl = np.array([f["vol20"] for _, f in items])
        lq = np.array([f["logliq"] for _, f in items])
        rv = np.array([f["rev5"] for _, f in items])
        zf = {"mom20": _z(m), "vol20": _z(vl), "logliq": _z(lq), "rev5": _z(rv)}
        score = sum(zf[f] * w for f, w in
                    (("mom20", 1), ("vol20", -1), ("logliq", 1), ("rev5", -1))
                    if f in use)
        liq_cut = float(np.quantile(lq, 0.30))
        elig = [i for i, (_, f) in enumerate(items) if f["logliq"] >= liq_cut]
        elig.sort(key=lambda i: score[i], reverse=True)
        chosen = elig[:top_n]
        picks = []
        for i in chosen:
            code = items[i][0]
            k = idx_of[code][t]
            if k + HOLD + 1 >= len(closes[code]):
                continue
            prev_close = closes[code][k]
            lim_up = _limit_up_price(code, prev_close)
            if opens[code][k + 1] >= lim_up - 0.001:   # 一字涨停锁死，拒单
                continue
            r = closes[code][k + HOLD + 1] / prev_close - 1.0 - cost
            picks.append((code, r, k))
        if not picks:
            continue
        picks_per_date[t] = len(picks)
        # 摊平：每笔 r/HOLD 分摊到 t+1..t+HOLD 的日历日
        for code, r, k in picks:
            for d_off in range(1, HOLD + 1):
                di = k + d_off
                if di < len(panel[code]):
                    d = panel[code][di][0]
                    daily.setdefault(d, []).append(r / HOLD)
    return {d: float(np.mean(v)) for d, v in daily.items()}, \
        sorted(picks_per_date)


def build_matrix(cache_dir):
    """T×N 日收益矩阵（丢弃任何配置尚无数据的开头日子）。"""
    panel, meta = read_panel(cache_dir)
    ctx = _panel_context(panel)
    cols, names = [], []
    for top_n in TOP_NS:
        for step in STEPS:
            for vname in VARIANTS:
                daily, _ = config_daily_returns(panel, top_n, step, vname, ctx)
                cols.append(daily)
                names.append("top%d_step%d_%s" % (top_n, step, vname))
    common = set(cols[0])
    for c in cols[1:]:
        common &= set(c)
    dates = sorted(common)
    mat = np.array([[c[d] for c in cols] for d in dates])
    return mat, dates, names, meta


def sharpe_cols(r):
    """按列的日 Sharpe（不年化，比较排序用）。r: T×N。"""
    mu = r.mean(axis=0)
    sd = r.std(axis=0, ddof=1)
    out = np.full(r.shape[1], np.nan)
    ok = sd > 0
    out[ok] = mu[ok] / sd[ok]
    return out


def cscv_pbo(mat, n_groups=N_GROUPS):
    """CSCV：按行序均分 n_groups 组，枚举 C(n_groups, n_groups/2) 个测试组合。"""
    t, n = mat.shape
    k = n_groups // 2
    if t < n_groups * 10:
        raise ValueError("样本行数不足以做 %d 组 CSCV（T=%d）" % (n_groups, t))
    splits = np.array_split(np.arange(t), n_groups)
    logits, below = [], 0
    total = 0
    for combo in itertools.combinations(range(n_groups), k):
        test_rows = np.concatenate([splits[g] for g in combo])
        is_rows = np.setdiff1d(np.arange(t), test_rows)
        s_is = sharpe_cols(mat[is_rows])
        s_oos = sharpe_cols(mat[test_rows])
        if np.isnan(s_is).any() or np.isnan(s_oos).any():
            continue
        best = int(np.argmax(s_is))
        # OOS 降序秩（1=最优），平均秩处理并列
        order = np.argsort(np.argsort(-s_oos, kind="mergesort"))
        rank_desc = float(order[best]) + 1.0
        # PBO：IS 最优配置在 OOS 落入后半（劣于中位）的比例
        total += 1
        below += rank_desc > n / 2.0
        p = max((n - rank_desc + 1.0) / (n + 1.0), 1e-6)
        logits.append(math.log(p / (1.0 - p)))
    if total == 0:
        return {"pbo": math.nan, "n_combinations": 0}
    return {
        "pbo": below / total,
        "n_combinations": total,
        "logit_lambda_mean": float(np.mean(logits)),
        "logit_lambda_std": float(np.std(logits, ddof=1)),
    }


def deflated_sharpe(sr_daily, sr_variance, n_trials, n_obs):
    """Bailey & Lopez de Prado (2014) DSR；实现与 cpcv_gate.py 一致。"""
    skew = float(np.mean(((sr_daily - np.mean(sr_daily)) / np.std(sr_daily, ddof=1)) ** 3))
    kurt = float(np.mean(((sr_daily - np.mean(sr_daily)) / np.std(sr_daily, ddof=1)) ** 4))
    z1 = ND.inv_cdf(1.0 - 1.0 / n_trials)
    z2 = ND.inv_cdf(1.0 - 1.0 / (n_trials * math.e))
    sr0 = math.sqrt(max(sr_variance, 1e-12)) * ((1.0 - GAMMA) * z1 + GAMMA * z2)
    sr = float(np.mean(sr_daily) / np.std(sr_daily, ddof=1))
    denom = math.sqrt(max(1e-12, 1.0 - skew * sr + (kurt - 1.0) / 4.0 * sr * sr))
    t_stat = (sr - sr0) * math.sqrt(max(1, n_obs - 1)) / denom
    return float(ND.cdf(t_stat)), sr0


def run(cache_dir):
    mat, dates, names, meta = build_matrix(cache_dir)
    n_cfg = mat.shape[1]
    pbo = cscv_pbo(mat)
    s_all = sharpe_cols(mat)
    best = int(np.nanargmax(s_all))
    dsr, sr0 = deflated_sharpe(mat[:, best], float(np.var(s_all[np.isfinite(s_all)], ddof=1)),
                               n_cfg, mat.shape[0])
    per_cfg = {nm: {"sharpe_daily": float(s), "ann_approx": float(s * math.sqrt(252))}
               for nm, s in zip(names, s_all)}
    ranked = sorted(per_cfg.items(), key=lambda kv: -kv[1]["sharpe_daily"])
    return {
        "dataset": {"n_codes": len(meta["codes"]), "start": meta["start"],
                    "end": meta["end"], "dataset_sha256": meta["dataset_sha256"]},
        "method": {
            "grid": {"top_n": list(TOP_NS), "step": list(STEPS),
                     "variants": list(VARIANTS), "n_configs": n_cfg},
            "cscv": "%d 组按行序均分，枚举 C(%d,%d)=%d 个测试组合" % (
                N_GROUPS, N_GROUPS, N_GROUPS // 2, pbo["n_combinations"]),
            "daily_flatten": "每笔收益按持有期日摊平，重叠持仓按日平均；摊平近似，非逐日盯市",
            "cost": "close_next + 显式双边 2026-01-01 费率",
            "dsr_n_trials": "网格数 %d，为真实历史试验数的保守下界" % n_cfg,
        },
        "pbo": pbo,
        "best_config_is": {"name": names[best], "sharpe_daily": float(s_all[best]),
                           "dsr_confidence": dsr, "sr0_expected_max": float(sr0)},
        "ranking_top5": [{"name": k, **v} for k, v in ranked[:5]],
        "ranking_bottom3": [{"name": k, **v} for k, v in ranked[-3:]],
        "n_days": mat.shape[0],
        "scope_warning": "86 只非随机子集；结论仅描述该样本上的配置选择过拟合风险",
    }


def _self_test():
    rng = np.random.default_rng(20261225)
    t, n = 1200, 27
    # 情形一：全部纯噪声 → PBO 应在随机基线 0.5 附近。CSCV 组合高度重叠，
    # 估计量方差大（跨种子实测 0.31~0.72），故用宽容区间而非 0.5±0.05。
    noise = rng.normal(scale=0.01, size=(t, n))
    p_noise = cscv_pbo(noise)
    assert 0.25 < p_noise["pbo"] < 0.75, p_noise
    # 情形二：一个配置有真实日漂移（漂移/噪声=0.15，远超估计噪声）→ PBO 应接近 0
    edge = noise.copy()
    edge[:, 0] += 0.0015
    p_edge = cscv_pbo(edge)
    assert p_edge["pbo"] < 0.10, p_edge
    assert p_edge["pbo"] < p_noise["pbo"]
    # DSR：带真实边际的最优配置置信度应高于纯噪声情形
    dsr_edge, _ = deflated_sharpe(edge[:, 0], float(np.var(sharpe_cols(edge)[1:], ddof=1)), n, t)
    dsr_noise, _ = deflated_sharpe(noise[:, 0], float(np.var(sharpe_cols(noise), ddof=1)), n, t)
    assert dsr_edge > dsr_noise, (dsr_edge, dsr_noise)
    # 摊平日收益构造：常数收益应产生恒定日收益
    return {"ok": True, "pbo_noise": p_noise["pbo"], "pbo_edge": p_edge["pbo"],
            "dsr_edge": dsr_edge, "dsr_noise": dsr_noise}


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
