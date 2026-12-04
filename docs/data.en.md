# Data

Backtests are decided by data, not models. This page records the traps this system actually hit, and the conventions it now uses.

## Sources

| Purpose | Endpoint | Notes |
|---|---|---|
| Full history (bootstrap) | Tencent `proxy.finance.qq.com/ifzqgtimg/appstock/app/fqkline/get` | forward-adjusted, 640 bars per call, ~0.49 s/ticker |
| Fallback | `web.ifzq.gtimg.cn` same path | same feed, different CDN |
| Daily top-up | same, last 12 bars | enough for gaps under 12 sessions |
| Live snapshot | `qt.gtimg.cn/q=` in batches of 40 | after the close, includes turnover in ¥10k |
| Universe | Sina quote list | ~5,580 tickers, includes Beijing exchange |
| Industry | Eastmoney `push2.eastmoney.com/api/qt/clist/get` | field `f100`, 129 industries |
| Fundamentals | Eastmoney F10 `ZYZBAjaxNew` | 8 reporting periods, today's snapshot only |
| Money flow | Eastmoney `push2his` fflow | requires `ut=b2884a393a59ad64002292a3e90d46a5` |

Delisted names (259 of them) come from a separate historical pull. **A backtest without delisted stocks is systematically optimistic**, because it implicitly assumes you only ever bought companies that survived.

## Schemas

`raw/{code}.parquet`, one file per ticker:

| Column | Type | Unit |
|---|---|---|
| date | datetime64 | trading day |
| open / high / low / close | float | forward-adjusted |
| volume | float | **shares** (Tencent returns lots; multiplied by 100) |
| amount | float | yuan, **estimated** — see below |

`universe.csv`: `code` (6-digit string, zero-padded).
`industry.csv`: `code, name, industry, mktcap`.
`features_ml.parquet`: `date, code, f_*` (16 columns) plus the `excess20` label.

## Four traps

### 1. Volume units

Tencent returns lots; one lot is 100 shares. Forget the multiplier and every volume-derived factor (turnover, illiquidity, volume ratio) is wrong by an order of magnitude — and deceptively so, because the ranking still looks plausible, it just ranks something else.

### 2. Turnover is estimated

The daily feed has no turnover value. Reconstruct it as `(high+low+close)/3 × lots × 100`. Average-price approximation, ~1% error, acceptable.

A few tickers blow up. `688613` computed a 20-day average turnover of ¥9.58bn against a true ¥19.19M — a 500× error caused by a mismatch between the adjustment factor and the volume series.

Hence a sanity filter before scoring:

```python
f_shares = f_amt20 / close          # implied average daily shares traded
fdf = fdf[fdf["f_shares"] <= 2e8]   # drop anything above 200M shares
```

Scanning the market for "20-day turnover > ¥2bn and price < ¥10" returns 55 names; all were checked by hand and all were unit errors.

### 3. Adjustment breaks

Forward-adjusted series show fake jumps above ±35% around ex-rights dates. The full library has 174 such rows across 107 tickers, the worst a +7,280% "gain".

They never entered the top 10, but they poison research on things like next-day gaps. So:

- keep the raw series for scoring (rolling factors are robust to a single bad point)
- keep a cleaned `panel_clean.pkl` for research
- run `validate_data.py` daily

One conclusion this check destroyed: an early version found "stocks gapping up more than 6% returned +54.41% over the next 19 days". On the clean panel the same bucket returns +0.36% (5 trades). **Dirty data will hand you a beautiful, completely wrong signal.**

### 4. Suspensions and delistings

- Suspended days have no row; rolling windows count trading days, not calendar days.
- The final return segment of a delisted stock is missing. Do not fill it with zero — that assumes delisting costs nothing.
- `fwd20` is missing for about 60% of the last 45 days. That is expected: the labels are not realised yet. The training set therefore drops the last 30 trading days.

## Bootstrap order

```bat
python butian2\crawl_full.py     :: full pull, ~1 hour, resumable, failures to missing.csv
python butian2\merge_delist.py   :: merge delisted names (needs its own source)
python butian2\em_industry.py    :: industry → butian2\industry.csv
python butian2\rebuild_bt.py     :: panel → panel_all.parquet
python butian2\ml_lab.py         :: features and labels → features_ml.parquet
```

`crawl_full.py` retries across two CDNs; if both fail for a ticker it records the reason in `missing.csv`, and the next pass only fills the gaps.

## Daily data

```bat
python butian2\sync_raw.py
```

For each ticker it compares the local last date with today. A gap of ≤12 sessions means fetching 12 bars; a larger gap triggers a full refetch.

**It is not transactional.** Interrupt it and the earlier tickers are updated while the later ones are not. That is fine: `ml_daily.py` deletes any row dated today from `raw/` and rebuilds the last bar from the live snapshot. A half-finished sync costs nothing but time.

## Verification

Three queries tell you whether the data is healthy:

```python
# 1. abnormal daily moves
df = pd.read_parquet("butian2/panel_all.parquet")
bad = df[df["ret"].abs() > 0.35]
print(len(bad), bad["code"].nunique())     # expect ~174 rows / ~107 tickers

# 2. turnover magnitude
x = df[df["amt20"] > 2e9]
print(x[x["close"] < 10][["code", "amt20", "close"]])   # expect zero rows

# 3. coverage
print(df.groupby("date")["code"].nunique().tail(10))    # expect 5,000+
```

## What is missing

- **Point-in-time fundamentals.** Snapshot only. This is the root reason the quality gate cannot be backtested.
- **Intraday / tick data.** Every factor is daily.
- **Dragon-tiger lists, northbound flow, margin data.** Not wired.
- **Full announcement text.** The Miaoxiang endpoint returns summaries, is billed per call, and only supports single-ticker queries.
