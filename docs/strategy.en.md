# Strategy

This document is not about what we got right. It is about **what we tried and what the data killed.**

The valuable part of a quant system is the list of ideas it refused. Every rejected idea is a real path to losing money.

## The starting point

The first idea was simple: find cheap, quiet, ignored small caps and hold them for a while.

Four factors, fixed weights:

| Factor | Weight | Meaning |
|---|---|---|
| illiquidity (illiq) | +0.20 | thinner turnover, higher premium |
| 20-day volatility (vol20) | −0.24 | lower is better |
| log turnover (logamt) | −0.28 | smaller is better |
| turnover change (amt_chg) | −0.08 | contraction beats expansion |

The factors are statistically real, not junk:

```
size_amt  IC -0.0984  t -6.15
vol20     IC -0.1081  t -5.38
illiq     IC +0.0540  t +3.24
bp        IC +0.0669  t +3.28
ep        IC +0.0439  t +2.47
turn_chg  IC -0.0259  t -3.07
```

All six clear |t| = 2. The problem is not the factors, it is the style: they feed on small size, low volatility and low turnover. In a year when that style is out, you lose for the whole year.

## Ten ideas the data rejected

### 1. One stock, all in

"Small account, so concentrate and compound fast" — the most natural instinct, and the most expensive.

Same basis (PE pool, 97 out-of-sample periods, costs included):

| Setup | Annual | Drawdown | Sharpe | Worst period |
|---|---|---|---|---|
| 1 stock, full | 5.88% | −55.3% | 0.39 | −25.5% |
| 1 stock, 80% | 5.26% | −46.3% | 0.39 | — |
| 1 stock, 60% | 4.36% | −36.3% | 0.39 | — |
| 2 stocks, full | 14.72% | −24.1% | 0.61 | — |
| 2 stocks, 60% | 9.54% | −15.0% | 0.60 | — |

One stock is not an accelerator, it is a volatility amplifier. Return is eaten by idiosyncratic risk while drawdown doubles. 43.3% of periods were losing periods — nearly half the time you are underwater.

The only genuine acceleration is **two stocks, fully invested** (14.72%), at the cost of a −24.1% drawdown.

### 2. High-frequency rebalancing

Short-horizon factors do work better at 1–5 day horizons:

| Rebalance | Annual | Drawdown | Sharpe | Cost/yr |
|---|---|---|---|---|
| 1 day | 21.93% | −35.9% | 0.93 | 4.35% |
| 3 days | 23.51% | −23.5% | 1.00 | 3.36% |
| 5 days | 23.38% | −28.7% | 0.91 | 2.67% |
| 10 days | 16.72% | −27.3% | 0.75 | — |
| 20 days | 19.51% | −27.7% | 0.74 | — |
| 30 days | 6.69% | −33.5% | 0.39 | — |

Return goes up and drawdown goes up with it. The 3-day variant has the best Sharpe (1.00), but that assumes a ¥30k account checking the screen daily and trading three times a week. Costs and attention both break.

20 days was chosen because it matches the daily pipeline: one decision per day.

### 3. Stop-losses

Intuitively a stop must reduce risk. All five levels tested were worse:

| Stop | Annual |
|---|---|
| none | 12.76% |
| −8% | worse |
| −10% | 8.84% |
| −12% | worse |
| −15% | 11.99% |
| −20% | worse |

The reason: the strategy buys low-volatility mean reversion. A stock at −10% is usually inside the reversion window; cutting there hands the bounce to someone else.

Replaced with: no automatic exit, flag red at −20%, review at −30%, and let the 20-day rotation carry it out.

### 4. Market timing

56 parameter sets tested:

- **Style momentum** (CSI 1000 vs CSI 300 relative strength): 40 combinations, w ∈ {20,40,60,120} × threshold ∈ {−6%,−3%,0,+3%,+6%} × de-risking ∈ {0, 30%}. **Not one** both matched the baseline and improved both 2023 and 2026.
- **Market breadth** (share of stocks up over 20 days): 16 combinations. Only `up20 > 0.40` worked — 13.17% vs a 12.89% baseline, drawdown better by 0.8pp, 2023 better by 2pp. Its value is not prediction, it is *not holding when breadth collapses*.
- **Trend gate** (CSI 2000 above MA250): 8.69% annual, −13.5% drawdown. Over the last 12 months, full exposure returned +16.0% against +9.3% gated. **The gate loses less and earns less; net negative.** Off by default.

Conclusion: the ceiling of this system is 9–13%. No timing parameter turns 2026 positive — the only way to do that is to barely trade, which drops the annual return to 0.4–3%.

### 5. Style hedging

A low-valuation large-cap sleeve as a hedge: −4.93% annual, −43.4% drawdown, Sharpe −0.35 on its own. Blended at 20/30/40/50%: Sharpe stuck at 0.77 while annual return fell linearly (10.99/9.69/8.37/7.02).

**That is deleveraging, not diversification.** Rejected.

### 6. Equal-weight factors / parameter grids

24 structural configurations (step 20/30/40 × top_n 2/3 × buffer 10/20 × turnover cap 1/2) under two-fold forward validation: none beat the live parameters in both folds. The live `top2 / step20 / buf10` produced 14.04% (from 2022-07) and 20.95% (from 2024-07) — the best worst-case of the whole grid.

Parameters locked. No further tuning.

### 7. Universe expansion

Expanding from "504 stocks with a PE" to all 952 (including 448 without valuation): −4.06% annual.

Expansion is not free. **Most unvalued stocks are unprofitable companies; adding them is buying junk on purpose.**

Later, filling PE/PB for 188 names through Eastmoney took the pool to 692 and the return from 9.67% to 13.04% — the correct way to expand: fill the data first, then let them in.

### 8. Raising the liquidity floor

| Floor | Annual |
|---|---|
| ¥20M | 13.85% |
| ¥50M | 5.23% |
| ¥100M | −3.71% |

This is the most important line in the document: **it proves the alpha is not stock-picking skill, it is a liquidity pocket.** Raise the floor and the excess return disappears. That is the physical reason for the capacity limit.

### 9. Bollinger Top/Bottom 2.0 (external indicator replication)

A Tongdaxin indicator circulating on Douyin (Bollinger 20 with MID/TOP/BOTTOM, a position value, MACD and OBV conditions aligned).

Replicated line by line, whole market, nine years:

- 239,206 trades, 5,249 tickers, average hold 5.1 days
- +0.73% per trade against +0.66% for equal-weight over the same windows
- after 0.35% costs: **−0.28%**
- beat rate 32.3%, negative in 8 of 9 years

It catches "oversold snapbacks" and beats the market by 0.07pp gross — not enough to pay the commission.

The only piece kept: touching the upper band → trim. Risk control, not an entry.

### 10. Next-day stop / gap skip

The "skip if it opens more than 3% above the previous close" rule is soft, based on clean-panel buckets: the >3% bucket returned +0.87% over the next 19 days against +2.01% for everything (23 trades, small sample).

Buying the next day is not a systematic cost: −0.49pp overall, +3.21pp in fold 1, +0.73pp in fold 2. Both folds better, meaning these names do not consistently gap up overnight.

## The machine-learning layer

Four factors had plateaued, so ranking was handed to gradient-boosted trees.

### Method

- 16 features, all rolling quantities at or before day t, no look-ahead
- Label: `fwd20 − equal-weighted market fwd20` (learn excess, not the index)
- Yearly rolling retrain, predicting only the current year
- Last 30 trading days dropped from training (labels unrealised)
- Prediction universe requires ≥250 trading days of history

### Result

Prediction deciles, realised 20-day return, monotonic:

```
decile 0  −1.44%  →  decile 9  +2.39%      (market over the same windows: +1.10%)
```

Pure ML, ten names, 2020–2026: 66.4% annual, −22.4% drawdown, Sharpe 1.46.

### Four anti-self-deception checks

| Check | Result |
|---|---|
| label permutation | 2.5–13% annual (real model: 66%) |
| doubled costs (0.7%) | 68.3% |
| widen to 30 names | 49.5% |
| drop 2025 entirely | 43.4% |
| drop the best 5 periods | 45.5% |
| raw K-line recheck | 0.000pp error |

Year by year: 2020 +71%, 2021 +306%, 2022 +6%, 2023 +24%, 2024 +59%, 2025 +171%, **2026 −3%**.

### Why it ended up as two engines

In 2026 ML returned −3% while the linear book returned +22.5%, with zero overlap between the two lists.

The question is not which is better, it is **style concentration**. Betting the account on ML means betting it on one style; in the year that style is out, you lose all year.

So production runs 5 ML + 5 linear:

- 58.6% annual, −19.3% drawdown, Sharpe 1.65
- yearly: +48 / +128 / +52 / +41 / +59 / +140 / +3

Eight points less annual return than pure ML, in exchange for three points less drawdown and 0.19 more Sharpe.

## How the three gates land

```
ml_daily        ten candidates (5 ML + 5 linear, one per industry)
quality_gate    fundamental score per name (0–100), ≥70 means "watchable"
v20_pick        keep ≥70, at most 5 names, ¥6,000–7,500 each
                the prediction tier sets max_n and per-name size
                if the list date is not today → refuse to write a plan
```

A real example (2026-12-03): ten candidates, two passed.

- Shunkong Development, 92 → buy 600 shares
- Xiaofang Pharma, 70 → buy 300 shares
- Mengtian Home, −29 → rejected (net profit −81.2%, PE 184.9, operating cash flow per share −0.12)

That same day the model's top-5 average prediction score was **0.2574 — above the six-year maximum of 0.2283**.

Maximum model confidence, minimum fundamental quality. The first time that split appeared.

The rule: **the quality gate has veto power; the prediction score only decides how much, never whether.**

### A fourth gate: existing positions first

All three gates answer "buy or not" and "how much". None of them answers "how much is already on the book."

That gap is practical. The engine sizes every order against ¥30,000 of fresh capital, while the account still holds two old names. New orders ¥12,468 plus old positions ¥8,382 is 69.5% exposure, yet the page reports "58% in cash". Each sentence is true; together they are a lie.

`v20_pick.py` now reads `holdings.csv`, marks positions to the latest close, and sets the spendable amount to capital minus position value. When the budget does not fit, it drops names from the lowest score upward rather than forcing the count. The plan page prints old positions, new orders and total exposure on one line, and turns the warning bar red above 60%.

This gate does not change expected return. It changes one thing: **you stop doubling your exposure without noticing.** No leverage was added, but the risk was.

### A fifth gate: data completeness

All four gates ask "what to buy". None asks "is the data in front of me complete".

2026-12-04 answered that. `sync_raw` was cut off at 1,000 of 5,578 names, and `ml_daily` ran anyway, scored anyway, picked ten anyway. The plan looked flawless — right date, real prices, except half the market never entered the comparison. "Strongest in the market" was really "strongest among whatever got counted".

`data_gate.py` counts only live names (a bar within the last ten days), measures how many reached the latest session, and fails below 97%; `v20_pick.py` then refuses to produce a plan. Delisted names are excluded from the denominator — they stopped years ago, and including them would make the gate impossible to pass, which means no gate at all.

## When this stops working

Written here rather than buried in a disclaimer:

1. **Small caps stay out of favour for years.** It already happened in 2026, when ML returned +3%.
2. **The liquidity premium closes.** Registration-based IPOs, faster delisting, quant money crowding into small caps — all compress it.
3. **Costs rise.** The model assumes 3bp commission + 5bp stamp duty + 10bp slippage. At 30bp slippage, annual return loses more than four points.
4. **Capacity.** Above a few million RMB, market impact eats the excess.
5. **The data sources break.** Tencent and Eastmoney free endpoints have no SLA and can change without notice.

## One last thing

The value of this system is not the 58.6%.

It is the **list of things it refused**: concentration, high frequency, stop-losses, timing, hedging, blind expansion, external indicators — each with numbers, each re-runnable.

Someone who only believes in their system while it is making money does not have a system. They have luck.
