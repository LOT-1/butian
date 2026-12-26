# coding=utf-8
r"""P2 真实数据口径对照：成本情景、三套执行口径与统计稳健性。

输入：p2_sample.py 构建的真实前复权日线样本（腾讯公开接口，带哈希溯源）。
输出：JSON 报告，量化「成本口径差额」「开盘楔子 + 成交选择偏差」的量级。

严格边界（不可跳过）：
  1. 本脚本使用的是**简化四因子信号**（动量 - 波动 + 流动性 - 短反转），
     不是 butian 生产模型，也不是策略收益预测；
     结论只回答「同一信号下，换成本/换执行口径会改变多少」，
     不回答「该策略是否赚钱」。
  2. 样本为 86 只分层固定样本的**非随机子集**（34 只因腾讯 501 限流失败，
     创业板层整体缺失），且涨停价按 10%/20% 规则近似，非交易所真实涨停价。
     因此所有数值仅作口径对照与方法验证，禁止外推为全市场或生产收益。
  3. 成交额用 close*volume 作为相对流动性代理（腾讯 volume 单位为手），
     不是元口径成交额。

用法：
  python butian2/p2_empirical.py --cache-dir <私有样本目录> --out <报告.json>
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from execution_model import CostModel, LEGACY_ROUND_TRIP_BP  # noqa: E402
from p2_sample import read_panel  # noqa: E402

HOLD = 20
STEP = 20
WARMUP = 250
MIN_CROSS = 30
TOP_N = 10
BLOCK = 20
N_BOOT = 2000
SEED = 20261225


def _z(x):
    x = np.asarray(x, dtype=float)
    s = float(np.nanstd(x))
    if not np.isfinite(s) or s <= 0:
        return np.zeros_like(x)
    return (x - float(np.nanmean(x))) / s


def _features(rows):
    """返回按日期索引的特征字典：mom20, vol20, logliq, rev5。"""
    dates = [r[0] for r in rows]
    c = np.array([r[2] for r in rows], dtype=float)   # qfqday: date,open,close,high,low,volume
    v = np.array([r[5] for r in rows], dtype=float)
    amt = c * v
    lr = np.diff(np.log(np.maximum(c, 1e-9)))
    out = {}
    for i in range(WARMUP, len(rows)):
        out[dates[i]] = {
            "mom20": c[i] / c[i - 20] - 1.0,
            "vol20": float(np.std(lr[i - 20:i])),
            "logliq": math.log(max(float(np.mean(amt[i - 20:i])), 1.0)),
            "rev5": c[i] / c[i - 5] - 1.0,
        }
    return out


def _limit_up_price(code, prev_close):
    rate = 0.20 if code.startswith(("sh688", "sz30")) else 0.10
    return round(prev_close * (1.0 + rate) + 1e-9, 2)


def build_trades(panel, meta):
    """按信号日生成候选买入记录，三套口径共享同一入选集合。"""
    feats = {code: _features(rows) for code, rows in panel.items()}
    by_date = {code: {r[0]: i for i, r in enumerate(rows)} for code, rows in panel.items()}
    all_dates = sorted({d for rows in panel.values() for r in rows for d in (r[0],)})
    # 共同起点：至少 MIN_CROSS 只股票已有 WARMUP 日历史的第一个日期。
    # 不用 max(ready)（会被单只新上市股票拖到样本末尾），也不直接从 all_dates[WARMUP]
    # 起算（并集索引对不等长序列没有明确含义）；与下方横截面门槛保持同一标准。
    ready_cnt = {}
    for rows in panel.values():
        for r in rows[WARMUP:]:
            ready_cnt[r[0]] = ready_cnt.get(r[0], 0) + 1
    eligible = [d for d in all_dates if ready_cnt.get(d, 0) >= MIN_CROSS]
    start_i = all_dates.index(eligible[0]) if eligible else 0
    sig_dates = all_dates[start_i:-HOLD - 2:STEP]
    records = []
    for t in sig_dates:
        cross = [(code, f) for code, fd in feats.items() if t in fd for f in (fd[t],)]
        if len(cross) < MIN_CROSS:
            continue
        m = np.array([f["mom20"] for _, f in cross])
        vl = np.array([f["vol20"] for _, f in cross])
        lq = np.array([f["logliq"] for _, f in cross])
        rv = np.array([f["rev5"] for _, f in cross])
        score = _z(m) - _z(vl) + _z(lq) - _z(rv)
        # 流动性代理前 70%
        liq_cut = float(np.quantile(lq, 0.30))
        elig = [i for i, (_, f) in enumerate(cross) if f["logliq"] >= liq_cut]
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
            s0 = rows[k]           # t 日：信号日收盘
            n1 = rows[k + 1]       # t+1 日：买入日
            n2 = rows[k + HOLD + 1]  # t+21 日：卖出日
            prev_close = s0[2]
            lim_up = _limit_up_price(code, prev_close)
            lp = min(n1[1], round(prev_close * 1.005, 2))
            locked = n1[1] >= lim_up - 0.001
            touched = n1[4] <= lp
            buy = {
                # close_next 指「信号日 t 收盘价」作买入价（理论上限，非次日收盘），
                # 统一在 t+HOLD+1 收盘卖出；与 execution_model.py 的命名保持一致。
                "close_next": prev_close if not locked else math.nan,
                "next_open": n1[1] if not locked else math.nan,
                "limit_price_fill": min(n1[1], lp) if (not locked and touched) else math.nan,
            }
            records.append({
                "date": t, "code": code, "idx": k,
                "sell": n2[2], "buy": buy,
                "locked": locked, "touched": touched,
            })
    return records


def _daily_stats(daily):
    x = np.asarray(daily, dtype=float)
    x = x[np.isfinite(x)]
    if len(x) < 5:
        return {"n_days": len(x), "mean": math.nan, "annualized": math.nan,
                "t_clustered": math.nan, "boot_lo": math.nan, "boot_hi": math.nan}
    mu = float(np.mean(x))
    sd = float(np.std(x, ddof=1)) if len(x) > 1 else math.nan
    t = mu / (sd / math.sqrt(len(x))) if sd and sd > 0 else math.nan
    rng = np.random.default_rng(SEED)
    n = len(x)
    # 至少 2 个块，否则环形 bootstrap 退化为循环移位（区间塌缩为点估计）
    blk = min(BLOCK, max(1, n // 2))
    nb = max(2, int(math.ceil(n / blk)))
    starts = rng.integers(0, n, size=(N_BOOT, nb))
    offsets = np.arange(blk)[None, None, :]
    idx = ((starts[:, :, None] + offsets) % n).reshape(N_BOOT, -1)[:, :n]
    boots = np.mean(x[idx], axis=1)
    return {
        "n_days": n,
        "mean": mu,
        "annualized": mu * 252 / STEP,
        "t_clustered": t,
        "boot_lo": float(np.quantile(boots, 0.025)),
        "boot_hi": float(np.quantile(boots, 0.975)),
    }


def run(cache_dir):
    panel, meta = read_panel(cache_dir)
    trades = build_trades(panel, meta)
    calibers = ("close_next", "next_open", "limit_price_fill")
    # 成本情景（双边，按换手一次计）：历史口径、显式分项、冲击敏感性
    cm = CostModel()
    scenarios = {
        "legacy_35_4bp": LEGACY_ROUND_TRIP_BP / 10000.0,
        "explicit_post_31_2bp": cm.round_trip_bp("2026-01-01") / 10000.0,
        "explicit_pre_36_2bp": cm.round_trip_bp("2023-01-01") / 10000.0,
        "explicit_post_plus_10bp": (cm.round_trip_bp("2026-01-01") + 10.0) / 10000.0,
        "explicit_post_plus_20bp": (cm.round_trip_bp("2026-01-01") + 20.0) / 10000.0,
        "explicit_post_plus_30bp": (cm.round_trip_bp("2026-01-01") + 30.0) / 10000.0,
    }
    out = {}
    for cal in calibers:
        calc = {}
        for name, cost in scenarios.items():
            by_day = {}
            for tr in trades:
                b = tr["buy"][cal]
                if not np.isfinite(b) or b <= 0 or tr["sell"] <= 0:
                    continue
                r = tr["sell"] / b - 1.0 - cost
                by_day.setdefault(tr["date"], []).append(r)
            daily = [float(np.mean(v)) for _, v in sorted(by_day.items())]
            calc[name] = _daily_stats(daily)
        filled = sum(1 for tr in trades if np.isfinite(tr["buy"][cal]))
        out[cal] = {
            "n_orders": len(trades),
            "filled_orders": filled,
            "fill_rate": filled / len(trades) if trades else 0.0,
            "reject_locked": sum(1 for tr in trades if tr["locked"]),
            "reject_not_touched": sum(1 for tr in trades
                                      if cal == "limit_price_fill" and not tr["locked"] and not tr["touched"]),
            "scenarios": calc,
        }
    # 楔子：同成本情景下 close_next 与 next_open 每次调仓（20 日持有）的组合均值差
    base = "explicit_post_31_2bp"
    wedge = (out["close_next"]["scenarios"][base]["mean"]
             - out["next_open"]["scenarios"][base]["mean"])
    return {
        "dataset": {
            "source": meta["source"], "seed": meta["seed"],
            "adjust": meta["adjust"], "start": meta["start"], "end": meta["end"],
            "n_codes": len(meta["codes"]), "dataset_sha256": meta["dataset_sha256"],
            "failed_codes": len(meta.get("failures", [])),
            "failed_layers": sorted({x["layer"] for x in meta.get("failures", [])}),
            "captured_at": meta["captured_at"],
        },
        "method": {
            "signal": "简化四因子 z(mom20) - z(vol20) + z(log_amt20) - z(rev5)，非生产模型",
            "hold_days": HOLD, "step_days": STEP, "warmup": WARMUP, "top_n": TOP_N,
            "liquidity_filter": "相对成交额代理前 70%",
            "limit_up_proxy": "主板 10% / 科创板与创业板 20%，按前收四舍五入，非交易所真实涨停价",
            "cost_unit": "双边成本按一次换手计入；不含 5 元最低佣金与冲击随规模变化",
            "bootstrap": "环形块状 bootstrap（circular block），block=%d 日，B=%d" % (BLOCK, N_BOOT),
        },
        "scope_warning": meta["scope_warning"] + "；创业板层因限流缺失，非随机缺失；涨停价为代理口径；禁止外推为生产收益",
        "wedge_per_rebalance_close_next_minus_next_open": wedge,
        "calibers": out,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache-dir", required=True)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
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
