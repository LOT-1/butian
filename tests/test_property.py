# coding=utf-8
r"""深度性质检验：实现级交叉验证与蒙特卡洛检验（不依赖私有样本）。

覆盖：
  1. factor_ic.rank_ic 与 scipy.stats.spearmanr 交叉验证（含并列秩）。
  2. pbo_gate.cscv_pbo 对照暴力枚举重算（小矩阵，逐组合独立重写）。
  3. cpcv_gate.clustered_t 的蒙特卡洛第一类错误率（零假设下 ≈ 名义水平，
     允许小自由度 t 分布的轻微超额）。
  4. pbo_gate.deflated_sharpe 的单调性与符号性质（零 Sharpe → 置信度 < 0.5；
     试验次数增加 → 置信度不升；真实正 Sharpe → 置信度趋近 1）。
  5. v20_pick.size_plan / effective_budget 的随机性质检验：整手、预算上限、
     可用额度上限、逐只剔除的正确性（固定种子随机场景 500 组）。

运行：python tests/test_property.py（无输出且退出码 0 = 全部通过）
"""
from __future__ import annotations

import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "butian2"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests"))

from factor_ic import rank_ic  # noqa: E402
from pbo_gate import cscv_pbo, deflated_sharpe, sharpe_cols  # noqa: E402
from v20_pick import effective_budget, size_plan  # noqa: E402


# ---------- 1. rank_ic vs scipy ----------
def test_rank_ic_against_scipy():
    from scipy.stats import spearmanr
    rng = np.random.default_rng(20261225)
    for trial in range(200):
        n = rng.integers(10, 120)
        if trial % 3 == 0:  # 制造并列
            x = np.round(rng.normal(size=n) * 3) / 3
            y = np.round(rng.normal(size=n) * 2) / 2
        else:
            x, y = rng.normal(size=n), rng.normal(size=n)
        ours, scipy_ref = rank_ic(x, y), float(spearmanr(x, y).statistic)
        assert abs(ours - scipy_ref) < 1e-10, (trial, ours, scipy_ref)
    # 常数输入 → nan（scipy 也给出 nan）
    assert math.isnan(rank_ic(np.ones(10), np.arange(10.0)))


# ---------- 2. cscv_pbo vs 暴力枚举 ----------
def _brute_force_pbo(mat, n_groups=4):
    """独立的朴素实现：逐组合按定义算 IS 最优配置的 OOS 降序秩。"""
    t, n = mat.shape
    splits = np.array_split(np.arange(t), n_groups)
    below, total = 0, 0
    for combo_idx in range(1 << n_groups):
        combo = [g for g in range(n_groups) if combo_idx >> g & 1]
        if len(combo) != n_groups // 2:
            continue
        test_rows = np.concatenate([splits[g] for g in combo])
        is_rows = np.asarray([i for i in range(t) if i not in set(test_rows)])
        s_is = [float(np.mean(mat[is_rows, j]) / np.std(mat[is_rows, j], ddof=1))
                for j in range(n)]
        s_oos = [float(np.mean(mat[test_rows, j]) / np.std(mat[test_rows, j], ddof=1))
                 for j in range(n)]
        best = int(np.argmax(s_is))
        rank_desc = 1 + sum(1 for v in s_oos if v > s_oos[best])
        total += 1
        below += rank_desc > n / 2.0
    return below / total


def test_cscv_pbo_against_brute_force():
    rng = np.random.default_rng(42)
    for trial in range(6):
        mat = rng.normal(scale=0.01, size=(120, 4))
        if trial % 2 == 1:
            mat[:, 0] += 0.002
        ours = cscv_pbo(mat, n_groups=4)["pbo"]
        ref = _brute_force_pbo(mat, n_groups=4)
        assert abs(ours - ref) < 1e-12, (trial, ours, ref)


# ---------- 3. clustered_t 蒙特卡洛第一类错误 ----------
def test_clustered_t_size():
    cpcv_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "..", "..", "liquidity-role-anchor-theory", "lab")
    if not os.path.exists(os.path.join(cpcv_dir, "cpcv_gate.py")):
        print("SKIP 3: 理论仓不在本地（CI 单仓检出），clustered_t 蒙特卡洛跳过")
        return
    sys.path.insert(0, cpcv_dir)
    from cpcv_gate import clustered_t
    rng = np.random.default_rng(20261225)
    n_sims, n_days = 400, 120
    rejections = 0
    for _ in range(n_sims):
        # 每日订单数 1~8 不等，日内订单共享日因子（组内相关）
        rows, clusters = [], []
        for d in range(n_days):
            k = int(rng.integers(1, 9))
            dayShock = rng.normal(scale=0.01)
            for _ in range(k):
                rows.append(dayShock + rng.normal(scale=0.005))
                clusters.append(d)
        t = clustered_t(np.array(rows), np.array(clusters))
        if np.isfinite(t) and abs(t) > 1.96:
            rejections += 1
    rate = rejections / n_sims
    # 名义 5%；按簇 t 在 n_clusters=120 时接近正态，允许到 9% 的模拟波动
    assert 0.02 < rate < 0.09, rate


# ---------- 4. deflated_sharpe 性质 ----------
def test_dsr_properties():
    rng = np.random.default_rng(7)
    sr_variance = float(np.var([0.05, 0.03, 0.02, 0.01], ddof=1))
    # 零 Sharpe：均值恰为 0 的序列，置信度应低于 0.5（27 次试验选择压力下）
    r_zero = rng.normal(scale=0.01, size=1000)
    r_zero -= r_zero.mean()
    d0, _ = deflated_sharpe(r_zero, sr_variance, 27, 1000)
    assert d0 < 0.5, d0
    # 试验次数增加 → 置信度单调不升
    r_pos = rng.normal(scale=0.01, size=1000) + 0.001
    prev = 1.1
    for n_trials in (2, 5, 10, 27, 100):
        d, _ = deflated_sharpe(r_pos, sr_variance, n_trials, 1000)
        assert d <= prev + 1e-12, (n_trials, d, prev)
        prev = d
    # 高真实 Sharpe → 趋近 1
    r_high = rng.normal(scale=0.01, size=1000) + 0.03
    d1, _ = deflated_sharpe(r_high, sr_variance, 27, 1000)
    assert d1 > 0.99, d1
    # 缺 n_trials 必须抛错（不允许静默推断）
    try:
        deflated_sharpe(r_pos, sr_variance, None, 1000)
    except (ValueError, TypeError):
        pass
    else:
        raise AssertionError("n_trials=None 应抛错")


# ---------- 5. size_plan / effective_budget 随机性质 ----------
def test_size_plan_properties():
    rng = np.random.default_rng(20261225)
    for _ in range(500):
        n = int(rng.integers(1, 8))
        df = []
        for i in range(n):
            px = float(rng.choice([3.5, 5.0, 8.8, 12.0, 20.0, 45.0, 101.3]))
            df.append({"code": "600%03d" % i, "score": 90 - i,
                       "close": px, "price_plan": px})
        import pandas as pd
        df = pd.DataFrame(df)
        per = float(rng.choice([1500.0, 3000.0, 6000.0, 7500.0, 20000.0]))
        avail = float(rng.choice([2000.0, 5000.0, 10000.0, 30000.0]))
        plan, dropped = size_plan(df, per=per, avail=avail)
        # 全剔除时返回空表（无 amount 列）；此时剔除计数必须覆盖全部候选
        if plan.empty:
            assert sum(dropped.values()) == n, (dropped, n)
            continue
        amounts = plan["amount"].astype(float).tolist()
        shares = plan["shares"].astype(int).tolist()
        # 每只：整手、单只不超预算
        for s, a in zip(shares, amounts):
            assert s >= 100 and s % 100 == 0, (s, a)
            assert a <= per + 1e-6, (a, per)
        # 合计不超可用额度
        assert sum(amounts) <= avail + 1e-6, (sum(amounts), avail)
        # 剔除数与总候选数自洽（落选 = 无效价 + 预算内买不起整手）
        assert len(plan) + sum(dropped.values()) == n, (len(plan), dropped, n)


def test_effective_budget_properties():
    rng = np.random.default_rng(99)
    for _ in range(300):
        max_n = int(rng.integers(1, 21))
        per = float(rng.choice([1000.0, 3000.0, 7500.0]))
        budget = float(rng.choice([0.0, 0.1, 0.3, 0.6, 1.0]))
        n, p, why = effective_budget(max_n, per, budget)
        if budget <= 0:
            assert n == 0 and why == "budget_zero"
        elif why == "ok":
            total_cap = 30000.0 * budget
            assert p == max(6000.0, per * budget), (p, per, budget)
            assert n == min(int(max_n * budget), int(total_cap // p)), (n, max_n, budget)
            assert n >= 1


if __name__ == "__main__":
    test_rank_ic_against_scipy()
    print("1/5 rank_ic vs scipy OK")
    test_cscv_pbo_against_brute_force()
    print("2/5 cscv_pbo vs brute force OK")
    test_clustered_t_size()
    print("3/5 clustered_t size OK")
    test_dsr_properties()
    print("4/5 deflated_sharpe properties OK")
    test_size_plan_properties()
    print("5a/5 size_plan properties OK")
    test_effective_budget_properties()
    print("5b/5 effective_budget properties OK")
    print("ALL PROPERTY TESTS PASSED")
