"""基本面 + 资金面体检：盈利趋势、现金流、主力动向、量比换手"""
import json
import os
import sys

import pandas as pd
import requests

BASE = os.path.dirname(os.path.abspath(__file__))
UA = {"User-Agent": "Mozilla/5.0"}


def fin(code):
    mk = "SZ" if code[0] in "01" or code[:3] in ("300", "301") else ("SH" if code[0] in "56" else "BJ")
    u = "https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/ZYZBAjaxNew?type=0&code=%s%s" % (mk, code)
    try:
        d = requests.get(u, timeout=12, headers=UA).json().get("data") or []
    except Exception:
        return None
    if not d:
        return None
    rows = []
    for r in d[:8]:
        try:
            rows.append(dict(
                period=r.get("REPORT_DATE_NAME"),
                rev=r.get("TOTALOPERATEREVE") or 0,
                rev_yoy=r.get("TOTALOPERATEREVETZ"),
                np=r.get("PARENTNETPROFIT") or 0,
                np_yoy=r.get("PARENTNETPROFITTZ"),
                kcf=r.get("KCFJCXSYJLR") or 0,
                kcf_yoy=r.get("KCFJCXSYJLRTZ"),
                roe=r.get("ROEJQ"),
                gm=(r.get("MLR") or 0) / r["TOTALOPERATEREVE"] * 100 if r.get("TOTALOPERATEREVE") else None,
                ocf_ps=r.get("MGJYXJJE"),
                eps=r.get("EPSJB"),
                debt=r.get("ZCFZL"),
            ))
        except Exception:
            continue
    return rows


def flow(code):
    secid = ("1." if code[0] in "56" else "0.") + code
    u = ("https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get?lmt=0&klt=101&secid=%s"
         "&fields1=f1,f2,f3,f7&fields2=f51,f52,f53,f54,f55,f56,f57"
         "&ut=b2884a393a59ad64002292a3e90d46a5" % secid)
    try:
        k = requests.get(u, timeout=12, headers=UA).json()["data"]["klines"]
    except Exception:
        return None
    rows = []
    for s in k[-22:]:
        p = s.split(",")
        rows.append((p[0], float(p[1])))
    return rows


def quote(code):
    pre = "sh" if code[0] in "56" else ("bj" if code[0] in "489" else "sz")
    last = None
    for _ in range(3):
        try:
            t = requests.get("https://qt.gtimg.cn/q=%s%s" % (pre, code), timeout=15, headers=UA).text
            f = t.split("=")[1].strip().strip('"').split("~")
            return dict(name=f[1], price=float(f[3]), vol=float(f[6]), amt_wan=float(f[37] or 0),
                        turn=float(f[38] or 0), pe=float(f[39] or 0), mv=float(f[45] or 0))
        except Exception as e:
            last = e
    raise last


def screen(code):
    q = quote(code)
    f = fin(code)
    fl = flow(code)
    out = {"code": code, "name": q["name"]}
    if f:
        p0 = f[0]
        out["period"] = p0["period"]
        out["rev"] = p0["rev"] / 1e8
        out["rev_yoy"] = p0["rev_yoy"]
        out["np_yoy"] = p0["np_yoy"]
        out["kcf_yoy"] = p0["kcf_yoy"]
        out["roe"] = p0["roe"]
        out["gm"] = p0["gm"]
        out["ocf_ps"] = p0["ocf_ps"]
        out["eps"] = p0["eps"]
        out["debt"] = p0["debt"]
        seq = [(r["period"], r["rev_yoy"], r["np_yoy"], r["kcf_yoy"]) for r in f[:5]]
        out["seq"] = seq
    if fl:
        s = sum(x[1] for x in fl)
        out["main_20d"] = s / 1e8
        out["main_pos"] = sum(1 for x in fl if x[1] > 0)
    out["price"] = q["price"]
    out["turn"] = q["turn"]
    out["pe"] = q["pe"]
    out["mv"] = q["mv"]
    # 量比：今日成交额 / 前 5 日日均成交额（用金额比，避开成交量单位不一致）
    path = os.path.join(BASE, "raw", code + ".parquet")
    if os.path.exists(path):
        d = pd.read_parquet(path, columns=["date", "amount"])
        prev5 = d["amount"].tail(5).mean()
        today = q["amt_wan"] * 1e4
        out["vr"] = round(today / prev5, 2) if prev5 else None
        out["amt20"] = round(d["amount"].tail(20).mean() / 1e8, 2)
    return out


if __name__ == "__main__":
    codes = sys.argv[1:] or ["002886"]
    res = []
    for c in codes:
        try:
            res.append(screen(c))
        except Exception as e:
            print("ERR", c, e)
    print(json.dumps(res, ensure_ascii=False, indent=1))
