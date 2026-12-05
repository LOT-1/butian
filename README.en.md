# Butian · 步天

[![ci](https://github.com/LOT-1/butian/actions/workflows/ci.yml/badge.svg)](https://github.com/LOT-1/butian/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-black.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-black.svg)](requirements.txt)

A hand-built quant system for the Chinese A-share market: a desktop app plus a pipeline that runs after every close.

The name comes from *Bùtiān Gē*, an ancient Chinese star catalogue. People used it to tell the stars apart — not to predict fortunes. This project keeps that spirit: it does not forecast, it lines up today's facts into an order you can actually place.

> *Observe the way of heaven, follow it, and that is all.*

---

## What it is

- **A Windows desktop app** (`butian/`): a local pywebview window, paper-and-ink styling. No cloud, no account, no telemetry.
- **A daily pipeline** (`butian2/`): top up the bars → score the whole market → screen the fundamentals → write the buy plan. Four steps, about six minutes.
- **A backtest you can re-run** (`butian2/rebuild_bt.py` and friends): 5,839 forward-adjusted daily series, including 259 delisted stocks, from 2018 to today.

It is not a trading terminal. It does not place orders, connect to a broker, or look at intraday data. It answers one question: **tomorrow at the open — what to buy, how much, and where it hurts.**

## What it is not

- Not "AI predicts the market". The model learns a cross-sectional ranking of 20-day excess return. No price targets.
- Not free money. The best out-of-sample year was +140%, the worst +3%; drawdowns of −20% are normal for this style.
- Not built for size. Part of the alpha is a liquidity premium on small caps with ¥20–50M daily turnover. Capacity is small.
- Not turnkey. **The code is open; the data is not.** You fetch your own A-share history or plug in your own source.

---

## The interface

Seven pages, named after the ten heavenly stems. The one that matters every morning is the first.

| Page | Purpose |
|---|---|
| 首 · Today | what to buy today, how much, what the stop costs, and whether this plan is actually today's |
| 甲 · Candidates | the ten names and a one-paragraph case for the top one |
| 乙 · Report | valuation, K-line position, peer comparison, financial check-up for one stock |
| 丙 · Screen | screen the market on your own terms, with no model opinion mixed in |
| 丁 · Holdings | a manual ledger you can edit and save |
| 戊 · Research | equity curve, yearly returns, four gates, hit rate of past lists |
| 己 · Lab | turn the factor weights and structural knobs, re-pick on the spot |

The Today page has one hard rule, and it is the most important design decision in the whole project:

> If the plan date is not the latest trading day, the page turns red: **"No new orders today."**

The UI reads `trade_plan.csv` from disk, not some in-memory state. When the dates disagree it says so instead of showing stale numbers that look current. **A crashed program is annoying; trading a stale plan is expensive.**

---

## The daily pipeline

```
sync_raw.py      top up the last 12 daily bars (Tencent, forward-adjusted)   ~4 min
fetch_spot.py    whole-market snapshot, four hosts in rotation               ~1 min
data_gate.py     stop below 97% completeness — no plan that day              ~10 s
ml_daily.py      score all 5,580 stocks (gradient-boosted trees)              ~4 min
quality_gate.py  fundamental check-up on the top 10 (Eastmoney F10)           ~1 min
v20_pick.py      keep score ≥ 70 → write the buy plan                         ~1 s
```

Each step appends a `[STEP]` line and its exit code to `live_run.log`. If the machine shuts down mid-run, the UI can name the step that died instead of leaving half a progress bar.

Everything lands in `quant_store/`:

- `picks_blend.csv` — ten candidates (5 machine-learned, 5 linear, one per industry)
- `quality.csv` — fundamental score and verdict for each
- `trade_plan.csv` — what passed the gate and can be bought tomorrow
- `watch_only.csv` — what did not, kept as evidence
- `pred_tier.json` — which tier today's score falls into, which sets how many names and how much each

---

## Where the picks come from

### Two engines

Same universe, two logics, five names each:

**Machine learning** — 16 features (5/20/60-day momentum, 1-day reversal, 20/60-day volatility, turnover change, illiquidity, log turnover, max daily move over 20 days, skew, 20-day position, 250-day high/low, overnight gap), ranked by gradient-boosted trees. The label is *20-day forward return minus the equal-weighted market return of the same day* — the model learns to pick, not to guess the index.

**Linear** — four hand-written factors, fixed weights: illiquidity, low volatility, small turnover, volume contraction.

The two lists barely overlap. That is not redundancy, it is deliberate style diversification: in 2026 the ML book was −3% while the linear book was +22.5%. Betting on either one alone gets you killed in the year its style goes out of favour.

### Why ten names and twenty days

None of this was chosen by taste. Every parameter corresponds to an idea that the data rejected:

| Idea | Measured | Verdict |
|---|---|---|
| One stock, all in, compound fast | 5.88% a year, −55.3% drawdown | concentration amplifies volatility, not return |
| Two stocks, fully invested | 14.7%, −24.1% | return up, drawdown up too |
| Daily rebalance | 21.9%, −35.9% | right factor horizon, unacceptable risk |
| 5-day rebalance | 23.4%, −28.7% | same |
| 20-day, ten names, industry cap 1 | 15.6%, Sharpe 0.93 (full history) | adopted |
| Stop-loss (−8/−10/−12/−15/−20%) | all five worse than no stop | the strategy buys low-volatility mean reversion; cutting at the low misses the bounce |
| Breadth gate / trend gate / vol targeting / style hedge | worse than baseline, or noise-level | dropped |

One honest note: **the step from 13.85% to 15.56% is not stock-picking skill, it is a liquidity premium.** Raise the turnover floor from ¥20M to ¥50M and the annual return falls to 5.23%; raise it to ¥100M and it turns negative. Same factors, and the edge disappears with the threshold.

### Three gates

1. **Prediction tier — decides how much.**
   Take the five highest scores each day and look at where their average sits in history. Tested over 1,652 trading days:

   | Tier | Mean score | 20-day excess | Win rate |
   |---|---|---|---|
   | lowest | 0.044 | +2.92% | 59.2% |
   | low | 0.066 | +2.13% | 53.0% |
   | mid | 0.083 | +5.93% | 60.0% |
   | high | 0.102 | +8.35% | 67.6% |
   | highest | 0.141 | +9.21% | 71.0% |

   The bottom tier is still positive, so the rule is not "go to cash" — it is "size down": ≥0.10 up to 5 names, 0.07–0.10 five names at ¥6,750 each, 0.06–0.07 three names, below 0.06 one name.

2. **Quality gate — decides whether at all.**
   Earnings trend, adjusted net profit YoY, operating cash flow per share ÷ EPS, debt ratio, ROE, gross margin, PE. Scored out of 100; only ≥70 enters the buy list. This gate has **veto power**: no matter how high the model's score, a bad balance sheet does not get bought.

   It cannot be backtested — Eastmoney's F10 endpoint only serves today's snapshot, and applying it backwards is look-ahead bias. So it is validated on the live ledger instead, and the docs say so rather than pretending otherwise.

3. **Date gate — decides whether the plan is usable.**
   If the list date is not today, the plan is refused. An earlier version shipped a UI that displayed a December 2 list while the user believed it was today's. This gate exists because of that incident.

---

## Measured results

Basis: 5,480 tradable stocks, 2,140 trading days, Nov 2018 – Dec 2026, forward-adjusted, costs included (3bp commission + 5bp stamp duty + 10bp slippage).

| Strategy | Annual | Drawdown | Sharpe |
|---|---|---|---|
| Equal-weight market | 4.76% | — | — |
| Linear 4-factor · 10 names · 20 days | 13.85% | −33.1% | 0.85 |
| Same, one name per industry | 15.56% | — | 0.93 |
| Pure ML · 10 names (from 2020) | 66.4% | −22.4% | 1.46 |
| Dual engine 5+5 (from 2020) | 58.6% | −19.3% | 1.65 |

Dual engine year by year: 2020 +48%, 2021 +128%, 2022 +52%, 2023 +41%, 2024 +59%, 2025 +140%, 2026 +3%.

**Do not treat these as a forecast.** 2020–2021 was a tailwind for small caps; by 2026 the edge has flattened to +3%. A realistic centre is 9–13%, with −20% drawdowns along the way.

### Four ways this backtest tries not to fool itself

- **30-day embargo.** The training set drops the last 30 trading days, whose 20-day labels are not realised yet.
- **Yearly rolling retrain.** Each year is trained only on data up to the previous year-end, and predicts only that year.
- **Label permutation control.** Shuffle the labels and rerun: annual return collapses to 2.5–13%, against 66% for the real model.
- **Raw K-line recheck.** Sample trades and verify entry/exit prices against the original series: 0.000pp error.

There is also a negative result worth more than the positive ones. A popular Bollinger-band indicator circulating on Douyin was reproduced end to end: **239,206 trades, average hold 5.1 days, +0.73% per trade against +0.66% for the equal-weighted market over the same windows. After 0.35% costs: −0.28%, beat rate 32.3%, negative in 8 of 9 years.** It is not wired into entries. The only piece kept is "touching the upper band → trim", as a warning.

---

## Install

Windows / macOS / Linux, Python 3.10+ (developed on 3.14).

```bash
git clone https://github.com/LOT-1/butian.git
cd butian
pip install -r requirements.txt
```

Three commands and you are running:

```bash
python butian2/doctor.py     # check deps, endpoints, disk, data — and tell you how to fix what's red
python butian2/build_db.py   # fetch → industry → panel → features; rerun resumes where it stopped
python start.py              # open the window
```

`doctor.py` only reads. It exists for a plain reason: newcomers lose most of their time to environment problems, and a broken environment produces misleading errors — `ModuleNotFoundError` looks like broken code when a package is simply missing; "no data returned" looks like a dead endpoint when the network is blocking it.

`build_db.py` takes about an hour the first time (5,600 tickers × 8.8 years), minutes after that. The four steps underneath — `crawl_full`, `em_industry`, `rebuild_bt`, `ml_lab` — can be run alone, but running them together means nothing gets skipped.

The window needs the WebView2 runtime (bundled with Win11; Win10 may need the installer; on macOS/Linux pywebview looks for GTK or Qt, unverified). You can also skip the GUI entirely: the engine writes its plan to `quant_store/trade_plan.csv`.

**Read `docs/data.en.md` before you start.** The data traps (volume units, adjustment breaks, missing delisted stocks) outnumber the code traps.

### Daily update

```bash
python butian2/run_live.py    # prices → snapshot → data gate → score → fundamentals → plan
```

`run_live.bat` on Windows is only a shell around that script — the logic lives in the `.py`, because logic in a `.bat` is logic only Windows can run.

### Data

The repository ships no data. To run, you need:

| Path | Content |
|---|---|
| `butian2/raw/*.parquet` | one file per stock: date/open/high/low/close/volume/amount, forward-adjusted |
| `butian2/universe.csv` | universe, column `code` (6 digits) |
| `butian2/industry.csv` | code → industry mapping |
| `butian2/features_ml.parquet` | feature table plus the `excess20` label |
| `quant_store/*` | engine output (created on first run) |

---

## Layout

```
butian/
├─ butian/              desktop app
│  ├─ app.py            window and JS API
│  ├─ store.py          data layer: files → one dict the UI can render
│  ├─ plan21.py         plan bridge: read engine output, check dates, compute odds
│  ├─ paths.py          three roots: resources, data, config
│  ├─ mx.py             Miaoxiang MCP client (optional, needs EM_API_KEY)
│  └─ ui/               index.html / app.css / app.js
├─ butian2/             engine
│  ├─ doctor.py         environment check
│  ├─ build_db.py       one-command build
│  ├─ run_live.py       daily pipeline
│  ├─ crawl_full.py     full history fetch
│  ├─ em_industry.py    industry classification
│  ├─ sync_raw.py       daily bar top-up
│  ├─ rebuild_bt.py     panel rebuild
│  ├─ ml_lab.py         features and labels
│  ├─ ml_daily.py       daily scoring
│  ├─ quality_gate.py   fundamental gate
│  ├─ data_gate.py      data completeness gate
│  ├─ v20_pick.py       buy gate
│  ├─ pred_gate.py      prediction-tier validation
│  └─ trading_day.py    last closed session
├─ quant_store/         data directory (git-ignored)
├─ docs/                architecture, data, strategy, FAQ
├─ tests/               pure-logic checks (tiers, parsing, calendar, data gate)
├─ .github/             CI and issue / PR templates
├─ CHANGELOG.md         why each change happened
├─ CONTRIBUTING.md      read this before touching code
├─ start.py             launcher (any OS)
├─ fetch_spot.py        whole-market snapshot
├─ run_live.bat         Windows shell around run_live.py
└─ 步天.bat             Windows launcher
```

---

## Known defects

Listed here so nobody has to discover them the hard way:

1. **No point-in-time fundamentals.** The quality gate uses today's Eastmoney snapshot; it cannot be replayed in a backtest, so its contribution is unmeasured.
2. **Turnover is estimated.** Tencent's daily feed gives volume but not amount; amount is reconstructed as `(high+low+close)/3 × lots × 100`. A few tickers have 100× unit errors, hence the `f_shares ≤ 200M shares` sanity filter.
3. **Industry mapping is a 2026 snapshot.** Backtesting 2018 with 2026 industry labels is look-ahead bias; the size of the effect is unmeasured.
4. **Execution is manual.** You place limit orders yourself between 9:35 and 9:45 the next morning. No broker integration, and none planned.
5. **Small capacity.** See the liquidity-premium note. Do not run this with more than a few million RMB.
6. **Windows only.** The pywebview layer is untested on Linux/macOS; the engine in `butian2/` is cross-platform.

---

## Disclaimer

This code is for research and teaching. Nothing in A-shares extrapolates linearly; this system has produced a −33% drawdown and a full year of underperformance. **If you trade on it, the losses are yours.**

The author is not a licensed investment adviser. Nothing here is investment advice.

## License

MIT. See [LICENSE](LICENSE).

中文: [README.md](README.md)
