# coding=utf-8
r"""三重障碍标注与 Meta-labeling 框架（P2 方法层）。

参考 López de Prado《Advances in Financial Machine Learning》第 3、9 章：
  - 主标签 side：由外部信号给出方向（本脚本用简化动量方向作演示，**非生产策略**）；
  - 三重障碍：上轨 / 下轨（按入场前 20 日波动率归一）/ 时间障碍；
  - Meta-labeling：把「主方向是否正确」作为二分类标签，只对高置信样本下注；
  - Purge + Embargo：标签跨越 HOLD 日，训练/测试边界必须剔除重叠标签并加缓冲。

证据等级（遵循 liquidity-role-anchor-theory/ITERATION_PROTOCOL.md）：
  本脚本未预注册、未记试验次数 N、使用非随机子集样本，结果最高为 C 级；
  不得作为生产信号或 A/B 级证据引用。

用法：
  python butian2/triple_barrier.py --self-test
  python butian2/triple_barrier.py --cache-dir <私有样本目录> --out <报告.json>
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from p2_sample import read_panel  # noqa: E402

WARMUP = 250
STEP = 20
MIN_CROSS = 30
HOLD = 20
K_SIGMA = 1.0
EMBARGO = 5
PROB_THRESHOLD = 0.55
SEED = 20261225


def triple_barrier(rows, entry_idx, k=K_SIGMA, hold=HOLD):
    """从 entry_idx 收盘入场，返回 (label, hit_day, up, down)。

    label: +1 先触上轨 / -1 先触下轨（同日双触保守取 -1）/ 0 到时间障碍未触及。
    """
    if entry_idx < 20 or entry_idx + hold >= len(rows):
        return None
    c = np.array([r[2] for r in rows[max(0, entry_idx - 20):entry_idx + 1]], dtype=float)
    lr = np.diff(np.log(np.maximum(c, 1e-9)))
    sig = float(np.std(lr))
    if not np.isfinite(sig) or sig <= 0:
        return None
    entry = float(rows[entry_idx][2])
    up = entry * (1.0 + k * sig * math.sqrt(hold))
    dn = entry * (1.0 - k * sig * math.sqrt(hold))
    for j in range(entry_idx + 1, entry_idx + hold + 1):
        hi, lo = float(rows[j][3]), float(rows[j][4])
        if lo <= dn:
            return -1, j - entry_idx, up, dn
        if hi >= up:
            return +1, j - entry_idx, up, dn
    return 0, hold, up, dn


def _features(rows, i):
    c = np.array([r[2] for r in rows[i - 20:i + 1]], dtype=float)
    v = np.array([r[5] for r in rows[i - 20:i + 1]], dtype=float)
    lr = np.diff(np.log(np.maximum(c, 1e-9)))
    return {
        "mom20": c[-1] / c[0] - 1.0,
        "vol20": float(np.std(lr)),
        "logliq": math.log(max(float(np.mean(c * v)), 1.0)),
        "rev5": c[-1] / c[-6] - 1.0,
        "close_pos": (c[-1] - float(np.min(c))) / max(float(np.max(c) - np.min(c)), 1e-9),
    }


def build_dataset(panel, k=K_SIGMA, hold=HOLD):
    by_date = {code: {r[0]: i for i, r in enumerate(rows)} for code, rows in panel.items()}
    all_dates = sorted({r[0] for rows in panel.values() for r in rows})
    ready_cnt = {}
    for rows in panel.values():
        for r in rows[WARMUP:]:
            ready_cnt[r[0]] = ready_cnt.get(r[0], 0) + 1
    eligible = [d for d in all_dates if ready_cnt.get(d, 0) >= MIN_CROSS]
    start_i = all_dates.index(eligible[0]) if eligible else 0
    sig_dates = all_dates[start_i:-hold - 2:STEP]
    samples = []
    for t in sig_dates:
        cross = []
        for code, rows in panel.items():
            if t not in by_date[code]:
                continue
            i = by_date[code][t]
            if i < 20:
                continue
            f = _features(rows, i)
            side = 1 if (f["mom20"] - f["rev5"]) >= 0 else -1
            lb = triple_barrier(rows, i, k=k, hold=hold)
            if lb is None:
                continue
            label, hit, up, dn = lb
            cross.append((code, t, side, label, hit, up, dn, f))
        if len(cross) < MIN_CROSS:
            continue
        lq = np.array([x[7]["logliq"] for x in cross])
        cut = float(np.quantile(lq, 0.30))
        for code, date, side, label, hit, up, dn, f in cross:
            if f["logliq"] < cut:
                continue
            samples.append({
                "date": date, "code": code, "side": side, "label": label,
                "hit": hit, "meta_y": 1 if label == side else 0,
                "feat": f,
            })
    return samples, sig_dates


def purge_embargo_split(dates, train_frac=0.70, purge=HOLD, embargo=EMBARGO,
                        step=STEP):
    """按时间切分，并在边界剔除标签重叠样本。

    purge / embargo 以交易日计，而 uniq 是信号日（每 step 个交易日一个），
    因此需按 step 换算成 uniq 元素跨度；旧实现直接把 purge 当作 uniq 个数，
    在 step=20 时实际剔除了约 400 个交易日，与声明的「Purge 20 交易日」不符。
    """
    uniq = sorted(set(dates))
    if not uniq:
        return [], [], {"cut": None, "purged_trading_days": purge,
                        "embargo_trading_days": embargo,
                        "purged_signal_periods": 0, "embargo_signal_periods": 0,
                        "blocked_boundary_dates": 0}
    cut = uniq[min(len(uniq) - 1, int(len(uniq) * train_frac))]
    cut_i = uniq.index(cut)
    p_span = max(1, int(math.ceil(purge / max(1, step))))
    e_span = max(1, int(math.ceil(embargo / max(1, step))))
    blocked = set(uniq[max(0, cut_i - p_span):min(len(uniq), cut_i + e_span + 1)])
    tr = [i for i, d in enumerate(dates) if d < cut and d not in blocked]
    te = [i for i, d in enumerate(dates) if d >= cut and d not in blocked]
    return tr, te, {"cut": cut, "purged_trading_days": purge,
                    "embargo_trading_days": embargo,
                    "purged_signal_periods": p_span, "embargo_signal_periods": e_span,
                    "blocked_boundary_dates": len(blocked)}


def _cluster_stats(daily):
    x = np.asarray(daily, dtype=float)
    x = x[np.isfinite(x)]
    if len(x) < 5:
        return {"n_days": len(x), "mean": math.nan, "t_clustered": math.nan,
                "boot_lo": math.nan, "boot_hi": math.nan}
    mu = float(np.mean(x))
    sd = float(np.std(x, ddof=1)) if len(x) > 1 else math.nan
    t = mu / (sd / math.sqrt(len(x))) if sd and sd > 0 else math.nan
    rng = np.random.default_rng(SEED)
    n = len(x)
    # 至少 2 个块，否则环形 bootstrap 退化为同一序列的循环移位（区间塌缩为点估计）
    blk = min(STEP, max(1, n // 2))
    nb = max(2, int(math.ceil(n / blk)))
    starts = rng.integers(0, n, size=(1000, nb))
    idx = ((starts[:, :, None] + np.arange(blk)[None, None, :]) % n).reshape(1000, -1)[:, :n]
    b = np.mean(x[idx], axis=1)
    return {"n_days": n, "mean": mu, "t_clustered": t,
            "boot_lo": float(np.quantile(b, 0.025)), "boot_hi": float(np.quantile(b, 0.975))}


def evaluate(samples, threshold=PROB_THRESHOLD):
    from sklearn.ensemble import HistGradientBoostingClassifier
    tr, te, split_info = purge_embargo_split([s["date"] for s in samples])
    keys = ("mom20", "vol20", "logliq", "rev5", "close_pos")
    X = np.array([[s["feat"][k] for k in keys] for s in samples], dtype=float)
    y = np.array([s["meta_y"] for s in samples], dtype=int)
    if len(tr) < 100 or len(te) < 100 or len(np.unique(y[tr])) < 2:
        return {"error": "insufficient_samples", "split": split_info}
    m = HistGradientBoostingClassifier(max_iter=120, learning_rate=0.05, max_depth=4,
                                       min_samples_leaf=60, random_state=SEED)
    m.fit(X[tr], y[tr])
    p = m.predict_proba(X[te])[:, 1]
    # 策略日收益：只对 p >= threshold 的样本按主方向下注，命中 +1 / 未命中 -1
    by_day = {}
    hits = []
    for pos, i in enumerate(te):
        if p[pos] < threshold:
            continue
        s = samples[i]
        ok = s["label"] == s["side"]
        hits.append(1.0 if ok else 0.0)
        by_day.setdefault(s["date"], []).append(s["side"] * (1.0 if ok else -1.0))
    daily = [float(np.mean(v)) for _, v in sorted(by_day.items())]
    te_by_day = {}
    for i in te:
        s = samples[i]
        te_by_day.setdefault(s["date"], []).append(
            s["side"] * (1.0 if s["label"] == s["side"] else -1.0))
    base = [float(np.mean(v)) for _, v in sorted(te_by_day.items())]
    return {
        "split": split_info,
        "n_train": len(tr), "n_test": len(te),
        "n_bets": len(hits),
        "threshold": threshold,
        "classifier_accuracy_test": float(np.mean((p >= 0.5) == y[te])),
        "selected_meta_hit_rate": float(np.mean(hits)) if hits else math.nan,
        "strategy": _cluster_stats(daily),
        "unfiltered_baseline": _cluster_stats(base),
        "evidence_grade": "C",
        "grade_reason": "未预注册、未记试验次数 N、非随机子集样本、单次样本外检验",
    }


def self_test():
    # 合成数据：验证三重障碍先触判定与 purge/embargo 边界无重叠
    rows = []
    for i in range(60):
        px = 9.99 if i % 2 else 10.01
        rows.append(("d%03d" % i, px, px, px, px, 1000.0))
    rows[20] = ("d020", 10.01, 10.0, 10.01, 9.99, 1000.0)
    rows[22] = ("d022", 10.0, 10.0, 12.0, 9.8, 1000.0)
    lb = triple_barrier(rows, 20, k=0.5, hold=20)
    assert lb is not None and lb[0] == -1 and lb[1] == 2, lb
    dates = ["d%03d" % i for i in range(100)]
    tr, te, info = purge_embargo_split(dates, train_frac=0.7, purge=10, embargo=3, step=1)
    assert max(dates[i] for i in tr) < min(dates[i] for i in te)
    assert info["blocked_boundary_dates"] >= 13
    # step=20 时 purge=20 交易日只跨 1 个信号周期，不再误删 400 交易日
    _, _, info20 = purge_embargo_split(dates, train_frac=0.7, purge=20, embargo=5, step=20)
    assert info20["purged_signal_periods"] == 1 and info20["embargo_signal_periods"] == 1
    return {"barrier": {"label": lb[0], "hit": lb[1]}, "split": info}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--cache-dir", default="")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    if a.self_test:
        print(json.dumps(self_test(), ensure_ascii=False, indent=2))
        return 0
    if not a.cache_dir:
        ap.error("需要 --cache-dir 或 --self-test")
    panel, meta = read_panel(os.path.abspath(a.cache_dir))
    samples, sig_dates = build_dataset(panel)
    rep = {
        "dataset": {"source": meta["source"], "n_codes": len(meta["codes"]),
                    "dataset_sha256": meta["dataset_sha256"], "start": meta["start"], "end": meta["end"]},
        "method": {"k_sigma": K_SIGMA, "hold": HOLD, "step": STEP, "warmup": WARMUP,
                   "purge": HOLD, "embargo": EMBARGO, "model": "HistGradientBoostingClassifier",
                   "primary_side": "sign(mom20 - rev5)，仅作演示，非生产模型"},
        "scope_warning": meta["scope_warning"] + "；结果最高 C 级，禁止作为交易信号",
        "n_samples": len(samples), "n_sig_dates": len(sig_dates),
        "label_dist": {str(k): sum(1 for s in samples if s["label"] == k) for k in (-1, 0, 1)},
        "meta_base_rate": float(np.mean([s["meta_y"] for s in samples])) if samples else math.nan,
        "eval": evaluate(samples),
    }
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
