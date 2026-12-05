# FAQ

## It won't start

**Double-clicking `步天.bat` does nothing.**

Check whether `quant_store/startup.log` got a new line.

- No new line → Python never started. Almost always a missing `pywebview`. `pythonw.exe` has no console, so a missing dependency exits silently and looks exactly like a broken program. The launcher now checks and installs it, and prints a message if the install fails.
- New line but stops at `boot` → data files missing; the next line says `ABORT data missing`.
- Stops at `window` → the WebView2 runtime is missing. Install Microsoft Edge WebView2 Runtime.

**`dist\步天\步天.exe` is blocked: "application control policy has blocked this file."**

Windows Smart App Control is in enforcement mode and blocks every self-built executable without a signature or cloud reputation. Repackaging will not help — it will never carry a Microsoft signature.

Use `步天.bat`. Same window, same data, launched through the signed `python.exe`, which the policy allows. You can also turn Smart App Control off, but turning it back on requires reinstalling Windows.

## The interface

**The home page says "no new orders today."**

The pipeline did not finish, or died halfway. Look at the "pipeline" block on the right: it names the step that stopped. Or read the last 20 lines of `butian2/live_run.log`.

Typical cause: the 15:10 scheduled task fired while the machine was asleep, or `sync_raw` was cut off by a shutdown.

Re-run manually:

```bat
run_live.bat
```

**The plan date is yesterday but today is a trading day.**

Then it is broken, and the date gate is doing its job — it would rather show nothing than let you trade yesterday's prices.

**The other six pages are empty.**

Those pages depend on historical files in `quant_store` (`picks.csv`, `equity.csv`, and friends). A fresh install has engine output but no history, so empty is correct.

## Using it

**How much capital do I need?**

The code assumes ¥30,000: ¥6,000–7,500 per name, up to five names. Below ¥10,000 the per-name size is too small and the ¥5 minimum commission eats 0.1% per side, which visibly degrades returns.

**Can it place orders automatically?**

No, and it is not planned. Broker APIs require qualifications and a capital threshold (QMT/PTrade typically start at ¥100,000), and automated execution turns a code bug directly into real losses. The design is: the program writes the plan, a human places the order.

**How often does it rotate?**

Every 20 trading days. Nothing happens in between, except a red flag at −20% and a review prompt at −30%.

**Why no stop-loss?**

Five levels tested, all worse than none. The strategy buys low-volatility mean reversion; cutting at the low misses the bounce. See `strategy.en.md`.

**The home page says "2 names, ¥12,468", but the warning says 69.5% exposure. Which is it?**

Both. ¥12,468 is the new order; ¥8,382 is an old position still on the book. The sum is your real exposure. The page used to report "58% in cash" — but that money was sitting in other stocks, not in cash.

To run a 40% book, close the old positions first. Don't rotate the same day: let the next plan regenerate so `v20_pick.py` recomputes the spendable amount from the updated holdings file.

**Can it trade Hong Kong or US stocks?**

The engine (`butian2/`) will run on any parquet with the same schema. But the factors were validated on A-share small caps; another market means redoing the research, not reusing it.

**Why not LSTM / Transformers?**

A bigger model is not needed. Gradient-boosted trees on 16 features already reach 66% out of sample, while a deep model at this data scale (~9.5M rows, 5,000 tickers) overfits more easily and cannot be explained. What limits returns is style and capacity, not model capacity.

**Can I add my own factor?**

Add a column to `FEAT` in `ml_lab.py`, mirror it in `ml_daily.py`, rerun `ml_lab.py` to rebuild features. Three rules: only data at or before day t; standardise cross-sectionally; check monotonicity in the `pred_gate.py` tier test before going live.

## Data

**Where does the data come from? Is it legal?**

Public quote endpoints from Tencent, Sina and Eastmoney, for personal research. No licence was purchased and no data is redistributed — the repository contains zero market data.

**How long does a full crawl take?**

About an hour (5,580 tickers × 0.49 s, 10 workers). The daily top-up takes about four minutes.

**What if the endpoints die?**

`crawl_full.py` has two CDNs. If both die you need a new source; the `HOSTS` list is the only place to change.

**Why is turnover estimated?**

Tencent's daily feed returns volume but not turnover. It is reconstructed as average price × volume, ~1% error, with a magnitude filter for broken tickers.

## Results

**Is 58.6% real?**

It is this code's backtest over 2020–2026: costs included, delisted stocks included, yearly rolling retrain, 30-day embargo. All four controls pass (permutation, doubled costs, widened book, dropped years).

But it is **not a forecast**. 2020–2021 was a tailwind for this style; by 2026 the edge has flattened to +3%. A realistic centre is 9–13%, with −20% drawdowns as normal.

**What if I'm losing money?**

First separate "normal drawdown" from "the strategy broke".

Normal: a single period worse than −8%, a year worse than −20%. Both have happened repeatedly; keep running.

Possibly broken: three consecutive rotation periods underperforming the equal-weight benchmark; or the liquidity premium closing. To test the latter, rerun with `MIN_AMT` at ¥50M — if the annual return collapses to 5%, the alpha is narrow; if it collapses even at ¥20M, the structure has changed.

**Can I use it commercially?**

MIT licence, yes. Compliance for data and endpoints is your responsibility.

## Development

**I changed the tier thresholds in `v20_pick.py` and the UI is wrong.**

`TIERS` in `butian/plan21.py` is a hard-coded copy. Change both. The duplication is deliberate: a UI that silently reads a broken threshold would display a wrong position size, which is worse than an obvious mismatch. `tests/test_pure.py` compares the two tier by tier, so changing one side turns CI red.

**What do I run after changing code?**

```bash
python tests/test_pure.py
```

Seven tests, two seconds. CI runs the same thing plus a syntax check on two Python versions. Backtests are not included — those take an hour.

**How do I add a page?**

Add a `<button class="nav" data-tab="x">` and a `<div class="pane" data-pane="x">` in `index.html`; add `if (key === "x") paintX()` to `switchTab()` in `app.js`; bump `grid-template-rows` on `#nav` in `app.css` to match the number of items.
