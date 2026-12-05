"""计划桥：把引擎的输出端，接进界面。

为什么单独一个模块
------------------
v20 之后，真正的买入清单在 trade_plan.csv，而界面读的还是 picks.csv。
两份文件由两条链路生成，日期、口径、股票都可以不一样——界面显示十二只，
实际能买的只有两只，这种错位比程序打不开更危险：它会让人照着下错单。

这里只做三件事：
1. 读 trade_plan / watch_only / quality / current_weights
2. 判这张计划是不是"今天的"（用交易日历，不用系统日期）
3. 把止损、目标、每股盈亏折算成金额，给出这一段行情下的赔率

不预测，不重算，不改写引擎的结论。
"""
import io
import json
import os
import csv

import paths

STORE = paths.STORE
RAW = os.path.join(os.path.dirname(paths.STORE), "butian2", "raw")

# 交易日历的取样：选几只从上市就没停过牌的大票。
# 用市场指数不行——market_index.csv 只在手动跑 fetch_index 时更新，
# 早就是旧的了；个股的 raw 由 sync_raw 每天补，才是真的日历。
CAL_SAMPLE = ("000001", "600000", "600519", "000002", "601318")

# 预测分四档，与 v20_pick.py 里的阈值必须一致。这里重复一次是故意的：
# 界面读不到就被改坏的阈值，只会显示错的档位；对不上时以 v20_pick 为准。
TIERS = ((0.10, "强", 5, 7500), (0.07, "中", 5, 6750),
         (0.06, "弱", 3, 6000), (-9.0, "极弱", 1, 6000))


def _csv(name):
    p = os.path.join(STORE, name)
    if not os.path.exists(p):
        return []
    try:
        with io.open(p, encoding="utf-8-sig", newline="") as f:
            return [dict(r) for r in csv.DictReader(f)]
    except Exception:
        return []


def _json(name, default=None):
    p = os.path.join(STORE, name)
    if not os.path.exists(p):
        return default
    try:
        with io.open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _f(v, d=0.0):
    try:
        if v is None or str(v).strip() == "" or str(v).lower() == "nan":
            return d
        return float(v)
    except Exception:
        return d


def _i(v, d=0):
    try:
        return int(float(v))
    except Exception:
        return d


def last_trade_day():
    """最新一个已收市的交易日。

    取几只大票 raw 的最后日期里最大的那个。sync_raw 按代码顺序补数据，
    半夜跑到一半被中断时，前面那些票已经是今天、后面还是上周——
    取最大值仍然是今天，这正是我们要的：日历有没有前进，
    和全市场有没有补完，是两件事。
    """
    best = ""
    for code in CAL_SAMPLE:
        p = os.path.join(RAW, code + ".parquet")
        if not os.path.exists(p):
            continue
        try:
            import pandas as pd
            d = pd.read_parquet(p, columns=["date"])
            if len(d):
                s = str(pd.Timestamp(d["date"].iloc[-1]).date())
                if s > best:
                    best = s
        except Exception:
            continue
    return best


def _tier(pred_mean):
    for lo, name, n, per in TIERS:
        if pred_mean >= lo:
            return {"name": name, "max_n": n, "per": per}
    return {"name": "极弱", "max_n": 1, "per": 6000}


def _pipeline():
    """上一次流水线跑到哪一步。

    run_live.bat 每步都会往 live_run.log 写一行 [STEP]，
    正常收尾写 [DONE]。中途被杀就没有 DONE——判据就这么简单。
    """
    p = os.path.join(os.path.dirname(STORE), "butian2", "live_run.log")
    if not os.path.exists(p):
        return {"state": "unknown", "at": "", "steps": [], "tail": ""}
    try:
        with io.open(p, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except Exception:
        return {"state": "unknown", "at": "", "steps": [], "tail": ""}

    start = -1
    for i, ln in enumerate(lines):
        # 老日志里有 "^C===== 时间 =====" 这种黏连（Ctrl+C 留下的半个行），
        # 认不出块头就会退回上一块，界面显示成昨天的流水线。
        if ln.replace("^C", "").lstrip().startswith("====="):
            start = i
    block = lines[start:] if start >= 0 else lines[-40:]
    at = ""
    if block and block[0].replace("^C", "").lstrip().startswith("====="):
        at = block[0].replace("^C", "").strip("= ").strip()
    steps = [ln.replace("[STEP]", "").strip() for ln in block if ln.startswith("[STEP]")]
    done = any(ln.startswith("[DONE]") for ln in block)
    bad = any("Traceback" in ln or "Error" in ln for ln in block[-15:])
    state = "ok" if done else ("failed" if bad else "interrupted")
    return {"state": state, "at": at, "steps": steps,
            "tail": "\n".join([x for x in block[-6:] if x.strip()])}


def _last_close(code):
    """最后一根 K 线的收盘价和它的日期。

    返回日期是有用的：sync_raw 按代码顺序补，半夜跑到一半会被掐断，
    前一千只已经是今天、后面的还停在昨天。不标日期，就没人知道
    这个市值是按哪天的价算的——差 3% 也不该悄悄差。
    """
    p = os.path.join(RAW, code + ".parquet")
    if not os.path.exists(p):
        return 0.0, ""
    try:
        import pandas as pd
        d = pd.read_parquet(p, columns=["date", "close"]).sort_values("date")
        return float(d["close"].iloc[-1]), str(pd.Timestamp(d["date"].iloc[-1]).date())
    except Exception:
        return 0.0, ""


def _holdings():
    """账上还压着哪些票。

    引擎按"本金 3 万"下单，看不见旧仓。旧仓 8 千、新单 1.2 万，
    账面就是 69% 仓位——和页面上写的"留现金 58%"是两回事。
    这里把两笔钱摆在一起算，界面才不会骗人。
    """
    rows = _csv("holdings.csv")
    out = []
    for r in rows:
        code = str(r.get("code") or "").zfill(6)
        n = _i(r.get("shares"))
        if not n:
            continue
        cost = _f(r.get("price"))
        px, px_date = _last_close(code)
        if not px:
            px = cost
        out.append({
            "code": code, "name": r.get("name") or "",
            "shares": n, "cost": round(cost, 2), "price": round(px, 2),
            "px_date": px_date,
            "mv": round(n * px, 0),
            "pnl": round((px - cost) * n, 0) if cost else 0,
            "pnl_pct": round((px / cost - 1) * 100, 2) if cost else 0,
            "date": r.get("date") or "",
        })
    return out


def _market():
    """盘面温度。fetch_spot.py 写的汇总，只读，不改判。"""
    s = _json("spot_sum.json", {}) or {}
    if not s:
        return {}
    return {
        "day": s.get("quote_day") or "",
        "n": _i(s.get("n")),
        "up": _i(s.get("up_n")),
        "down": _i(s.get("dn_n")),
        "zt": _i(s.get("zt_n")),
        "dt": _i(s.get("dt_n")),
        "med": round(_f(s.get("med_pct")), 2),
        "amt": round(_f(s.get("amt")) / 1e8, 0),
    }


def plan():
    """给界面的一份完整计划。缺文件就明说缺，不编。"""
    rows = _csv("trade_plan.csv")
    watch = _csv("watch_only.csv")
    qual = _csv("quality.csv")
    cfg = (_json("current_weights.json", {}) or {})
    conf = cfg.get("config") or {}

    today = last_trade_day()
    asof = (rows[0].get("date") if rows else "") or ""
    if not asof and qual:
        asof = ""

    tier_raw = 0.0
    tier_meta = None
    # 预测档写在 v20_pick 的日志里，没有单独落盘；这里从 picks_blend 反推不了。
    # 所以读 pred_tier.json（v20_pick 每次会写），没有就按中性处理并标注。
    tj = _json("pred_tier.json", {}) or {}
    if tj:
        tier_raw = _f(tj.get("pred_mean"))
        tier_meta = _tier(tier_raw)
        tier_meta["pred_mean"] = round(tier_raw, 4)
        tier_meta["source"] = "pred_tier.json"

    cap = _f(conf.get("capital"), 30000.0)
    invest = sum(_f(r.get("amount")) for r in rows)
    hold = _holdings()
    hold_mv = sum(x["mv"] for x in hold)
    exposure = hold_mv + invest
    cash = max(0.0, cap - exposure)

    out_rows = []
    for r in rows:
        px = _f(r.get("price_plan"))
        stop = _f(r.get("stop"))
        tgt = _f(r.get("target"))
        n = _i(r.get("shares"))
        out_rows.append({
            "code": str(r.get("code") or "").zfill(6),
            "name": r.get("name") or "",
            "engine": r.get("engine") or "",
            "price": round(px, 2),
            "shares": n,
            "amount": round(_f(r.get("amount")), 0),
            "stop": round(stop, 2),
            "target": round(tgt, 2),
            "hold": _i(r.get("hold_days"), 20),
            "score": _i(r.get("score")),
            "note": r.get("note") or "",
            # 赔率用金额说话：3 万本金的人关心的是亏多少块，不是亏几个点
            "risk_amt": round((stop - px) * n, 0) if stop and px else 0,
            "gain_amt": round((tgt - px) * n, 0) if tgt and px else 0,
            "stop_pct": round((stop / px - 1) * 100, 2) if px else 0,
            "target_pct": round((tgt / px - 1) * 100, 2) if px else 0,
        })

    w_rows = []
    for r in watch:
        w_rows.append({
            "code": str(r.get("code") or "").zfill(6),
            "name": r.get("name") or "",
            "engine": r.get("engine") or "",
            "price": round(_f(r.get("close")), 2),
            "score": _i(r.get("score")),
            "verdict": r.get("verdict") or "",
            "note": r.get("notes") or "",
        })

    pass_n = len([r for r in qual if _i(r.get("score")) >= 70])
    stale = bool(today) and bool(asof) and asof < today
    dg = _json("data_gate.json", {}) or {}

    return {
        "ok": True,
        "asof": asof,
        "today": today,
        "stale": stale,
        "stale_reason": ("计划的日期是 %s，最新交易日是 %s。这不是今天的单，别照着买。"
                         % (asof, today)) if stale else "",
        "tier": tier_meta,
        "budget": {
            "capital": round(cap, 0),
            "invest": round(invest, 0),
            "cash": round(cash, 0),
            "cash_pct": round(cash / cap * 100, 1) if cap else 0,
            "hold_mv": round(hold_mv, 0),
            "exposure": round(exposure, 0),
            "exposure_pct": round(exposure / cap * 100, 1) if cap else 0,
            "avail": round(max(0.0, cap - hold_mv), 0),
            "gc001": 1.45,
        },
        "hold": hold,
        "rows": out_rows,
        "watch": w_rows,
        "gate": {"total": len(qual), "passed": pass_n,
                 "rejected": max(0, len(qual) - pass_n)},
        # 这道闸在引擎那一侧，界面把它摆出来：计划是从全市场还是从半张牌桌选出来的，
        # 看的人有权知道。
        "data": {"asof": dg.get("asof") or "",
                 "rate": round(_f(dg.get("rate")) * 100, 1),
                 "active": _i(dg.get("active")),
                 "fresh": _i(dg.get("fresh")),
                 "ok": bool(dg.get("ok", True)),
                 "reason": dg.get("reason") or ""},
        # 盘面只作背景，不参与决策。但它能解释一件事：为什么同样的预测分，
        # 今天敢不敢下手完全不同——跌停八十家的日子和平盘的日子，不是同一种日子。
        "market": _market(),
        "pipeline": _pipeline(),
        "config": {
            "scheme": cfg.get("scheme") or "",
            "stop_pct": _f(conf.get("stop_pct"), -0.06) * 100,
            "target_pct": _f(conf.get("target_pct"), 0.12) * 100,
            "updated_at": cfg.get("updated_at") or "",
        },
    }


def markdown():
    """把今天的计划压成一页纸，方便贴到手机上看。"""
    d = plan()
    L = []
    L.append("# 步天 · %s 计划" % (d["asof"] or "—"))
    if d["stale"]:
        L.append("")
        L.append("> **这份计划已过期。** %s" % d["stale_reason"])
    L.append("")
    if d["tier"]:
        t = d["tier"]
        L.append("预测档 **%s**（top5 均分 %.4f），上限 %d 只、单只 %.0f 元。"
                 % (t["name"], t["pred_mean"], t["max_n"], t["per"]))
        L.append("")
    L.append("| 代码 | 名称 | 引擎 | 价格 | 股数 | 金额 | 止损 | 目标 | 质量分 |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for r in d["rows"]:
        L.append("| %s | %s | %s | %.2f | %d | %s | %.2f | %.2f | %d |"
                 % (r["code"], r["name"], r["engine"], r["price"], r["shares"],
                    format(int(r["amount"]), ","), r["stop"], r["target"], r["score"]))
    b = d["budget"]
    L.append("")
    if d["hold"]:
        L.append("旧仓 %s 元（%s）。" % (format(int(b["hold_mv"]), ","), "、".join(
            "%s %s %d股 成本%.2f 现价%.2f %+.0f元" % (h["code"], h["name"], h["shares"],
                                                   h["cost"], h["price"], h["pnl"])
            for h in d["hold"])))
        pdate = max([h["px_date"] for h in d["hold"] if h["px_date"]] or [""])
        if pdate and pdate != (d["asof"] or ""):
            L.append("（旧仓按 %s 收盘估值；行情补到一半时，市值只能算到补到的那天。）" % pdate)
        L.append("本次投入 %s 元，合计仓位 %s%%（%s 元），可用现金 %s 元。"
                 % (format(int(b["invest"]), ","), b["exposure_pct"],
                    format(int(b["exposure"]), ","), format(int(b["cash"]), ",")))
        if b["exposure_pct"] >= 60:
            L.append("")
            L.append("> **仓位 %s%%，偏重。** 旧仓不先了结，新单就没有腾挪余地："
                     "两只同时打到止损，亏损约本金的 13%%。" % b["exposure_pct"])
    else:
        L.append("合计投入 %s 元，留现金 %s 元（%s%%），闲置当日做 GC001。"
                 % (format(int(b["invest"]), ","), format(int(b["cash"]), ","), b["cash_pct"]))
    L.append("")
    L.append("执行：次日 9:35–9:45 限价挂单；较前收高开 >3% 跳过该只；未成交次日再挂。")
    m = d.get("market") or {}
    if m.get("n"):
        L.append("")
        L.append("盘面（%s）：%d 只，涨 %d 跌 %d，涨停 %d 跌停 %d，涨跌中位 %+.2f%%，成交 %s 亿。"
                 % (m["day"] or "—", m["n"], m["up"], m["down"], m["zt"], m["dt"],
                    m["med"], format(int(m["amt"]), ",")))
    L.append("")
    L.append("质量闸门：%d 只候选，%d 只过闸（≥70 分），%d 只回避。"
             % (d["gate"]["total"], d["gate"]["passed"], d["gate"]["rejected"]))
    if d["watch"]:
        L.append("")
        L.append("回避（不买）：" + "、".join(
            "%s %s（%d 分）" % (w["code"], w["name"], w["score"]) for w in d["watch"]))
    return "\n".join(L)


if __name__ == "__main__":
    print(markdown())
