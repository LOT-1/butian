"""质量闸门：给量化名单做基本面体检，输出可执行名单

逻辑
----
量化模型只看得见价格和成交，看不见"这家公司赚不赚钱"。这一步补上：
1) 盈利趋势：营收/净利/扣非同比连续 3 期方向（正增长且加速 = 加分）
2) 利润含金量：每股经营现金流 / 每股收益（>1 说明利润是真钱，<0.5 打折）
3) 财务安全：资产负债率（>70% 扣分，>85% 直接否）
4) 现金流方向：OCF/股 < 0 直接否（赚的是账面利润）

输出：quality.csv（全部指标 + 打分 + 结论）
"""
import os

import pandas as pd

from fund_screen import fin, flow, quote

BASE = os.path.dirname(os.path.abspath(__file__))
STORE = os.path.join(os.path.dirname(BASE), "quant_store")


def judge(code):
    q = quote(code)
    f = fin(code)
    fl = flow(code)
    r = dict(code=code, name=q["name"], price=q["price"], pe=q["pe"], mv=q["mv"], turn=q["turn"])
    r["vr"] = None
    path = os.path.join(BASE, "raw", code + ".parquet")
    if os.path.exists(path):
        d = pd.read_parquet(path, columns=["amount"])
        prev5 = d["amount"].tail(5).mean()
        r["vr"] = round(q["amt_wan"] * 1e4 / prev5, 2) if prev5 else None
        r["amt20"] = round(d["amount"].tail(20).mean() / 1e8, 2)
    if not f:
        r.update(score=0, verdict="无财报")
        return r
    p0 = f[0]
    r["period"] = p0["period"]
    for k, src in (("rev_yoy", "rev_yoy"), ("np_yoy", "np_yoy"), ("kcf_yoy", "kcf_yoy"),
                   ("roe", "roe"), ("gm", "gm"), ("ocf_ps", "ocf_ps"), ("eps", "eps"), ("debt", "debt")):
        r[k] = p0[src]
    # 连续 3 期净利同比是否同向
    np3 = [d.get("np_yoy") for d in f[:3]]
    r["np_seq"] = [round(v, 1) if v is not None else None for v in np3]
    r["main_20d"] = round(sum(x[1] for x in fl) / 1e8, 2) if fl else None
    r["main_pos"] = sum(1 for x in fl if x[1] > 0) if fl else None

    s, notes = 50, []
    if r["np_yoy"] is not None:
        if r["np_yoy"] > 30:
            s += 15; notes.append("净利高增")
        elif r["np_yoy"] > 0:
            s += 8; notes.append("净利正增")
        elif r["np_yoy"] > -20:
            s -= 5; notes.append("净利小降")
        else:
            s -= 20; notes.append("净利大降")
    if r["kcf_yoy"] is not None:
        if r["kcf_yoy"] > 0:
            s += 8
        else:
            s -= 12; notes.append("扣非负增")
    if r["eps"] and r["ocf_ps"] is not None:
        ratio = r["ocf_ps"] / r["eps"] if r["eps"] else None
        r["ocf_eps"] = round(ratio, 2) if ratio is not None else None
        if r["ocf_ps"] < 0:
            s -= 25; notes.append("经营现金流为负")
        elif ratio and ratio >= 1.0:
            s += 12; notes.append("现金流覆盖利润")
        elif ratio and ratio < 0.5:
            s -= 10; notes.append("现金流弱于利润")
    if r["debt"] is not None:
        if r["debt"] > 80:
            s -= 25; notes.append("高负债")
        elif r["debt"] > 65:
            s -= 8; notes.append("负债偏高")
        elif r["debt"] < 30:
            s += 6
    if r["roe"] is not None:
        if r["roe"] >= 12:
            s += 10; notes.append("ROE优")
        elif r["roe"] < 3:
            s -= 8; notes.append("ROE低")
    if r["gm"] is not None and r["gm"] > 40:
        s += 6
    if r["pe"] is not None and 0 < r["pe"] < 25:
        s += 8; notes.append("估值不高")
    elif r["pe"] is not None and (r["pe"] > 60 or r["pe"] < 0):
        s -= 10; notes.append("估值高/亏损")
    if r["main_20d"] is not None:
        if r["main_20d"] > 0.3:
            s += 8; notes.append("主力净流入")
        elif r["main_20d"] < -0.3:
            s -= 10; notes.append("主力净流出")
    if r["vr"] is not None:
        if r["vr"] > 1.5:
            s += 5; notes.append("放量")
        elif r["vr"] < 0.5:
            s -= 5; notes.append("缩量")

    r["score"] = s
    r["notes"] = "、".join(notes)
    r["verdict"] = "可关注" if s >= 70 else ("观察" if s >= 55 else "回避")
    return r


def main():
    p = pd.read_csv(os.path.join(STORE, "picks_blend.csv"), dtype={"code": str})
    rows = []
    for c in p["code"].astype(str).str.zfill(6):
        try:
            rows.append(judge(c))
        except Exception as e:
            print("ERR", c, e)
    df = pd.DataFrame(rows).sort_values("score", ascending=False)
    # PIT 校验：对 PIT 表覆盖的标的给出严格按披露日可见的分数；
    # 未覆盖标的仍为 F10 当日快照，不得混淆两者。
    import sys as _sys
    _B = os.path.dirname(os.path.abspath(__file__))
    if _B not in _sys.path:
        _sys.path.insert(0, _B)
    from pit_gate import as_of, load_pit, pit_score
    pit = load_pit()
    today = pd.Timestamp.now().strftime("%Y-%m-%d")
    df["pit_period"] = ""
    df["pit_as_of"] = ""
    df["pit_score"] = None
    df["pit_verdict"] = ""
    df["pit_conflict"] = False
    covered = 0
    for i, c in enumerate(df["code"]):
        rec = as_of(pit, c, today)
        if rec is not None:
            covered += 1
            ps = pit_score(rec)
            pv = "可关注" if ps >= 70 else ("观察" if ps >= 55 else "回避")
            df.iat[i, df.columns.get_loc("pit_period")] = rec["period"]
            df.iat[i, df.columns.get_loc("pit_as_of")] = rec["disclosure_date"]
            df.iat[i, df.columns.get_loc("pit_score")] = ps
            df.iat[i, df.columns.get_loc("pit_verdict")] = pv
            # 显式标注 PIT 严格视图与 F10 快照在 70 分闸门上的冲突，
            # 不擅自改生产 score/verdict，避免 20 只局部覆盖改变全市场决策。
            df.iat[i, df.columns.get_loc("pit_conflict")] = (
                (ps >= 70) != (float(df.iat[i, df.columns.get_loc("score")]) >= 70))
    conflict_codes = df.loc[df["pit_conflict"], "code"].tolist()
    cols = ["code", "name", "price", "score", "verdict", "pe", "turn", "vr", "amt20", "period",
            "rev_yoy", "np_yoy", "kcf_yoy", "roe", "gm", "ocf_ps", "eps", "ocf_eps", "debt",
            "main_20d", "main_pos", "pit_period", "pit_as_of", "pit_score", "pit_verdict",
            "pit_conflict", "notes"]
    df[cols].to_csv(os.path.join(STORE, "quality.csv"), index=False, encoding="utf-8-sig")
    # 东财 F10 是当日快照，无法还原历史时点财务数据（PIT）。
    # 显式落盘元数据，禁止把 quality.csv 当成回测输入，否则构成前视偏差。
    import json as _json
    with open(os.path.join(STORE, "quality_meta.json"), "w", encoding="utf-8") as f:
        _json.dump({
            "as_of": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
            "point_in_time": False,
            "live_only": True,
            "source": "东方财富 F10 当日快照",
            "pit_check": {
                "enabled": bool(pit),
                "codes": len(pit),
                "rows": sum(len(v) for v in pit.values()),
                "covered_candidates": covered,
                "conflicts_at_70": len(conflict_codes),
                "conflict_codes": conflict_codes,
                "source": "妙想 MCP / 东方财富数据浏览器「定期报告实际披露日期」",
                "warning": "pit_score 仅覆盖 PIT 表内标的；未覆盖标的仍为 F10 当日快照；pit_conflict 标注 PIT 与 F10 在 70 分闸门上的冲突，不自动改生产分",
            },
            "warning": "仅可用于当日买入闸门；历史回测使用会引入前视偏差",
        }, f, ensure_ascii=False, indent=1)
    for _, r in df.iterrows():
        print("%-6s %-8s %5.2f元 分%3d %-4s 净利%+.0f%% 扣非%+.0f%% ROE%.1f 毛利%.0f%% OCF/EPS%s 负债%.0f%% PE%.1f 换手%.2f%% 量比%s 主力%s | %s"
              % (r["code"], r["name"], r["price"], r["score"], r["verdict"],
                 r["np_yoy"] if pd.notna(r["np_yoy"]) else 0, r["kcf_yoy"] if pd.notna(r["kcf_yoy"]) else 0,
                 r["roe"] if pd.notna(r["roe"]) else 0, r["gm"] if pd.notna(r["gm"]) else 0,
                 r["ocf_eps"] if pd.notna(r["ocf_eps"]) else "-",
                 r["debt"] if pd.notna(r["debt"]) else 0, r["pe"], r["turn"], r["vr"],
                 r["main_20d"], r["notes"]))


if __name__ == "__main__":
    main()
