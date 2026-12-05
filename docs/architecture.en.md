# Architecture

There is one straight line through this machine: **data comes in, becomes a number, becomes an order.**

Nothing in between is allowed to "helpfully predict". Prediction happens in exactly one place (the model in `ml_daily.py`); everything else reads files, normalises units, and lays things out.

## Three layers

```
┌──────────────────────────────────────────────┐
│  butian/ui        HTML + CSS + JS             │
│  Layout only. Every number comes from Python. │
└───────────────┬──────────────────────────────┘
                │  pywebview js_api (same process, no network)
┌───────────────▼──────────────────────────────┐
│  butian/app.py    window and API whitelist    │
│  butian/store.py  files in quant_store → dict │
│  butian/plan21.py engine bridge + date gate   │
└───────────────┬──────────────────────────────┘
                │  reads CSV / parquet / json
┌───────────────▼──────────────────────────────┐
│  butian2/         engine (headless scripts)   │
│  crawl → sync → score → gate → plan           │
└──────────────────────────────────────────────┘
```

### Why the UI never touches the model

The first comment in `store.py` says it plainly: strategy, backtesting and selection all run in the engine; this layer recomputes nothing.

That is not fastidiousness. The previous version mixed "read files, compute spreads, paint pixels" into one 110k-line `quant_desktop.py`. Changing a row height meant editing three places, and worse — **the number the UI showed did not match the backtest**. A user saw 12% where the backtest said 9%, and nobody could explain the gap.

Now the UI only converts units: one column in a parquet becomes one row in a table. The only way it can be wrong is by reading the wrong file — and that failure is now visible.

### Three roots

`paths.py` splits paths three ways, because they separate once you package the app:

| Root | Contents | From source | Packaged |
|---|---|---|---|
| resources | `ui/`, read-only config | repo root | PyInstaller unpack dir |
| data | `quant_store/` (writable) | `repo/quant_store` | `store/` beside the exe, else `%LOCALAPPDATA%` |
| config | `quant_config.json` | repo root | data root |

The `BUTIAN_STORE` environment variable overrides the data root — useful for running two datasets side by side.

## Life of a plan

```
15:10  scheduled task QuantLive fires run_live.bat → run_live.py
        │
        ├─ [STEP] sync_raw     top up 12 bars      writes raw/*.parquet
        ├─ [STEP] fetch_spot   market snapshot     writes spot_sum.json / spot_stamp.txt
        ├─ [STEP] data_gate    completeness gate   writes data_gate.json (fails under 97%)
        ├─ [STEP] ml_daily     score the market    writes picks_blend.csv / ml_picks.csv
        ├─ [STEP] quality_gate fundamentals        writes quality.csv
        └─ [STEP] v20_pick     gate + plan         writes trade_plan.csv / watch_only.csv
                                                   writes pred_tier.json
       [DONE]
        │
next 09:00  open Butian → the Today page
        │
        ├─ plan21.plan() reads the four files
        ├─ last_trade_day() takes the max date found in raw/
        └─ dates disagree → red banner "no new orders today", no executable table
```

The completeness gate sits *before* scoring on purpose. `ml_daily` has no idea that half the market is still sitting on yesterday's bar; it will happily pick ten "strongest" names from a race half the field never ran. Stopping that upstream is far cheaper than explaining it on the UI afterwards.

### Why the date gate has to exist

On 2026-12-03 the engine produced a new list, but the UI was reading a different file written by an older pipeline. The user saw ten stocks and assumed they were today's. Prices had moved; every stop level was wrong.

That is not a bug, it is **two pipelines each writing their own truth with nobody responsible for reconciling them**.

There are three ways to fix it:

1. Shallow: add a "last updated" label. (Useless — the label can be right while the table is wrong.)
2. Middle: let the UI recompute. (Worse — then it disagrees with the backtest again.)
3. Deep: **one source of truth, the source carries a date, and a mismatched date refuses to render.**

We took the third. `v20_pick.py` has the same gate on the other side: if `picks_blend.csv` is not dated today, it refuses to write a plan. Two gates, same day, no seam between them.

### Pipeline markers

`run_live.py` writes a `[STEP] name` line with exit code and duration before and after every stage, and `[DONE]` at the end. `run_live.bat` is a three-line shell around it — logic kept in a batch file means the source is unreadable on macOS and Linux.

The test is crude on purpose: **is `[DONE]` in the log?** Present means it finished; absent means it was cut off. Killed, powered down, terminated by the scheduler — they all look the same, "no DONE".

`plan21._pipeline()` reads the last `=====` block and counts the `[STEP]` lines to name the step that died. The UI prints "stopped at step 2".

There is exactly one way the block header goes unrecognised: a Ctrl+C leaves a stray `^C` with no newline, the next run's `=====` glues onto it as `^C===== ...`, the parser falls back to the previous block, and the UI shows yesterday's pipeline forever. Fixed at both ends — a newline is guaranteed before appending, and the parser tolerates the prefix.

## Front end

Zero rounded corners, zero shadows, zero gradients. Hierarchy comes from type size, letter spacing and hairline rules. Three colours: paper (off-white), ink (near-black), vermilion (annotation).

That is not a taste statement, it is an information-density trade: less decoration means two more rows of numbers on the same screen.

Window size is derived from the registry's `AppliedDPI`, never hard-coded. It was hard-coded once at 1200×736; at 125% scaling the entire right column fell off the screen.

## Known architectural debt

- `store.py` is 2,400 lines and still one file. It shapes data for seven pages; splitting it requires unifying the snapshot structure first.
- `butian2/` is a folder of CLI scripts, not a package. Shared functions are imported through `sys.path.insert`, so moving files means editing each one.
- Tests cover pure logic only. `tests/test_pure.py` checks tier thresholds, field parsing, the calendar fallback and the data-gate verdict — the places where a mistake raises nothing and simply produces a wrong answer. A backtest takes an hour and stays out of CI, so "is the number right" still means checking it against the raw source by hand. There is no shortcut there.
