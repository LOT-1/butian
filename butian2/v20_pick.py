"""步天 v20：把质量闸门从"事后打分"变成"买入闸门"

v19 的问题：ml_daily 无论质量如何都输出 10 只，quality_gate 只在旁边打分，
买入清单和打分清单是两张皮。结果就是"名单 10 只、能买 1 只"。

v20 的做法：
1) 只保留 score >= 70（可关注）的标的，其余降级为观察池
2) 最多 5 只，按质量分排序
3) 单只金额 6000-7500，按通过数量自适应：1 只 7500、2 只 7500、3-4 只 7500、5 只 6000
4) 每只给止损 -6%、目标 +12%、持有 20 日
5) 输出 trade_plan.csv（明日可执行）和 watch_only.csv（只观察）

用法：python v20_pick.py     （在 quality_gate.py 之后跑）
"""
import json
import os

import numpy as np
import pandas as pd

import trading_day

BASE = os.path.dirname(os.path.abspath(__file__))
STORE = os.path.join(os.path.dirname(BASE), "quant_store")

CAP = 30000.0
MIN_ONE = 6000.0
MAX_ONE = 7500.0
MAX_N = 5
MIN_SCORE = 70
STOP_PCT = 0.94
TARGET_PCT = 1.12
HOLD_DAYS = 20


def _last_close(code):
    """raw 里最后一根收盘价。取不到就返回 0，让调用方回退。"""
    p = os.path.join(BASE, "raw", code + ".parquet")
    if not os.path.exists(p):
        return 0.0
    try:
        d = pd.read_parquet(p, columns=["date", "close"]).sort_values("date")
        return float(d["close"].iloc[-1])
    except Exception:
        return 0.0


def _holdings():
    """账上还压着多少仓。

    这个数不读，计划就会按"满本金"下单：旧仓 7,851 加新单 12,468，
    三万的账户瞬间到六七成。仓位是在最容易被忽略的地方翻倍的。
    """
    p = os.path.join(STORE, "holdings.csv")
    if not os.path.exists(p):
        return []
    try:
        h = pd.read_csv(p, dtype={"code": str})
    except Exception:
        return []
    out = []
    for _, r in h.iterrows():
        code = str(r.get("code") or "").zfill(6)
        n = int(float(r.get("shares") or 0))
        px = _last_close(code) or float(r.get("price") or 0)
        out.append({"code": code, "name": str(r.get("name") or ""), "shares": n,
                    "price": round(px, 2), "mv": round(n * px, 0),
                    "date": str(r.get("date") or "")})
    return out


def _market_budget(d_str):
    """读取 quant_store/market_state.json，输出风险预算上限。

    文件缺失时返回 1.0，保持旧行为不变；文件存在但字段不全、日期与目标交易日
    不一致或显式标注 review_required 时 fail-closed 返回 0.0，
    避免拿过期或半张状态表配今天的单。
    """
    p = os.path.join(STORE, "market_state.json")
    if not os.path.exists(p):
        return {"budget": 1.0, "tier": "unknown", "events": [],
                "calendar_stale": False, "source": "absent"}
    import json as _json
    from datetime import date as _date
    from market_state import MarketState, combined_budget
    try:
        with open(p, encoding="utf-8") as f:
            g = _json.load(f)
        st = MarketState(
            turnover_ratio_250=float(g["turnover_ratio_250"]),
            margin_trend_20d=float(g["margin_trend_20d"]),
            etf_flow_20d=int(g["etf_flow_20d"]),
            semi_vs_dividend_60d=float(g["semi_vs_dividend_60d"]),
        )
    except Exception as e:
        return {"budget": 0.0, "tier": "invalid", "events": [],
                "calendar_stale": False, "source": "invalid: %s" % e}
    d = _date.fromisoformat(d_str) if d_str else _date.today()
    state_date = str(g.get("date") or "").strip()
    if state_date:
        try:
            if _date.fromisoformat(state_date) != d:
                return {"budget": 0.0, "tier": "stale_state", "events": [],
                        "calendar_stale": False,
                        "source": "stale: market_state.json 日期 %s != 目标交易日 %s" % (state_date, d.isoformat())}
        except ValueError:
            return {"budget": 0.0, "tier": "invalid", "events": [],
                    "calendar_stale": False, "source": "invalid: state date %s" % state_date}
    if bool(g.get("review_required")):
        return {"budget": 0.0, "tier": "review_required", "events": [],
                "calendar_stale": True, "source": "market_state.json review_required"}
    out = combined_budget(d, st)
    out["source"] = "market_state.json"
    return out


def size_plan(buy, per, avail, min_one=MIN_ONE, lot=100):
    """按单只预算与可用额度生成整手计划，买不起一手就剔除，绝不强行补到 100 股。

    逐只按原有顺序（已按质量分排序）尝试，跳过过贵标的后继续看后面的便宜标的；
    返回 (入选行, 剔除原因计数)。所有约束均为硬约束：
      per >= min_one、shares >= lot、shares * price <= min(per, avail_remaining)。
    """
    if per < min_one or avail <= 0:
        return buy.iloc[0:0].copy(), {"below_min_one": len(buy)}
    picks, dropped = [], {}
    remaining = float(avail)
    for _, row in buy.iterrows():
        px = float(row["price_plan"])
        if not (px > 0) or not (np.isfinite(px)):
            dropped["invalid_price"] = dropped.get("invalid_price", 0) + 1
            continue
        cap = min(float(per), remaining)
        shares = int(cap / px // lot) * lot
        if shares < lot:
            dropped["lot_or_budget"] = dropped.get("lot_or_budget", 0) + 1
            continue
        picks.append((row.name, shares, round(shares * px, 2)))
        remaining -= shares * px
    if not picks:
        return buy.iloc[0:0].copy(), dropped
    plan = buy.loc[[i for i, _, _ in picks]].copy()
    plan["shares"] = [s for _, s, _ in picks]
    plan["amount"] = [a for _, _, a in picks]
    return plan, dropped


def effective_budget(max_n, per, budget, min_one=MIN_ONE, cap=CAP):
    """风险预算缩放：单只金额不低于 min_one，通过缩减只数满足总预算上限。

    直接把单只金额按比例缩到 1800 元会让 5 元最低佣金占比达 0.28%/边，
    因此改为保住单只下限并压只数，使 n * per <= cap * budget 成为硬约束。
    """
    if budget <= 0.0:
        return 0, 0.0, "budget_zero"
    total_cap = float(cap) * budget
    scaled = max(float(min_one), float(per) * budget)
    if scaled > total_cap:
        return 0, scaled, "single_lot_exceeds_budget"
    n = min(int(max_n * budget), int(total_cap // scaled))
    if n <= 0:
        return 0, scaled, "zero_lots_after_budget"
    return n, scaled, "ok"


def main():
    pb = pd.read_csv(os.path.join(STORE, "picks_blend.csv"), dtype={"code": str})
    pb["code"] = pb["code"].str.zfill(6)
    date = str(pb["date"].iloc[0]) if "date" in pb.columns and len(pb) else ""

    qp = os.path.join(STORE, "quality.csv")
    if not os.path.exists(qp):
        print("quality.csv 缺失，先跑 quality_gate.py")
        return
    qy = pd.read_csv(qp, dtype={"code": str})
    qy["code"] = qy["code"].str.zfill(6)

    m = pb.merge(
        qy[["code", "score", "verdict", "pe", "np_yoy", "kcf_yoy", "ocf_eps",
            "roe", "gm", "debt", "notes"]],
        on="code", how="left",
    )
    m["score"] = pd.to_numeric(m["score"], errors="coerce")

    # 预测分绝对水平 → 总仓位档位（历史检验见 pred_gate.py / pred_gate.csv）
    # top5 平均预测分五等分对应未来 20 日超额：0.044→+2.9%、0.066→+2.1%、0.083→+5.9%、
    # 0.102→+8.4%、0.141→+9.2%，胜率 59%→71%。低档不是不能赚，是赔率差，故缩仓。
    mp = pd.read_csv(os.path.join(STORE, "ml_picks.csv"), dtype={"code": str})
    mp["code"] = mp["code"].str.zfill(6)
    top5_pred = float(mp.sort_values("pred", ascending=False).head(5)["pred"].mean())
    if top5_pred >= 0.10:
        tier, max_n, per = "强", MAX_N, MAX_ONE
    elif top5_pred >= 0.07:
        tier, max_n, per = "中", MAX_N, 6750.0
    elif top5_pred >= 0.06:
        tier, max_n, per = "弱", 3, MIN_ONE
    else:
        tier, max_n, per = "极弱", 1, MIN_ONE

    # 市场状态只收紧风险预算上限，不生成买卖点；文件缺失时保持旧行为。
    mb = _market_budget(date)
    budget = float(mb["budget"])
    hold = _holdings()
    hold_mv = sum(x["mv"] for x in hold)
    if budget <= 0.0:
        print("市场状态预算为 0（%s / %s），今日不出新单" % (mb["tier"], mb["source"]))
        max_n, per, avail = 0, 0.0, 0.0
        buy = m.iloc[0:0].copy()
        budget_reason = "budget_zero"
    else:
        max_n, per, budget_reason = effective_budget(max_n, per, budget)
        buy = (m[m["score"] >= MIN_SCORE].sort_values("score", ascending=False).head(max_n).copy()
               if max_n > 0 else m.iloc[0:0].copy())
        # 新单不能把旧仓顶出预算。可用额度 = 本金 − 已持仓市值，再受状态预算约束。
        avail = max(0.0, min(CAP - hold_mv, CAP * budget))
        if max_n > 0 and len(buy) > 0 and per * len(buy) > avail:
            scaled = float(int((avail / len(buy)) // 100) * 100)
            if scaled >= MIN_ONE:
                per = scaled
            else:
                max_n, per, budget_reason = 0, 0.0, "avail_below_min_one"
                buy = m.iloc[0:0].copy()
        if mb["review_required"]:
            print("警告：事件日历已过期，需人工复核更新 market_state.py")
        if budget_reason != "ok":
            print("风险预算缩放后不满足最小可执行单（%s），今日不出新单" % budget_reason)
    buy["price_plan"] = buy["close"].astype(float).round(2)
    buy, dropped = size_plan(buy, per, avail)
    if dropped:
        print("整手/预算过滤剔除 %d 只：%s" % (sum(dropped.values()), dropped))
    rest = m[~(m.index.isin(buy.index))].copy()

    today = trading_day.last_closed()
    if date != today:
        print("拒绝生成：picks_blend.csv 是 %s 的名单，不是今天 %s。" % (date or "未知", today))
        print("先跑 sync_raw.py → ml_daily.py → quality_gate.py，再跑本脚本。")
        return

    # 数据没补齐就出单，是在拿半张牌桌当全市场。data_gate 由流水线在 ml_daily 之前写；
    # 文件不存在（老版本、手跑）时放行，但要明说，别让人以为是全量的结论。
    gp = os.path.join(STORE, "data_gate.json")
    if os.path.exists(gp):
        try:
            g = json.load(open(gp, encoding="utf-8"))
        except Exception:
            g = {}
        if g and not g.get("ok", True):
            print("拒绝生成：%s" % g.get("reason", "数据完整度不足"))
            print("如果确认只是零星停牌，把门槛下调或删掉 data_gate.json 再跑。")
            return
    else:
        print("（没有 data_gate.json，按全量假设继续；正式流水线会先写这个文件）")

    # 档位与计划同生共死：日期闸没过就不写，免得界面拿隔夜的档位配今天的仓。
    with open(os.path.join(STORE, "pred_tier.json"), "w", encoding="utf-8") as f:
        json.dump({"date": date, "tier": tier, "pred_mean": round(top5_pred, 4),
                   "max_n": int(max_n), "per": float(per),
                   "market_budget": budget, "market_state": mb["tier"],
                   "market_events": mb["events"], "calendar_stale": mb["calendar_stale"],
                   "hold_mv": round(hold_mv, 0), "avail": round(avail, 0),
                   "at": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M")},
                  f, ensure_ascii=False, indent=1)

    if len(buy) == 0:
        print("%s 无合格标的 → 空仓，等下一个交易日" % date)
        pd.DataFrame(columns=["date", "code", "name", "engine", "price_plan", "score",
                              "shares", "amount", "stop", "target", "hold_days", "note"]
                     ).to_csv(os.path.join(STORE, "trade_plan.csv"), index=False, encoding="utf-8-sig")
        rest.to_csv(os.path.join(STORE, "watch_only.csv"), index=False, encoding="utf-8-sig")
        return

    n = len(buy)

    buy["stop"] = (buy["price_plan"] * STOP_PCT).round(2)
    buy["target"] = (buy["price_plan"] * TARGET_PCT).round(2)
    buy["date"] = date
    buy["hold_days"] = HOLD_DAYS
    buy["note"] = buy["notes"].fillna("")

    out = buy[["date", "code", "name", "engine", "price_plan", "score", "shares",
               "amount", "stop", "target", "hold_days", "note"]].reset_index(drop=True)
    out.to_csv(os.path.join(STORE, "trade_plan.csv"), index=False, encoding="utf-8-sig")
    rest.to_csv(os.path.join(STORE, "watch_only.csv"), index=False, encoding="utf-8-sig")

    print("\n%s 预测档 %s（top5均分 %.4f）→ 最多 %d 只、单只 %.0f 元；实际可买 %d 只："
          % (date, tier, top5_pred, max_n, per, n))
    for _, r in out.iterrows():
        print("  %-6s %-8s %s  %5.2f元  %5d股  %6.0f元  止损%5.2f  目标%5.2f  分%d"
              % (r["code"], r["name"], r["engine"], r["price_plan"], r["shares"],
                 r["amount"], r["stop"], r["target"], r["score"]))
    cash = CAP - hold_mv - out["amount"].sum()
    if hold_mv > 0:
        print("旧仓 %.0f 元（%s），可用 %.0f 元；本次 %.0f 元，合计仓位 %.1f%%"
              % (hold_mv, "、".join("%s %d股" % (x["code"], x["shares"]) for x in hold),
                 avail, out["amount"].sum(), (hold_mv + out["amount"].sum()) / CAP * 100))
    print("合计 %.0f 元，留现金 %.0f 元（闲置当日做 GC001 逆回购，年化约 1.45%%）" % (out["amount"].sum(), cash))
    print("执行：次日 9:35-9:45 限价挂单；较前收高开 >3% 跳过该只；未成交次日再挂")
    from execution_model import CostModel
    cm = CostModel()
    notional = float(out["amount"].mean()) if len(out) else per
    rt = cm.explicit_cost(notional, date, is_sell=False) + cm.explicit_cost(notional, date, is_sell=True)
    print("成本（显式口径）：单只均值 %.0f 元，双边 %.2f 元（%.3f%%），含最低佣金 5 元/边、过户、印花与单边 10bp 滑点"
          % (notional, rt, rt / notional * 100 if notional else 0.0))
    print("\n观察池 %d 只（不买）：" % len(rest))
    for _, r in rest.iterrows():
        print("  %-6s %-8s 分%s  %s" % (r["code"], r["name"],
                                        int(r["score"]) if pd.notna(r["score"]) else "-",
                                        str(r["notes"])[:40] if pd.notna(r["notes"]) else ""))


if __name__ == "__main__":
    main()
