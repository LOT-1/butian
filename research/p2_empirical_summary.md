# P2 真实数据口径对照与 PIT 财务门控（2026-12-25）

## 0. 样本边界（先读这一段）

本文所有数值来自 **86 只真实前复权日线分层固定样本**，数据源为腾讯公开接口 `web.ifzq.gtimg.cn`，
区间 2018-01-02 至 2026-12-24，最长 2,172 个交易日，`dataset_sha256=6f2e14592084f8ba`。
按固定种子 `20261225` 抽样，逐文件 SHA-256 校验，缓存与完整报告位于公开仓之外的私有目录。

**34 只因腾讯 HTTP 501 频控失败，其中创业板层 30 只全部缺失，且失败按抓取顺序集中发生，属非随机缺失。**
因此本文结论严格限定为「同一信号下成本口径与执行口径的相对敏感性」以及「方法框架跑通」，
**不得外推为全市场收益、生产策略表现或 A/B 级实证证据**。涨停价按主板 10% / 科创板与创业板 20%
规则近似，非交易所真实涨停价；成交额用 `close*volume` 作相对流动性代理，非元口径。

## 1. 成本口径差额（纯算术，与信号无关）

`butian2/execution_model.py` 显式四元组双边成本为 **31.2bp（2023-08-28 后）/ 36.2bp（此前）**；
历史 `rebuild_bt.py` 使用 **35.4bp**（`0.00102*2 + 0.0005 + 0.001`）。
差额 4.2bp/次换手；按 20 日调仓约 12.6 次/年计，年化约 **0.53 个百分点**。
因 `0.00102` 分项尚未独立复核，生产回测参数未改。

## 2. 三套执行口径与成本冲击（简化四因子信号，非生产模型）

信号为 `z(mom20) - z(vol20) + z(log_amt20) - z(rev5)`，相对流动性前 70%，每 20 日取前 10 只等权持有 20 日。
下表为 95 个调仓日、按日聚类 t 与移动块状 bootstrap（block=20 日，B=2000）：

| 买入口径 | 成交率 | explicit_post 31.2bp 年化 | 按日 t | +20bp 冲击年化 | 按日 t |
|---|---:|---:|---:|---:|---:|
| `close_next` | 100% | +2.45% | +0.24 | −0.07% | −0.01 |
| `next_open` | 100% | +3.15% | +0.31 | +0.63% | +0.06 |
| `limit_price_fill` | 96.7%（拒单 31 次） | +5.78% | +0.55 | +3.26% | +0.31 |

- `close_next − next_open` 每次调仓组合均值差 **−5.56bp**：样本内次日开盘买入平均优于信号日收盘买入。
- `limit_price_fill` 的高均值来自拒单带来的正向筛选，不是可外推的成交优势。
- 六种成本情景下所有 t 值均低于 0.6，bootstrap 95% 区间全部跨 0：**无统计显著 alpha**。
- +20bp 冲击使 `close_next` 由正转负，量化了成本吞没边际的量级。

## 3. 三重障碍标注与 Meta-labeling（C 级负结果，留档）

`butian2/triple_barrier.py` 实现波动归一上下轨 + 时间障碍、Purge 20 日 + Embargo 5 日、
HistGradientBoostingClassifier 元标签与按日聚类统计。

- 4,941 个样本；标签分布 `+1: 1,732 / 0: 1,907 / −1: 1,302`，主方向基准命中率 30.8%。
- 元标签阈值 0.55 下仅 106 次下注 / 22 个调仓日，实际命中率 38.7%，按日 t=0.50；
  未筛选基线按日 t=1.37、均值 0.105 高于筛选后 0.066。
- **结论：元标签筛选未带来改进**。按研究协议留档为 C 级失败尝试（未预注册、未记试验次数 N、
  非随机子集样本、单次样本外检验），不得作为交易信号。

## 4. PIT 财务门控（妙想 MCP / 东方财富数据浏览器）

`research/pit_fundamentals_2025.csv` 为 20 只样本股 × 4 个报告期 = 80 行真实财务记录，
含**定期报告实际披露日期**与归母净利同比、扣非同比、ROE、资产负债率、销售毛利率。

- `butian2/pit_gate.py` 严格按 `disclosure_date <= 交易日` 过滤。
  自检：`sh600016` 在 2026-03-30 只能看到 2025 三季报，2026-03-31 才可见 2025 年报。
- `lookahead_audit()` 对比「无视披露日期取最新报告期」与严格 PIT 的分数差：
  n=24，范围 **−28 至 +14 分**，均值 −3.29 分（t=−1.72）。
  前视并非单调抬高，而是系统性信息集错配，足以翻转 70 分质量闸门。
- `quality_gate.py` 已接入 PIT 校验列（`pit_period` / `pit_as_of` / `pit_score`）与
  `quality_meta.json.pit_check`；**仅覆盖 PIT 表内 20 只标的，其余仍为 F10 当日快照**，
  未覆盖标的不得声称 PIT。

## 5. 复现命令

```bash
# 数据缓存位于公开仓外；以下脚本均在 butian 根目录执行
python butian2/p2_sample.py --build --n 120 --cache-dir <私有缓存目录>
python butian2/p2_empirical.py --cache-dir <私有缓存目录> --out <报告.json>
python butian2/triple_barrier.py --self-test
python butian2/triple_barrier.py --cache-dir <私有缓存目录> --out <报告.json>
python butian2/pit_gate.py --self-test
python butian2/pit_gate.py --as-of 2026-03-30 --code sh600016
```

对应的实现文件：`butian2/p2_sample.py`、`butian2/p2_empirical.py`、
`butian2/triple_barrier.py`、`butian2/pit_gate.py`、`butian2/quality_gate.py`。
