"""数据完整度闸门：没补完，就别出单。

为什么要有这道闸
----------------
12-04 那天，sync_raw 补到 1,000/5,578 就被掐断了（日志里留了个 ^C）。
后面的 ml_daily 照常跑完，照常打分，照常出十只候选——它不知道大半市场
还停在昨天。这种计划最危险：日期是对的，价格是真的，只是有一半的票
根本没参与比较。选出来的"最强"可能只是"唯一被算到的"。

判据
----
只看"还活着的票"：最后一根 K 线在最近 10 个自然日内的，才算当日该补到的。
退市股多年前就停了，把它们算进分母，覆盖率永远上不去，闸门就形同虚设——
真正要抓的是"本该补齐却断在半路"。

阈值 97%：低于它说明确实断了一大片；高于它只是零星停牌。

写出 data_gate.json，v20_pick.py 读它，ok=false 就拒绝生成计划。
"""
import glob
import json
import os

import pandas as pd

import trading_day

BASE = os.path.dirname(os.path.abspath(__file__))
STORE = os.path.join(os.path.dirname(BASE), "quant_store")
RAW = os.path.join(BASE, "raw")
MIN_RATE = 0.97
# 十天没有新 K 线，就当它已经不在这张牌桌上了（停牌核查的票也很少连停十天）
ACTIVE_DAYS = 10


def check():
    asof = trading_day.last_closed()
    day = pd.Timestamp(asof).date()
    edge = (pd.Timestamp(asof) - pd.Timedelta(days=ACTIVE_DAYS)).date()
    files = glob.glob(os.path.join(RAW, "*.parquet"))
    if not files:
        return {"asof": asof, "total": 0, "active": 0, "fresh": 0, "stale": 0,
                "rate": 0.0, "ok": False, "reason": "raw 是空的，没抓过数据"}

    fresh = stale = dead = err = 0
    for f in files:
        try:
            d = pd.read_parquet(f, columns=["date"])
            if not len(d):
                err += 1
                continue
            last = pd.Timestamp(d["date"].iloc[-1]).date()
        except Exception:
            err += 1
            continue
        if last >= day:
            fresh += 1
        elif last >= edge:
            stale += 1
        else:
            dead += 1

    active = fresh + stale
    rate = fresh / active if active else 0.0
    ok = rate >= MIN_RATE
    return {
        "asof": asof, "total": len(files), "active": active,
        "fresh": fresh, "stale": stale, "dead": dead, "err": err,
        "rate": round(rate, 4), "ok": ok, "min_rate": MIN_RATE,
        "reason": "" if ok else (
            "活跃的 %d 只里只有 %d 只（%.1f%%）补到了 %s，低于 %.0f%%。"
            "多半是 sync_raw 被中断，重跑一遍再出计划。"
            % (active, fresh, rate * 100, asof, MIN_RATE * 100)),
    }


def main():
    r = check()
    with open(os.path.join(STORE, "data_gate.json"), "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=1)
    print("数据完整度 %.1f%%（活跃 %d 只，已补 %d，落后 %d，退市 %d）→ %s"
          % (r["rate"] * 100, r["active"], r["fresh"], r["stale"], r["dead"],
             "通过" if r["ok"] else "不通过"))
    if not r["ok"]:
        print(r["reason"])
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
