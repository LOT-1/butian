"""步天 · 数据层。

只做一件事：把 quant_store 里的原始文件，整理成界面直接能用的一个 dict。
策略、回测、选股全在原来的 picks.py / quant_core 里跑，这里不重算任何模型，
只做口径转换和"当下该干什么"的推导——所以它永远不会和回测结果打架。

为什么单拆这一层：旧的 quant_desktop.py 把"读文件、算差值、画像素"混在一起，
改一个行高要看三处代码。数据先成形，界面才可能只关心排版。
"""
import csv
import io
import json
import os
import sys
import time

# 既支持 `python butian\app.py`（先把目录塞进 sys.path），
# 也支持 `from butian import store`（包方式导入时 sys.path 里没有 butian）。
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import paths

BASE = paths.resource_root()
STORE = paths.STORE


def _load_delist_bias():
    """退市口径三档：原口径 / 退市剩四成 / 退市归零，同一起点同一套参数。

    为什么单列这一项：这套因子偏好没人要的小票，其中一部分会退市。
    回测里 close 缺失会被 skipna 跳过，等于"这只票消失了但没亏钱"——
    收益因此虚高。把三种处理摆出来，才知道年化里有多少是这笔假账。
    """
    d = _json("delist_bias.json", {}) or {}
    if not d:
        return None
    base = (d.get("原口径(skipna)") or {}).get("annual")
    six = (d.get("退市跌六成") or {}).get("annual")
    zero = (d.get("退市归零") or {}).get("annual")
    if base is None:
        return None
    return {
        "base": round(float(base), 4),
        "six": round(float(six if six is not None else base), 4),
        "zero": round(float(zero if zero is not None else base), 4),
        "events": int((d.get("退市归零") or {}).get("gone") or 0),
        "mdd_zero": round(float((d.get("退市归零") or {}).get("mdd") or 0), 4),
    }


def _load_presets():
    """三档预设。读 quant_store/presets.json；没有就返回空，界面不显示那一栏。"""
    p = os.path.join(STORE, "presets.json")
    try:
        rows = json.load(open(p, encoding="utf-8"))
    except Exception:
        return []
    out = []
    for name, v in rows.items():
        try:
            out.append({
                "name": name,
                "top_n": int(v.get("top_n") or 0),
                "buffer_mult": int(v.get("buffer_mult") or 0),
                "mean": float(v.get("mean") or 0),
                "min": float(v.get("min") or 0),
                "max": float(v.get("max") or 0),
                "worst_mdd": float(v.get("worst_mdd") or 0),
                "test": float(v.get("test") or 0),
                "real_mean": float(v.get("real_mean") or 0),
                "real_mdd": float(v.get("real_mdd") or 0),
            })
        except (TypeError, ValueError):
            continue
    return out


_CODE_HIST = None


def code_hist(code):
    """这只票以前进过几次名单、每次之后 20 日涨跌。

    名单是给下单用的，光说"它排第一"没有分量——
    得说"它上次进榜是 2025-10，之后 20 日涨了 6.8%"，或者老实说这是第一次。
    """
    global _CODE_HIST
    if _CODE_HIST is None:
        p = os.path.join(STORE, "code_hist.json")
        try:
            _CODE_HIST = json.load(open(p, encoding="utf-8"))
        except Exception:
            _CODE_HIST = {}
    return (_CODE_HIST or {}).get((code or "").zfill(6)) or {}


def mx_peek(code, kind="notice"):
    """只读缓存：进页面就看，不花积分。"""
    import mx as _mx
    f = os.path.join(_mx.CACHE, "%s_%s.json" % (kind, (code or "").zfill(6)))
    try:
        d = json.load(open(f, encoding="utf-8"))
        return {"ok": True, "items": d.get("items") or [], "at": d.get("at") or ""}
    except Exception:
        return {"ok": True, "items": [], "at": ""}


def mx_fetch(code, kind="notice", name=""):
    """花钱的那一步：查妙想并缓存。只由按钮触发。"""
    import mx as _mx
    d = _mx.cached(kind, (code or "").zfill(6), name or "", force=True)
    return {"ok": True, "items": d.get("items") or [], "at": d.get("at") or ""}


def hit_rate():
    """名单兑现：每期选 6 只，后来 5/10/20 日涨还是跌。

    这是"准不准"唯一能测的地方。界面别只给回测年化——
    年化是 8 年的结果，用户真正关心的是"这期名单下周会怎样"。
    """
    p = os.path.join(STORE, "hit_rate.json")
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return {}


MONO = "mono"
MY_HOLD = "my_hold.json"


def _p(name):
    return os.path.join(STORE, name)


def _json(name, default=None):
    try:
        with io.open(_p(name), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _csv(name):
    rows = []
    try:
        with io.open(_p(name), encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                rows.append(r)
    except Exception:
        return []
    return rows


def _f(v, d=0.0):
    try:
        return float(v)
    except Exception:
        return d


def _i(v, d=0):
    try:
        return int(float(v))
    except Exception:
        return d


def _clean(v):
    """把 akshare 的 NaN / '-' / 空串统一成 None。

    界面里一个 NaN 会变成字符串"nan"，比缺数还难看；缺就是缺，让它空着。
    """
    if v is None:
        return None
    s = str(v).strip()
    if s in ("", "-", "nan", "None", "N/A"):
        return None
    try:
        x = float(s)
    except Exception:
        return None
    if x != x or x in (float("inf"), float("-inf")):
        return None
    return x


# ---------------------------------------------------------------- 模型成绩

def profile():
    """上卷要的全部数字：样本外成绩、四道闸门、因子权重、分年。"""
    w = _json("current_weights.json", {}) or {}
    oos = w.get("oos_performance", {}) or {}
    bench = w.get("benchmark", {}) or {}
    th = w.get("gate_thresholds", {}) or {}
    cfg = w.get("config", {}) or {}
    weights = w.get("weights", {}) or {}

    gates = []
    gates.append({
        "name": "夏普", "val": oos.get("sharpe"), "need": th.get("min_sharpe"),
        "fmt": "%.2f", "dir": "min",
        "pass": (oos.get("sharpe") or 0) >= (th.get("min_sharpe") or 0),
    })
    # 逐日口径优先：期末采样看不到期内挖的坑，闸门必须用真实路径
    dly = w.get("daily_basis", {}) or {}
    mdd_real = dly.get("max_drawdown") if dly.get("max_drawdown") is not None else oos.get("max_drawdown")
    gates.append({
        "name": "最大回撤", "val": mdd_real, "need": th.get("max_mdd"),
        "fmt": "%.1f%%", "dir": "max", "pct": True,
        "pass": abs(mdd_real or 0) <= abs(th.get("max_mdd") or 0),
    })
    gates.append({
        "name": "换手率", "val": w.get("avg_turnover"), "need": th.get("max_turnover"),
        "fmt": "%.3f", "dir": "max",
        "pass": (w.get("avg_turnover") or 0) <= (th.get("max_turnover") or 0),
    })
    gates.append({
        "name": "样本外期数", "val": oos.get("n_periods"), "need": th.get("min_oos_periods"),
        "fmt": "%d 期", "dir": "min",
        "pass": (oos.get("n_periods") or 0) >= (th.get("min_oos_periods") or 0),
    })

    return {
        "status": w.get("status") or "unknown",
        "gate_class": w.get("gate_class") or "—",
        "failures": w.get("gate_failures") or [],
        "created_at": w.get("created_at") or "",
        "annual": dly.get("annual_mean", dly.get("annual_return", oos.get("annual_return"))),
        # 2026-11-29：诚实预期作为独立字段附在成绩上，由前端在巨号旁标注，
        # 不改 annual 本身——它与五起点区间/基准是同一套回测口径，混用会自相矛盾。
        "annual_honest": (w.get("live_expectation") or {}).get("honest_expectation"),
        "annual_honest_note": (w.get("live_expectation") or {}).get("honest_basis", ""),
        "annual_min": dly.get("annual_min"),
        "annual_max": dly.get("annual_max"),
        "worst_mdd": dly.get("worst_start_mdd"),
        "total": oos.get("total_return"),
        "vol": oos.get("annual_vol"),
        "sharpe": dly.get("sharpe", oos.get("sharpe")),
        "mdd": (dly.get("max_drawdown") if dly.get("max_drawdown") is not None
                else oos.get("max_drawdown")),
        "mdd_periodic": oos.get("max_drawdown"),
        "calmar": oos.get("calmar"),
        "win": oos.get("win_rate"),
        "periods": oos.get("n_periods"),
        "turnover": w.get("avg_turnover"),
        "delist": _load_delist_bias(),
        "bench": {
            "annual": bench.get("annual_return"),
            "sharpe": bench.get("sharpe"),
            "mdd": bench.get("max_drawdown"),
            "win": bench.get("win_rate"),
            "n": bench.get("n_periods"),
        },
        "config": {
            "top_n": cfg.get("top_n"), "step": cfg.get("step"),
            "max_per_industry": cfg.get("max_per_industry"),
            "buffer": cfg.get("buffer_mult"),
            "max_replacements": cfg.get("max_replacements"),
            "capital": cfg.get("capital"),
        },
        "factors": w.get("factors") or [],
        "weights": weights,
        "gates": gates,
        "exposure": _exposure(),
    }


def _exposure():
    w = _json("current_weights.json", {}) or {}
    if w.get("exposure"):
        return float(w["exposure"])
    try:
        with io.open(paths.config_file(), encoding="utf-8") as f:
            c = json.load(f)
        return float((c.get("a_line") or {}).get("exposure") or 0.48)
    except Exception:
        return 0.48


# ---------------------------------------------------------------- 净值与分年

def equity():
    """净值：优先逐日口径，回退逐期口径。

    只用 oos_net.csv 的 135 个期末点会低估回撤——每 20 天标一次价，
    期内挖的坑看不见。同一套持仓按天标价，真实最大回撤是 −54.8%，
    期末采样只有 −39.9%。两个数差 15 个点，而仓位闸门是按回撤算的，
    所以必须用逐日的那个。
    """
    # 线上方案自己的净值优先。曲线和页面上的数字必须出自同一套策略，
    # 否则会出现"写着 12.3%、曲线画的却是另一套"这种事。
    rows = _csv("ext_daily_eq.csv")
    if not rows:
        rows = _csv("ext_nav.csv")
    if rows:
        pts = []
        for r in rows:
            v = _f(r.get("nav")) or _f(r.get("eq"))
            if v <= 0:
                continue
            pts.append({"d": (r.get("date") or "")[:10], "eq": v})
        keep = pts[::2]
        if pts and (len(pts) - 1) % 2 != 0:
            keep.append(pts[-1])
        years, yorder, prev = {}, [], {}
        for q in pts:
            y = q["d"][:4]
            if y not in yorder:
                yorder.append(y)
                prev[y] = None
            if prev[y] is not None:
                years[y] = years.get(y, 1.0) * (q["eq"] / prev[y])
            prev[y] = q["eq"]
        ylist = [{"y": y, "ret": years.get(y, 1.0) - 1} for y in yorder]

        peak, mdd = -1e9, 0.0
        for q in pts:
            peak = max(peak, q["eq"])
            mdd = min(mdd, q["eq"] / peak - 1)
        w = _json("current_weights.json", {}) or {}
        return {
            "points": keep,
            "years": ylist,
            "mdd": mdd,
            "n": len(pts),
            "start": pts[0]["d"] if pts else "",
            "end": pts[-1]["d"] if pts else "",
            "basis": "ext",
            "periods": int((w.get("oos_performance") or {}).get("n_periods") or len(pts)),
        }

    rows = _csv("daily_eq.csv")
    if rows:
        pts = []
        for r in rows:
            v = _f(r.get("eq"))
            if v <= 0:
                continue
            pts.append({"d": (r.get("date") or "")[:10], "eq": v})
        # 日频点太密，图上只留每 5 个点一个，最后一根必留
        keep = pts[::5]
        if pts and (len(pts) - 1) % 5 != 0:
            keep.append(pts[-1])
        # 年度收益由日净值反推，比逐期收益更接近真实到账
        years, yorder = {}, []
        prev = {}
        for q in pts:
            y = q["d"][:4]
            if y not in yorder:
                yorder.append(y)
                prev[y] = None
            if prev[y] is not None:
                years[y] = (years.get(y, 1.0) * (q["eq"] / prev[y]))
            prev[y] = q["eq"]
        ylist = [{"y": y, "ret": years.get(y, 1.0) - 1} for y in yorder]

        peak, mdd = -1e9, 0.0
        for q in pts:
            peak = max(peak, q["eq"])
            mdd = min(mdd, q["eq"] / peak - 1)
        return {
            "points": keep,
            "years": ylist,
            "mdd": mdd,
            "n": len(pts),
            "start": pts[0]["d"] if pts else "",
            "end": pts[-1]["d"] if pts else "",
            "basis": "daily",
            "periods": len(_csv("oos_net.csv")) or 0,
        }

    rows = _csv("oos_net.csv")
    pts, cum = [], 1.0
    yacc, yorder = {}, []
    for r in rows:
        v = _f(r.get("net"))
        cum *= (1 + v)
        d = (r.get("date") or "")[:10]
        pts.append({"d": d, "eq": cum})
        y = d[:4]
        if y not in yacc:
            yacc[y] = 1.0
            yorder.append(y)
        yacc[y] *= (1 + v)

    years = []
    for y in yorder:
        ret = yacc[y] - 1
        years.append({"y": y, "ret": ret})

    peak, dd, mdd = -1e9, 0.0, 0.0
    for q in pts:
        peak = max(peak, q["eq"])
        dd = min(dd, q["eq"] / peak - 1)
        mdd = min(mdd, dd)

    return {
        "points": pts,
        "years": years,
        "mdd": mdd,
        "n": len(pts),
        "start": pts[0]["d"] if pts else "",
        "end": pts[-1]["d"] if pts else "",
        "basis": "periodic",
    }


# ---------------------------------------------------------------- 今天的单

_IND = None


def _ind_map():
    """代码 → 行业。

    两份行业表口径不同：universe_all 是申万细分（"电力""综合Ⅱ""房地产开发"），
    industry_map 是旧的粗分类（"房地产""交运设备""采掘"）。以前 industry_map
    后写、整表覆盖前者，结果绿发电力被显示成房地产、特力A 被显示成交运设备——
    粗分类盖掉了准确的那份。现在反过来：以 universe_all 为准，industry_map 只
    在缺代码时补位。
    """
    global _IND
    if _IND is not None:
        return _IND
    m = {}
    for r in _csv("universe_all.csv"):
        c = (r.get("code") or "").strip().zfill(6)
        v = (r.get("industry") or "").strip()
        if c and v:
            m[c] = v
    for r in _csv("industry_map.csv"):
        c = (r.get("code") or "").strip().zfill(6)
        v = (r.get("industry") or "").strip()
        if c and v and c not in m:
            m[c] = v
    _IND = m
    return m


def _clean_name(s):
    """数据源的名字带全角空格和全角字母，直接上屏会像错字。"""
    return (s or "").replace(" ", "").replace("\u3000", "").replace("Ａ", "A").replace("ａ", "a")


def my_hold():
    """用户自己的账。存在这里，就不必回头改 csv。"""
    return _json(MY_HOLD, {}) or {}


def _hold_from_mine(rows):
    """从自己的账算出一份持仓，口径与原始 csv 完全一致。

    每股成本由用户填，总成本、市值、盈亏都在这里算，别处不再重算，
    免得同一个浮盈在两个页面显示成两个数。
    """
    names = _names()
    live = _live()
    imap = _ind_map()
    out = []
    for r in rows:
        code = (r.get("code") or "").strip().zfill(6)
        if not code:
            continue
        sh = _i(r.get("shares"))
        if sh <= 0:
            continue
        px = _f(r.get("cost"))                      # 每股成本
        now = live.get(code) or _f(r.get("now"))    # 现价优真实盘价
        cost = round(px * sh, 2)
        value = round(now * sh, 2)
        pnl = round(value - cost, 2)
        pct = round(pnl / cost * 100, 2) if cost > 0 else 0.0
        out.append({
            "code": code,
            "name": names.get(code) or _clean_name(r.get("name")) or code,
            "industry": imap.get(code) or "",
            "price": px, "now": now,
            "pct": round((now / px - 1) * 100, 2) if px > 0 else 0.0,
            "shares": sh, "cost": cost, "value": value,
            "pnl": pnl, "pnl_pct": pct,
            "src": "mine",
        })
    return out


def save_hold(rows):
    """保存用户自己的账。只写 my_hold.json，不动原始 csv。"""
    clean = []
    for r in rows or []:
        code = (r.get("code") or "").strip().zfill(6)
        if not code or not code.isdigit():
            continue
        sh = _i(r.get("shares"))
        if sh <= 0:
            continue
        clean.append({
            "code": code,
            "name": _clean_name(r.get("name")),
            "shares": sh,
            "cost": round(_f(r.get("cost")), 3),
        })
    if not clean:
        return {"ok": False, "error": "一只都没有，没保存"}
    payload = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "rows": clean}
    try:
        with io.open(_p(MY_HOLD), "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=1)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "n": len(clean), "ts": payload["ts"]}


def clear_hold():
    """退回原始 csv 那份持仓。"""
    try:
        os.remove(_p(MY_HOLD))
        return {"ok": True}
    except FileNotFoundError:
        return {"ok": True, "note": "本来就没有自己的账"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _last_trade_day():
    """上证指数最近一根日线是哪天。新浪这个接口稳，一个请求就够。

    为什么非要这个：周六点刷新，拿回来的是周五的收盘。底栏如果只写
    抓取时刻，就变成"行情 11-22"，而 11-22 根本不开盘。
    """
    try:
        import urllib.request
        u = ("https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
             "CN_MarketData.getKLineData?symbol=sh000001&scale=240&ma=no&datalen=3")
        req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0",
                                                  "Referer": "https://finance.sina.com.cn/"})
        d = json.loads(urllib.request.urlopen(req, timeout=8).read().decode("utf-8"))
        return (d[-1].get("day") or "")[:10]
    except Exception:
        return ""


EM_FS = "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23,m:0+t:81+s:2048"
EM_FIELDS = ("f12,f14,f2,f3,f4,f5,f6,f7,f8,f9,f10,f15,f16,f17,f18,f20,f21,f100,f124")
EM_MAP = {"f12": "code", "f14": "name", "f2": "close", "f3": "pct", "f4": "chg",
          "f5": "vol", "f6": "amt", "f7": "amp", "f8": "turn", "f9": "pe",
          "f10": "vr", "f15": "high", "f16": "low", "f17": "open", "f18": "pre",
          "f20": "mcap", "f21": "fcap", "f100": "industry", "f124": "t"}


def _em_spot():
    """东财 clist 分页抓全市场，和 fetch_spot.py 走同一条通道（约 2 秒 5500 只）。

    为什么不用 akshare：它的 stock_zh_a_spot_em 就是包这同一个接口，
    但多一层封装后就常被 Push2 的限流直接打回，实测两个入口全挂、2.6 秒空手而归。
    裸抓反而稳，重试和间隔都在自己手里。
    """
    try:
        import requests
    except Exception:
        return []
    head = {"User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                           "AppleWebKit/537.36 (KHTML, like Gecko) "
                           "Chrome/120.0 Safari/537.36"),
            "Referer": "https://quote.eastmoney.com/"}
    s = requests.Session()
    out, pn, total = [], 1, 0
    while pn <= 70:
        u = ("https://push2.eastmoney.com/api/qt/clist/get?pn=%d&pz=100&po=1&np=1"
             "&fltt=2&invt=2&fid=f3&fs=%s&fields=%s" % (pn, EM_FS, EM_FIELDS))
        d = None
        for k in range(3):
            try:
                d = json.loads(s.get(u, headers=head, timeout=8).text).get("data")
                if d:
                    break
            except Exception:
                time.sleep(0.4 * (k + 1))
        if not d:
            break
        diff = d.get("diff") or []
        total = int(d.get("total") or 0)
        for x in diff:
            row = {}
            for k, v in EM_MAP.items():
                row[v] = x.get(k)
            c = str(row.get("code") or "").zfill(6)
            if len(c) == 6:
                row["code"] = c
                out.append(row)
        if not diff or len(out) >= total:
            break
        pn += 1
        time.sleep(0.12)
    return out


_REFRESH_AT = [0.0]


def refresh_price():
    """一键拉真实行情，并把三件套一起写掉：parquet、stamp、汇总。

    这个函数原来只写 live_price.csv，而 _live() 和底栏早就改读 parquet 了——
    按了"刷新"，价格没动、底栏没变，按钮形同虚设。现在它真的会动。
    """
    # 东财全市场接口有频率上限：实测连抓四次，前三次成功，第四次起整段断连，
    # 连 fetch_spot.py 也拿不到。所以自己先掐住，六分钟内不再打第二遍。
    since = time.time() - _REFRESH_AT[0]
    if _REFRESH_AT[0] and since < 360:
        return {"ok": False, "throttle": True,
                "error": "刚抓过一次（%d 分钟前）。东财对全市场抓取有频率上限，"
                         "六分钟内再抓一定被挡，底栏数据还是那一次的结果。"
                         % int(since // 60)}

    src = "em"
    rows = _em_spot()
    if not rows:
        try:
            import akshare as ak
            df = None
            for fn in ("stock_zh_a_spot_em", "stock_zh_a_spot"):
                try:
                    df = getattr(ak, fn)()
                    break
                except Exception:
                    continue
            if df is not None and len(df):
                have = set(df.columns)
                if "代码" in have and "最新价" in have:
                    for _, r in df.iterrows():
                        c = str(r.get("代码") or "").strip().zfill(6)
                        if len(c) != 6:
                            continue
                        try:
                            p = float(r.get("最新价"))
                        except Exception:
                            continue
                        if p > 0:
                            rows.append({"code": c, "name": r.get("名称"),
                                         "close": p, "pct": r.get("涨跌幅"),
                                         "amt": r.get("成交额"), "industry": r.get("所属行业")})
        except Exception:
            pass
    if not rows:
        # 东财被封时换新浪。它只给价，估值列沿用上一份快照，并明确标成旧数。
        try:
            import pandas as pd
            spot = _sina_spot()
            old = {}
            try:
                o = pd.read_parquet(_p("spot_latest.parquet"))
                old = {str(r["code"]).zfill(6): dict(r) for _, r in o.iterrows()}
            except Exception:
                pass
            for code, v in (spot or {}).items():
                row = dict(old.get(code) or {})
                row["code"] = code
                row["name"] = v.get("name") or row.get("name") or ""
                row["close"] = v.get("price")
                row["pre"] = v.get("prev")
                row["open"] = v.get("open")
                row["high"] = v.get("high")
                row["low"] = v.get("low")
                row["amt"] = v.get("amount")
                row["pct"] = v.get("chg")
                rows.append(row)
            src = "sina"
        except Exception:
            pass
    if not rows:
        return {"ok": False, "error": "东财、新浪、akshare 三个行情源都没返回数据"}

    try:
        import pandas as pd
        d = pd.DataFrame(rows)
        for c in ("close", "pct", "chg", "vol", "amt", "amp", "turn", "pe", "pb",
                  "vr", "high", "low", "open", "pre", "mcap", "fcap"):
            if c in d.columns:
                d[c] = pd.to_numeric(d[c], errors="coerce")
        d.to_parquet(_p("spot_latest.parquet"), index=False)
        d[["code", "close", "name"]].rename(columns={"close": "price"}).to_csv(
            _p("live_price.csv"), index=False, encoding="utf-8-sig")
    except Exception as e:
        return {"ok": False, "error": "写快照失败：%s" % e}

    # 汇总字段与 fetch_spot.py 的 summarize 保持一致，两处不能各算一套。
    quote_day = ""
    try:
        if "t" in d.columns:
            dd = pd.to_datetime(d["t"], unit="s", errors="coerce")
            dd = dd[dd.dt.year > 2000]
            if len(dd):
                quote_day = dd.dt.strftime("%Y-%m-%d").mode().iloc[0]
        if not quote_day:
            quote_day = _last_trade_day()
        # 新浪兜底时不要重算涨跌停/强弱家数：它按 ±9.8% 一刀切，创业板科创板
        # 是 20% 涨跌幅，一刀切会把 -11% 的正常波动算成跌停。实测同一天 11-20，
        # 东财口径跌停 94 家，新浪口径 180 家 —— 差一倍。价格可以用它，汇总不行。
        if src == "sina":
            with io.open(_p("spot_stamp.txt"), "w", encoding="utf-8") as f:
                f.write("%s 收盘  ·  价格由新浪补（%s，%d 只）·  汇总沿用东财"
                        % ((quote_day[5:] if quote_day else "—"),
                           time.strftime("%H:%M"), len(d)))
            _REFRESH_AT[0] = time.time()
            return {"ok": True, "n": len(rows), "quote_day": quote_day, "src": "sina",
                    "stale_fund": True,
                    "note": "价格已更新，涨跌停家数没重算（口径不同，会差一倍）"}

        p = d["pct"].dropna()
        m = {"n": int(len(d)),
             "zt_n": int((p >= 9.8).sum()), "dt_n": int((p <= -9.8).sum()),
             "up_n": int((p > 0).sum()), "dn_n": int((p < 0).sum()),
             "up_ratio": round(float((p > 0).mean()), 4) if len(p) else 0.0,
             "amt": float(d["amt"].sum()) if "amt" in d else 0.0,
             "med_pct": round(float(p.median()), 2) if len(p) else 0.0,
             "mean_pct": round(float(p.mean()), 2) if len(p) else 0.0,
             "strong5": int((p >= 5).sum()), "weak5": int((p <= -5).sum()),
             "quote_day": quote_day}
        with io.open(_p("spot_sum.json"), "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False)
        stamp = (("%s 收盘  ·  抓取 %s  ·  %d 只" % (quote_day[5:], time.strftime("%m-%d %H:%M"), m["n"]))
                 if quote_day else ("%s  ·  %d 只" % (time.strftime("%m-%d %H:%M"), m["n"])))
        with io.open(_p("spot_stamp.txt"), "w", encoding="utf-8") as f:
            f.write(stamp)
    except Exception:
        pass

    _REFRESH_AT[0] = time.time()
    return {"ok": True, "n": len(rows), "quote_day": quote_day, "src": src,
            "stale_fund": src != "em"}


def explain(code):
    """单票的依据：四个因子各排在全池第几、各贡献了多少分。

    只给当期事实，不给预测——"它便宜"是事实，"它会涨"是赌。
    """
    import bisect
    code = (code or "").strip().zfill(6)
    rows = _cross()
    target = next((r for r in rows if r["code"] == code), None)
    if not target:
        return {"ok": False, "error": "这只不在当期池子里"}

    w = dict((_json("current_weights.json", {}) or {}).get("weights") or {})
    keys = [k for k in ("size_amt", "illiq", "vol20", "turn_chg", "ep", "bp",
                        "mom20", "rev5", "rsi14", "turn20", "amplitude")
            if abs(w.get(k, 0) or 0) > 1e-9]

    # 与 reselect 同一套预处理：行业内部标准化，再整体标准化
    for k in keys:
        _z_by_industry(rows, k)

    n = len(rows)
    parts = []
    for k in keys:
        vals = sorted(r.get(k, 0.0) for r in rows)
        pct = bisect.bisect_left(vals, target.get(k, 0.0)) / max(n, 1) * 100
        parts.append({
            "k": k,
            "w": round(w.get(k, 0), 4),
            "z": round(target.get(k + "_z", 0.0), 3),
            "pct": round(pct, 1),
            "contrib": round((w.get(k, 0) or 0) * target.get(k + "_z", 0.0), 3),
        })

    # 名录页表里那一列"分数"是排名分（0—1），跟四因子加权分不是同一个数。
    # 两处都摆出来，用户就不会拿两个对不上的数来问。
    rank_score, rank_no = None, None
    for t in _load_target():
        if t.get("code") == code:
            rank_score = round(float(t.get("score") or 0), 3)
            break
    order = sorted(rows, key=lambda r: -(sum(
        (w.get(k, 0) or 0) * r.get(k + "_z", 0.0) for k in keys)))
    for i, r in enumerate(order[:40], 1):
        if r["code"] == code:
            rank_no = i
            break

    return {
        "ok": True,
        "code": code,
        "name": _names().get(code, code),
        "industry": target.get("industry", ""),
        "price": round(target.get("price", 0), 2),
        "score": round(sum(p["contrib"] for p in parts), 3),
        "rank_score": rank_score,
        "rank_no": rank_no,
        "n_pool": n,
        "parts": parts,
        # 客观状态，不加判断
        "state": {
            "mom20": round(target.get("mom20", 0), 4),
            "rev5": round(target.get("rev5", 0), 4),
            "rsi14": round(target.get("rsi14", 0), 2),
            "turn20": round(target.get("turn20", 0), 4),
            "vol20": round(target.get("vol20", 0), 4),
        },
    }


def _load_hold():
    """实际持仓。先看用户自己记的账，没有才退回原始 csv。"""
    mine = (my_hold() or {}).get("rows")
    if mine:
        got = _hold_from_mine(mine)
        if got:
            return got
    imap = _ind_map()
    sp = _json("spot_push.json", {}) or {}
    pmap = {p.get("code"): p for p in (sp.get("picks") or [])}
    tmap = {t["code"]: t for t in _load_target()}
    out = []
    for r in _csv("spot_picks.csv"):
        price = _f(r.get("price"))
        now = _f(r.get("now"))
        sh = _i(r.get("shares"))
        code = (r.get("code") or "").strip()
        ind = imap.get(code) or (tmap.get(code) or {}).get("industry") or (pmap.get(code) or {}).get("industry") or ""
        out.append({
            "code": code,
            "name": _clean_name(r.get("name")),
            "industry": ind,
            "price": price,
            "now": now,
            "pct": _f(r.get("pct")),
            "shares": sh,
            "cost": _f(r.get("cost_amt")),
            "value": _f(r.get("now_amt")),
            "pnl": _f(r.get("pnl")),
            "pnl_pct": _f(r.get("pnl_pct")),
            "src": "csv",
        })
    return out


def _load_target():
    imap = _ind_map()
    out = []
    for r in _csv("picks.csv"):
        code = (r.get("code") or "").strip()
        out.append({
            "code": code,
            "name": _clean_name(r.get("name")),
            "score": _f(r.get("score")),
            "price": _f(r.get("price")),
            "shares": _i(r.get("shares")),
            "amount": _f(r.get("amount")),
            "industry": imap.get(code.zfill(6)) or r.get("industry") or "",
            "date": r.get("date") or "",
        })
    return out


def rebalance():
    """按股数增量算调仓单。

    这是旧界面最容易骗人的一处：只做"有/没有"差集，会把减仓整笔漏掉——
    保留的票要减股，却不出现在单子里，照做后总额会比目标高出一大截。
    所以这里对并集逐只算 d = 目标股数 - 现有股数，负数归卖出（减仓和清仓都在里面）。
    """
    hold = _load_hold()
    tgt = _load_target()
    hmap = {h["code"]: h for h in hold}
    tmap = {t["code"]: t for t in tgt}

    sells, buys = [], []
    for code in sorted(set(hmap) | set(tmap)):
        h, t = hmap.get(code), tmap.get(code)
        hs = h["shares"] if h else 0
        ts = t["shares"] if t else 0
        d = ts - hs
        if d == 0:
            continue
        ref = (t["price"] if t and t["price"] else (h["now"] or h["price"] if h else 0))
        row = {
            "code": code,
            "name": (t or h).get("name") or "",
            "industry": (t or h).get("industry") or "",
            "from": hs, "to": ts, "delta": d,
            "ref": ref, "amount": abs(d) * ref,
        }
        if d < 0:
            row["kind"] = "清仓" if ts == 0 else "减仓"
            sells.append(row)
        else:
            buys.append(row)

    hold_amt = sum(h["shares"] * (h["now"] or h["price"]) for h in hold)
    tgt_amt = sum(b["amount"] for b in buys) if False else sum(t["shares"] * t["price"] for t in tgt)
    sell_amt = sum(s["amount"] for s in sells)
    buy_amt = sum(b["amount"] for b in buys)

    return {
        "hold_value": hold_amt,
        "target_value": tgt_amt,
        "sells": sells, "buys": buys,
        "sell_amt": sell_amt, "buy_amt": buy_amt,
        "net": sell_amt - buy_amt,
        "hold_n": len(hold), "target_n": len(tgt),
    }


# ---------------------------------------------------------------- 时段

def phase():
    """一天切成九段，每段只给一句话。界面顶部的"现在该干什么"就来自这里。"""
    t = time.localtime()
    hh, mm = t.tm_hour, t.tm_min
    hm = hh * 100 + mm
    wd = t.tm_wday

    if wd >= 5:
        return {"key": "weekend", "name": "休市", "clock": "%02d:%02d" % (hh, mm),
                "cmd": "周末不开盘。数据照旧落盘，单子等周一早上再挂。",
                "sev": "calm"}
    if hm < 915:
        return {"key": "pre", "name": "盘前", "clock": "%02d:%02d" % (hh, mm),
                "cmd": "看下面这张单。9:15 集合竞价一开就能挂，先卖后买。", "sev": "act"}
    if hm < 930:
        return {"key": "auction", "name": "集合竞价", "clock": "%02d:%02d" % (hh, mm),
                "cmd": "现在挂限价单。先卖腾出钱，再买，别反过来。", "sev": "act"}
    if hm < 1130:
        return {"key": "am", "name": "盘中", "clock": "%02d:%02d" % (hh, mm),
                "cmd": "只做一件事：让挂好的单自己成交，别手动干预。", "sev": "hold"}
    if hm < 1300:
        return {"key": "noon", "name": "午休", "clock": "%02d:%02d" % (hh, mm),
                "cmd": "什么都不用做。挂了没成交的，13:00 再看。", "sev": "calm"}
    if hm < 1457:
        return {"key": "pm", "name": "盘中", "clock": "%02d:%02d" % (hh, mm),
                "cmd": "14:57 前把没成交的单撤掉重挂，别留到集合竞价。", "sev": "hold"}
    if hm < 1505:
        return {"key": "close", "name": "收盘", "clock": "%02d:%02d" % (hh, mm),
                "cmd": "收盘了。等 15:05 数据落定再点出候选，现在别动手。", "sev": "calm"}
    if hm < 2200:
        return {"key": "post", "name": "盘后", "clock": "%02d:%02d" % (hh, mm),
                "cmd": "点「出候选」，算出明天买什么。单子会写在这页。", "sev": "act"}
    return {"key": "late", "name": "深夜", "clock": "%02d:%02d" % (hh, mm),
            "cmd": "数据已经出好，明天照着挂就行。睡。", "sev": "calm"}


# ---------------------------------------------------------------- 实时行情

def spot():
    d = _json("spot_push.json", {}) or {}
    m = _json("live_fund_meta.json", {}) or {}
    # fetch_spot.py 每抓一次就写 spot_stamp.txt 和 spot_sum.json，而 spot_push.json
    # 是另一条流水线写的。只看 spot_push，抓了新数据之后底栏还挂着好几天前的时刻。
    ss = _json("spot_sum.json", {}) or {}
    stamp_txt = ""
    try:
        stamp_txt = io.open(_p("spot_stamp.txt"), encoding="utf-8").read().strip()
    except Exception:
        stamp_txt = ""
    return {
        "stamp": stamp_txt or d.get("stamp") or "",
        "snapshot": {
            "n": int(ss.get("n") or 0),
            "up": int(ss.get("up_n") or 0),
            "down": int(ss.get("dn_n") or 0),
            "zt": int(ss.get("zt_n") or 0),
            "dt": int(ss.get("dt_n") or 0),
            "med_pct": ss.get("med_pct"),
        } if ss else None,
        "panel_date": d.get("panel_date") or "",
        "n": d.get("n"), "up": d.get("n_up"), "down": d.get("n_down"),
        "avg_pct": d.get("avg_pct"),
        "note": d.get("note") or "",
        "locked": d.get("n_locked") or 0,
        "picks": d.get("picks") or [],
        "src": m.get("src") or "em",
        "val_stale": bool(m.get("val_stale")),
        "src_ts": m.get("ts") or "",
    }


# ---------------------------------------------------------------- 市场温度

def market():
    rows = _csv("market_temp.csv")
    if not rows:
        return {"now": None, "seq": []}
    k0 = list(rows[0].keys())
    dk = "date" if "date" in k0 else k0[0]
    vk = "temp" if "temp" in k0 else ("t" if "t" in k0 else k0[-1])
    seq = []
    for r in rows:
        seq.append({"d": r.get(dk, "")[:10], "v": _f(r.get(vk))})
    last = seq[-1] if seq else None
    prev = seq[-2] if len(seq) > 1 else None
    label, note = "中性", ""
    if last:
        v = last["v"]
        if v <= 25:
            label = "冰点"
            note = "情绪极低。历史上这种位置往后一年通常不差，但短期还能更低。"
        elif v <= 45:
            label = "偏冷"
            note = "人不多。适合按纪律进货，不适合追。"
        elif v <= 65:
            label = "中性"
            note = "没有方向性优势，照模型走。"
        elif v <= 80:
            label = "偏热"
            note = "赚钱效应出来了，也意味着接盘的人变多。"
        else:
            label = "过热"
            note = "别追。这时候买入的，多数是在给别人兑现。"
    seq90 = seq[-90:] if seq else []
    stats = {}
    if seq90:
        vals = [q["v"] for q in seq90]
        stats["ma5"] = sum(vals[-5:]) / min(5, len(vals))
        stats["ma20"] = sum(vals[-20:]) / min(20, len(vals))
        cur = vals[-1]
        below = sum(1 for v in vals if v <= cur) / len(vals)
        stats["rank"] = below
        stats["hi"] = max(vals)
        stats["lo"] = min(vals)
    return {"now": last, "prev": prev, "label": label, "note": note,
            "seq": seq90, "stats": stats}


# ---------------------------------------------------------------- 口径

def calibers():
    """同一套因子在不同池、不同因子数下的成绩。

    这张表是诚实的地方：好数字只在某种口径下成立，换口径就掉。
    优先读 model_compare.csv（含本次上线的修正结果与同期等权基准），
    没有则退回旧的 survivorship_compare.csv。
    """
    rows = _csv("model_compare.csv") or _csv("survivorship_compare.csv")
    out = []
    for r in rows:
        out.append({
            "tag": r.get("tag") or "",
            "annual": _f(r.get("annual")),
            "sharpe": _f(r.get("sharpe")),
            "mdd": _f(r.get("mdd")),
            "turnover": _f(r.get("turnover")),
            "gate": r.get("gate") or "",
        })
    return out


def ext_compare():
    """扩展池对照：200 只 vs 952 只 vs 六因子。

    这张表是本程序最该摆出来的东西——池子一扩，四因子从 14.9% 掉到 0.55%。
    好看的数字是池子挑出来的，不是因子给的。
    """
    rows = _csv("panel_ext_compare.csv")
    out = []
    # 第一行必须是原池：它是参照系，没有它这张表就没有对比意义
    w = _json("current_weights.json", {}) or {}
    oos = w.get("oos_performance", {}) or {}
    dly = w.get("daily_basis", {}) or {}
    # 写死：原池四因子是历史记录，不能跟着当前线上配置一起漂
    rows.insert(0, {
        "tag": "原池 200 只 · 四因子 · 满仓旧口径",
        "annual": 14.20, "sharpe": 0.73, "mdd": -46.8,
        "turnover": 0.114, "codes": 200,
    })
    # 先排一遍：按池子大小升序，同池子按回撤深浅升序。
    # 这样"期末 −24.2% / 逐日 −34.7%"会挨在一起，落差一眼能看见。
    rows.sort(key=lambda r: (_f(r.get("codes")) or 0, abs(_f(r.get("mdd")) or 0)))
    for r in rows:
        tag = (r.get("tag") or "").replace("\ufeff", "")
        out.append({
            "tag": tag,
            "annual": _f(r.get("annual")),
            "sharpe": _f(r.get("sharpe")),
            "mdd": _f(r.get("mdd")),
            "turnover": _f(r.get("turnover")),
            "codes": int(_f(r.get("codes")) or 0),
            "note": (r.get("note") or "").strip(),
            "calmar": abs(_f(r.get("annual")) / _f(r.get("mdd"))) if _f(r.get("mdd")) else 0,
        })
    return out


def ext_yearly():
    """逐年拆解：年化是不是靠几个大年撑起来的。"""
    rows = _csv("ext_yearly.csv")
    out = []
    for r in rows:
        try:
            out.append({
                "year": int(_f(r.get("year"))),
                "scheme": (r.get("scheme") or "").replace("\ufeff", ""),
                "ret": _f(r.get("ret")),
                "mdd": _f(r.get("mdd")),
            })
        except Exception:
            continue
    return out


def freq():
    """换仓频率对照：同一套因子，只改调仓间隔，看成本能把收益吃成什么样。
    每日调仓是这套东西最容易被提出的想法——毕竟数据每天都有。
    实测一遍才知道它不是"略差"，是把 12% 的毛收益吃成 −6%。
    """
    rows = _csv("freq_compare.csv")
    out = []
    for r in rows:
        st = int(_f(r.get("step"))) if r.get("step") else 0
        out.append({
            "step": st,
            "label": f"{st} 日" if st > 1 else "每日",
            "n": int(_f(r.get("n_rebalance"))),
            "annual": _f(r.get("annual_return")),
            "sharpe": _f(r.get("sharpe")),
            "mdd": _f(r.get("max_drawdown")),
            "cost": _f(r.get("annual_cost_pct")),
            "best": st == 20,
        })
    return out


# ---------------------------------------------------------------- 现场重算

_CROSS = None
_NAMES = None
_LIVE = None


def _live():
    """真实市价。面板 close 是后复权（金融街 76.99 对实盘 2.05），
    每只票复权系数不同，没法换算，只能另拉一份。"""
    global _LIVE
    if _LIVE is not None:
        return _LIVE
    m = {}
    # 先读最新快照。fetch_spot.py 写的是 spot_latest.parquet，而 live_price.csv
    # 是另一个脚本单独维护的，两者会脱节——刷新行情抓了新价、界面却还在用旧价。
    # 快照有更细的日期，就以它为准。
    try:
        pq = os.path.join(STORE, "spot_latest.parquet")
        if os.path.exists(pq):
            # 延迟导入：store 本身刻意不依赖 pandas，启动才快。
            # 只有真要读快照时才把 pandas 叫起来。
            import pandas as pd
            df = pd.read_parquet(pq, columns=["code", "close"])
            for c, p in zip(df["code"].astype(str).str.zfill(6), df["close"]):
                fp = _num(p)
                if c and fp > 0:
                    m[c] = fp
    except Exception:
        m = {}
    if not m:
        for r in _csv("live_price.csv"):
            c = (r.get("code") or "").strip().zfill(6)
            p = _num(r.get("price"))
            if c and p > 0:
                m[c] = p
    _LIVE = m
    return m


def _num(v, d=0.0):
    try:
        x = float(v)
        return x if x == x else d          # 滤掉 NaN
    except Exception:
        return d


def _cross():
    """当期截面。整池 × 1 天，纯 Python 读秒级，不必 pandas。

    行业强制走 _ind_map()（申万细分），不用面板里那份旧粗分类——
    否则"单行业上限"会在错的行业上生效，选出来的票和回测对不上。
    """
    global _CROSS
    if _CROSS is not None:
        return _CROSS
    imap = _ind_map()
    live = _live()
    rows = []
    for r in _csv("last_cross.csv"):
        if _i(r.get("can_buy"), 1) != 1:
            continue
        code = (r.get("code") or "").strip().zfill(6)
        adj = _num(r.get("close"))
        px = live.get(code) or adj
        if px <= 0:
            continue
        rows.append({
            "code": code,
            "price": px,
            "price_src": "live" if code in live else "adj",
            "industry": imap.get(code) or (r.get("industry") or "未分类").strip() or "未分类",
            "size_amt": _num(r.get("size_amt")),
            "illiq": _num(r.get("illiq")),
            "vol20": _num(r.get("vol20")),
            "turn_chg": _num(r.get("turn_chg")),
            "ep": _num(r.get("ep")),
            "bp": _num(r.get("bp")),
            "mom20": _num(r.get("mom20")),
            "rev5": _num(r.get("rev5")),
            "rsi14": _num(r.get("rsi14")),
            "turn20": _num(r.get("turn20")),
            "amplitude": _num(r.get("amplitude")),
        })
    _CROSS = rows
    return rows


def _names():
    global _NAMES
    if _NAMES is not None:
        return _NAMES
    m = {}
    for r in _csv("universe_all.csv"):
        c = (r.get("code") or "").strip().zfill(6)
        if c:
            m[c] = _clean_name(r.get("name"))
    _NAMES = m
    return m


def _median(xs):
    s = sorted(xs)
    n = len(s)
    if not n:
        return 0.0
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


def _winsor(xs, k=3.0):
    """MAD 去极值，与 quant_core.winsorize 同口径。"""
    med = _median(xs)
    mad = _median([abs(x - med) for x in xs]) * 1.4826
    if mad <= 0:
        return list(xs)
    lo, hi = med - k * mad, med + k * mad
    return [min(max(x, lo), hi) for x in xs]


def _z(xs):
    n = len(xs)
    if not n:
        return []
    mu = sum(xs) / n
    sd = (sum((x - mu) ** 2 for x in xs) / n) ** 0.5
    if sd <= 0:
        return [0.0] * n
    return [(x - mu) / sd for x in xs]


def _z_by_industry(rows, key):
    """行业内部先标准化再整体标准化——单日横截面上的轻量中性化。"""
    groups = {}
    for r in rows:
        groups.setdefault(r["industry"], []).append(r[key])
    for ind, vals in groups.items():
        zs = _z(_winsor(vals))
        for r, z in zip([r for r in rows if r["industry"] == ind], zs):
            r[key + "_z"] = z
    allz = [r.get(key + "_z", 0.0) for r in rows]
    for r, z in zip(rows, _z(allz)):
        r[key + "_z"] = z


def reselect(weights=None, top_n=10, max_per_industry=2, capital=50000, buffer_mult=7):
    """按用户拧过的权重，现场重选一次。

    这是"能调参"的核心：不读回测、不跑 75 秒，拿当期整池重算一遍，
    滑块一动就能看见组合怎么变。历史成绩另说（见 grid.json 的地形），
    这里只回答"你现在这套参数，今天会买哪十只"。

    带缓冲带——只按分数重排会把线上"有些旧票还没跌远、不该换"的行为抹掉，
    结果就是分值一调、十只全换，跟实盘完全对不上。所以先保留排名仍在
    top_n × buffer_mult 之内的旧持仓，再用新票填名额。
    """
    w = dict(weights or {})
    if not w:
        cw = _json("current_weights.json", {}) or {}
        w = dict(cw.get("weights") or {})
    keys = [k for k in ("size_amt", "illiq", "vol20", "turn_chg", "ep", "bp",
                        "mom20", "rev5", "rsi14", "turn20", "amplitude")
            if abs(w.get(k, 0) or 0) > 1e-9]
    if not keys:
        return {"ok": False, "error": "至少给一个因子非零权重"}

    rows = [dict(r) for r in _cross()]
    for k in keys:
        _z_by_industry(rows, k)

    for r in rows:
        r["score"] = sum((w.get(k, 0) or 0) * r.get(k + "_z", 0.0) for k in keys)

    rows.sort(key=lambda r: r["score"], reverse=True)
    rank = {r["code"]: i for i, r in enumerate(rows)}

    per = capital / max(top_n, 1)
    cap = max(1, int(max_per_industry))
    buf_line = top_n * max(1, int(buffer_mult))

    picked, used = [], {}
    picked_codes = set()

    def _take(r):
        picked.append(r)
        picked_codes.add(r["code"])
        used[r["industry"]] = used.get(r["industry"], 0) + 1

    # 一：旧持仓里排名还没掉太远的，先留下来
    # 必须按排名顺序留，不能按持仓顺序——否则排名第一的票会被行业名额
    # 先被同行业另一只旧票占掉，等于用"持仓先后"压过了"分数高低"。
    # 缓冲带的起点用"模型上一期自己选的名单"，不是用户实盘持仓。
    # 实盘持仓是个人账，可能混着很早以前买的票；拿它当起点，会让
    # 调参页重算出来的名单和"标的"页那六只完全对不上。
    base = _load_target() or _load_hold()
    for h in sorted(base, key=lambda x: rank.get(x["code"], 10 ** 9)):
        if len(picked) >= top_n:
            break
        c = h["code"]
        i = rank.get(c)
        if i is None or i >= buf_line:
            continue
        r = rows[i]
        if used.get(r["industry"], 0) >= cap:
            continue
        _take(r)

    # 二：余下名额按分数从高到低补，受行业上限与一手门槛约束
    skipped = []
    for r in rows:
        if len(picked) >= top_n:
            break
        if r["code"] in picked_codes:
            continue
        if r["price"] * 100 > per * 1.0001:
            if len(skipped) < 40:
                skipped.append({"code": r["code"], "name": _names().get(r["code"], r["code"]),
                                "price": round(r["price"], 2),
                                "hand_cost": round(r["price"] * 100, 0)})
            continue
        if used.get(r["industry"], 0) >= cap:
            continue
        _take(r)

    per = capital / max(len(picked), 1)
    names = _names()
    out = []
    for r in picked:
        lots = int(per / r["price"] // 100) * 100
        if lots < 100:
            lots = 100
        out.append({
            "code": r["code"],
            "name": names.get(r["code"]) or r["code"],
            "industry": r["industry"],
            "score": round(r["score"], 4),
            "price": round(r["price"], 2),
            "shares": lots,
            "amount": round(lots * r["price"], 2),
            "rank": rank[r["code"]] + 1,
            "price_src": r.get("price_src", "live"),
        })

    base_codes = {h["code"] for h in base}
    hold_codes = {h["code"] for h in _load_hold()}
    new = {t["code"] for t in out}
    out.sort(key=lambda t: t["rank"])
    return {
        "ok": True,
        "picks": out,
        "kept": sorted(new & base_codes),
        "entered": sorted(new - base_codes),
        "exit": sorted(base_codes - new),
        "dropped_vs_target": sorted(base_codes - new),
        "hold_codes": sorted(hold_codes),
        "total": round(sum(t["amount"] for t in out), 2),
        "n_pool": len(rows),
        "per": round(per, 0),
        "price_ceiling": round(capital / max(top_n, 1) / 100, 2),
        "skipped": skipped,
        "params": {"top_n": top_n, "max_per_industry": max_per_industry,
                   "capital": capital, "buffer_mult": buffer_mult, "weights": w},
    }


def grid():
    """参数地形：持仓数 × 缓冲带的 36 格历史成绩。

    优先读 grid6.json（六因子 · 701 只池 · 缓冲带扫 2/4/6/8/10/12）。
    grid.json 是四因子时代那次扫的结果，留着只作兜底。

    这张表的回撤列一律是期末采样，比逐日标价浅十到十二个点，
    所以界面格子里只印年化，回撤只放在 hover 里并注明"真实要更深"。
    """
    g = _json("grid6.json", {}) or _json("grid.json", {}) or {}
    return g


# ---------------------------------------------------------------- 汇总

def _trade_days():
    """本地 K 线里的交易日序列。随便找一只够长的票就有日历。"""
    kn = os.path.join(STORE, "kline")
    best = None
    try:
        for f in os.listdir(kn):
            if not f.endswith(".csv"):
                continue
            try:
                lines = io.open(os.path.join(kn, f), encoding="utf-8-sig").read().strip().split("\n")
                if len(lines) > 400:
                    seq = [x.split(",")[0] for x in lines[1:]]
                    best = seq
                    if seq and seq[-1] >= "2026-11":
                        return seq
            except Exception:
                continue
    except Exception:
        pass
    return best or []


def daily_plan(force=False):
    """今天该不该动手：有没有破位、离换仓几天。

    这件事原来交给 _daily_watch.py 手动跑——但没人会每天去跑一个脚本。
    打开软件就该看见结论，所以并进来：行情日变了才重算（重算要读六只的
    K 线，约三秒；行情日没变就直接给上次的结果）。
    """
    ss = _json("spot_sum.json", {}) or {}
    qd = ss.get("quote_day") or ""
    old = _json("daily_plan.json", {}) or {}
    if not force and old and qd and (old.get("quote_day") or "") == qd:
        return old

    pk = _csv("picks.csv")
    if not pk:
        return old or {}

    px = {}
    try:
        import pandas as pd
        d = pd.read_parquet(os.path.join(STORE, "spot_latest.parquet"))
        d["code"] = d["code"].astype(str).str.zfill(6)
        for _, r in d.iterrows():
            px[str(r["code"])] = float(r["close"])
    except Exception:
        pass

    days = _trade_days()
    start = str(pk[0].get("date") or "")[:10]
    held = len([x for x in days if x > start]) if days else 0

    rows, tin, tnow = [], 0.0, 0.0
    for r in pk:
        c = str(r.get("code") or "").zfill(6)
        try:
            buy = float(r.get("price"))
            n = int(float(r.get("shares") or 0))
        except Exception:
            continue
        close = px.get(c)
        if close is None:
            rows.append({"code": c, "name": r.get("name"), "act": "无行情", "price": None})
            continue
        fail = None
        try:
            fail = (report(c).get("buy") or {}).get("fail")
        except Exception:
            pass
        tin += buy * n
        tnow += close * n
        broken = fail is not None and close <= fail
        rows.append({
            "code": c, "name": r.get("name") or "", "buy": round(buy, 2),
            "price": round(close, 2), "pct": round((close / buy - 1) * 100, 2),
            "shares": n, "fail": round(fail, 2) if fail else None,
            "room": round((close / fail - 1) * 100, 2) if fail else None,
            "act": "止损离场" if broken else "持有", "broken": broken,
        })

    plan = {
        "at": time.strftime("%Y-%m-%d %H:%M"),
        "quote_day": qd, "start": start, "held_days": held,
        "left_days": max(0, 20 - held), "rebalance": held >= 20,
        "pool_med": ss.get("med_pct"), "pool_down_ratio": ss.get("up_ratio"),
        "dt_n": ss.get("dt_n"),
        "pnl_pct": round((tnow / tin - 1) * 100, 2) if tin else None,
        "pnl_amt": round(tnow - tin, 0) if tin else None,
        "stops": [x["code"] for x in rows if x.get("broken")],
        "rows": rows,
    }
    try:
        with io.open(os.path.join(STORE, "daily_plan.json"), "w", encoding="utf-8") as f:
            json.dump(plan, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    return plan


def plan():
    """界面读这一份。过期就在原地重算，不等外部脚本。"""
    return daily_plan()


def snapshot():
    return {
        "ok": True,
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "app": "步天",
        "profile": profile(),
        "equity": equity(),
        "rebalance": rebalance(),
        "hold": _load_hold(),
        "target": _load_target(),
        "phase": phase(),
        "spot": spot(),
        "plan": plan(),
        "market": market(),
        "calibers": calibers(),
        "freq": freq(),
        "ext": ext_compare(),
        "extYear": ext_yearly(),
        "grid": grid(),
        "presets": _load_presets(),
        "hit": hit_rate(),
        "weights": (_json("current_weights.json", {}) or {}).get("weights") or {},
        "config": (_json("current_weights.json", {}) or {}).get("config") or {},
    }


# ---------------------------------------------------------------- 研报用的外部数据
#
# 截面因子只回答"它排第几"。要写出一份能读的研报，还缺三样：
# 估值（贵不贵）、K 线位置（现在在哪儿）、行业同类（跟谁比）。
# 这三样都不预测，全是当期事实，所以可以放心写进研报。

FUND = "live_fund.csv"
KLDIR = "kline"


SINA_HEAD = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"),
    "Referer": "https://finance.sina.com.cn/",
}


def _sina_sym(code):
    if not code:
        return None
    if code[0] == "6":
        return "sh" + code
    if code[0] in ("0", "3"):
        return "sz" + code
    if code[0] == "8":
        return "bj" + code
    # ETF：沪市 5 开头（510/511/512/513/515/516/518/588），深市 159 开头。
    # 转债：沪市 11/13 开头，深市 12/18 开头。这两类不套用股票的 6/0/3 规则。
    if code[0] == "5":
        return "sh" + code
    if code[:3] == "159":
        return "sz" + code
    if code[:2] in ("11", "13"):
        return "sh" + code
    if code[:2] in ("12", "18"):
        return "sz" + code
    return None


def _sina_spot():
    """新浪全市场现价。东财 push2 断连时的备胎。

    它只给开高低收、成交额，没有市盈率、市净率、市值、量比、换手。
    所以兜底不是"重拉一份快照"，是"换掉价格类字段，估值沿用上一份文件"。
    调用方要照实标出来源，不能把旧估值当新数用。
    """
    import requests
    from concurrent.futures import ThreadPoolExecutor

    codes = [r["code"] for r in _csv("universe_all.csv") if r.get("code")]
    pairs = [(c, _sina_sym(c)) for c in codes]
    pairs = [p for p in pairs if p[1]]
    chunks = [pairs[i:i + 200] for i in range(0, len(pairs), 200)]

    def pull(chunk):
        url = "https://hq.sinajs.cn/list=" + ",".join(s[1] for s in chunk)
        for k in range(3):
            try:
                r = requests.get(url, headers=SINA_HEAD, timeout=8)
                r.encoding = "gbk"
                out = []
                for line in r.text.split(";"):
                    if "hq_str_" not in line or '="' not in line:
                        continue
                    f = line.split('="')[1].rstrip('"').split(",")
                    if len(f) < 10 or not f[0]:
                        continue
                    pre = float(f[2] or 0)
                    px = float(f[3] or 0)
                    if pre <= 0:
                        continue
                    if px <= 0:
                        px = pre
                    code = line.split("hq_str_")[1].split("=")[0][2:]
                    out.append({
                        "code": code, "name": f[0], "price": px, "prev": pre,
                        "open": float(f[1] or 0) or pre,
                        "high": float(f[4] or 0) or px,
                        "low": float(f[5] or 0) or px,
                        "amount": float(f[9] or 0),
                        "chg": (px - pre) / pre * 100.0,
                    })
                return out
            except Exception:
                time.sleep(0.4 * (k + 1))
        return []

    got = []
    try:
        with ThreadPoolExecutor(max_workers=4) as ex:
            for part in ex.map(pull, chunks):
                if part:
                    got.extend(part)
    except Exception:
        pass
    return {r["code"]: r for r in got}


def fund_refresh():
    """拉一次全市场估值快照，落 live_fund.csv。

    主源东财：一次拿齐最新价、量比、换手、市盈率、市净率、市值、60 日、年内。
    东财 push2 是 IP 级硬限流，短时间请求过多直接断连，恢复要五到四十分钟，
    而且越重试越久。单源一挂，整个软件当场瞎——这是最不能留的单点。
    所以加备胎：东财拿不到就换新浪，价格用新价，估值列沿用上一份文件，
    stale 标出来，界面照实写，不假装是新鲜的。
    """
    src = "em"
    stale = False
    d = None
    err = ""
    try:
        import akshare as ak
        d = ak.stock_zh_a_spot_em()
    except Exception as e:
        err = "%s: %s" % (type(e).__name__, str(e)[:140])
        d = None

    keep = [
        ("代码", "code"), ("名称", "name"), ("最新价", "price"), ("涨跌幅", "chg"),
        ("成交额", "amount"), ("振幅", "amplitude"), ("最高", "high"), ("最低", "low"),
        ("今开", "open"), ("昨收", "prev"), ("量比", "vol_ratio"), ("换手率", "turn"),
        ("市盈率-动态", "pe"), ("市净率", "pb"), ("总市值", "mcap"),
        ("流通市值", "float_mcap"), ("60日涨跌幅", "chg60"), ("年初至今涨跌幅", "chg_ytd"),
    ]
    out = []

    if d is not None and len(d):
        have = {c for c in d.columns}
        for _, r in d.iterrows():
            row = {}
            for cn, en in keep:
                if cn in have:
                    row[en] = r.get(cn)
            code = str(row.get("code") or "").strip().zfill(6)
            if not code or len(code) != 6:
                continue
            row["code"] = code
            out.append(row)
    else:
        src = "sina"
        stale = True
        spot = _sina_spot()
        old = {r["code"]: r for r in _csv(FUND) if r.get("code")}
        for code, s in spot.items():
            row = dict(old.get(code) or {})
            row["code"] = code
            row["name"] = s.get("name") or row.get("name") or ""
            for k in ("price", "chg", "amount", "high", "low", "open", "prev"):
                row[k] = s.get(k)
            out.append(row)

    if not out:
        return {"ok": False, "error": err or "两个源都没拿到", "src": src}

    tmp = _p(FUND + ".tmp")
    with io.open(tmp, "w", encoding="utf-8-sig", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=[en for _, en in keep], extrasaction="ignore")
        wr.writeheader()
        for row in out:
            wr.writerow(row)
    os.replace(tmp, _p(FUND))

    # 数据源要留痕。新浪兜底时价格是新的、估值是旧的，界面必须分开说，
    # 否则看到昨天的市盈率会当成今天的。
    meta = {"src": src, "val_stale": stale, "ts": time.strftime("%Y-%m-%d %H:%M"),
            "n": len(out), "note": err if stale else ""}
    try:
        with io.open(_p("live_fund_meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)
    except Exception:
        pass

    return {"ok": True, "n": len(out), "ts": meta["ts"],
            "src": src, "val_stale": stale, "note": err if stale else ""}


def fund_map():
    rows = _csv(FUND)
    return {r["code"]: r for r in rows if r.get("code")}


_KLINE_SYNC = None


def _sync_kline(code, path, last_date, cols):
    """把本地 K 线补到今天。

    原来的 kline() 只在文件不存在时才联网，于是缓存一旦建好就永远停在建好那天——
    价格是最新的、均线是上周的，研报里"20 日线在哪"就成了假话。
    这里只追加本地没有的日期，不动历史（历史是前复权的，新追加的不是，见下面的说明）。

    数据源用新浪：东财 push2his 对本机限流，腾讯 qfq 跑几十只就 501。
    新浪只有不复权价，近期若无除权，收盘价与前复权一致（已核对过 11-16：17.650 = 17.65）。
    """
    global _KLINE_SYNC
    import json as _json
    today = time.strftime("%Y-%m-%d")
    if _KLINE_SYNC is None:
        try:
            _KLINE_SYNC = _json.load(open(os.path.join(STORE, "kline_sync.json"), encoding="utf-8"))
        except Exception:
            _KLINE_SYNC = {}
    if _KLINE_SYNC.get(today, {}).get(code):
        return False
    pre = ""
    sym = _sina_sym(code)
    pre = sym[:2] if sym else ("sh" if code.startswith(("6", "9")) else "sz")
    try:
        import requests
        r = requests.get(
            "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
            "CN_MarketData.getKLineData",
            params={"symbol": pre + code, "scale": "240", "ma": "no", "datalen": "30"},
            headers={"User-Agent": "Mozilla/5.0", "Referer": "https://finance.sina.com.cn/"},
            timeout=4)
        if r.status_code != 200:
            return False
        rows = _json.loads(r.text)
    except Exception:
        return False
    if not rows:
        return False

    add = []
    for it in rows:
        d = it.get("day") or ""
        if not d or d <= last_date:
            continue
        o, hg, lw, c = float(it["open"]), float(it["high"]), float(it["low"]), float(it["close"])
        v = float(it.get("volume") or 0)
        add.append([d, "%.3f" % o, "%.3f" % c, "%.3f" % hg, "%.3f" % lw,
                    "%.0f" % v, "%.0f" % (v * (o + hg + lw + c) / 4)])
    if not add:
        return False
    try:
        # 末尾没换行就补一个，否则第一条会粘在上一行后面，整张表的列都错位
        try:
            with io.open(path, "rb") as rb:
                rb.seek(-1, os.SEEK_END)
                if rb.read(1) != b"\n":
                    with io.open(path, "a", encoding="utf-8") as w0:
                        w0.write("\n")
        except Exception:
            pass
        with io.open(path, "a", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            for x in add:
                w.writerow(x)
    except Exception:
        return False
    _KLINE_SYNC.setdefault(today, {})[code] = len(add)
    try:
        _json.dump(_KLINE_SYNC, open(os.path.join(STORE, "kline_sync.json"), "w", encoding="utf-8"))
    except Exception:
        pass
    return True


def _kline_sina_full(code, days=120):
    """一次抓全给本地还没文件的标的。

    股票那条路走 akshare 前复权；ETF 和可转债没有复权这回事，
    新浪给的不复权价就是真实成交价，直接落盘。
    """
    sym = _sina_sym(code)
    if not sym:
        return False
    try:
        import requests
        import json as _json
        r = requests.get(
            "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
            "CN_MarketData.getKLineData",
            params={"symbol": sym, "scale": "240", "ma": "no", "datalen": str(days)},
            headers={"User-Agent": "Mozilla/5.0", "Referer": "https://finance.sina.com.cn/"},
            timeout=8)
        rows = _json.loads(r.text) if r.status_code == 200 else None
    except Exception:
        return False
    if not rows:
        return False
    f = os.path.join(_p(KLDIR), code + ".csv")
    try:
        with io.open(f, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["日期", "开盘", "收盘", "最高", "最低", "成交量", "成交额"])
            for it in rows:
                d = (it.get("day") or "")[:10]
                if not d:
                    continue
                o, hg, lw, c = (float(it["open"]), float(it["high"]),
                                float(it["low"]), float(it["close"]))
                v = float(it.get("volume") or 0)
                w.writerow([d, "%.3f" % o, "%.3f" % c, "%.3f" % hg, "%.3f" % lw,
                            "%.0f" % v, "%.0f" % (v * (o + hg + lw + c) / 4)])
    except Exception:
        return False
    return True


def kline(code, days=120):
    """取一只票的日线（前复权），缓存 12 小时。

    研报里"现价离 60 日高点多远""20 日均线在哪"这些话，都必须有 K 线
    才说得出口；用因子反推是编，不是算。
    """
    code = (code or "").strip().zfill(6)
    d = _p(KLDIR)
    os.makedirs(d, exist_ok=True)
    f = os.path.join(d, code + ".csv")
    # 本地文件就是兜底。东财 push2his 长期对本机限流，
    # 按 mtime 判"过期"再联网，只会把一个本来能用的缓存换成一堆空白——
    # 研报页那句"距 60 日最高 Infinity%"就是这么来的。
    # 所以：有文件就用；只有文件不存在时才去联网试一次。
    fresh = os.path.exists(f) and os.path.getsize(f) > 200
    # 文件在也要看一眼最后日期：停了三天以上的，补一次再读。
    if fresh:
        try:
            last = ""
            with io.open(f, encoding="utf-8-sig") as fh:
                for line in fh:
                    if line.strip():
                        last = line.split(",")[0].strip()
            if last and last[:2] == "20":   # 日期形如 2026-11-13
                _d = time.mktime(time.strptime(last, "%Y-%m-%d"))
                if (time.time() - _d) / 86400 > 3:
                    _sync_kline(code, f, last, None)
        except Exception:
            pass
    if not fresh:
        # 本地没有文件：先按新浪整只抓（ETF / 转债只有这条路），
        # 抓不到再退回 akshare 的股票接口。
        if _kline_sina_full(code, days):
            try:
                with io.open(f, "rb") as rb:
                    pass
                fresh = os.path.getsize(f) > 200
            except Exception:
                pass
    if not fresh:
        try:
            import akshare as ak
            start = time.strftime("%Y%m%d", time.localtime(time.time() - days * 86400 * 1.6))
            # akshare 1.20.46 之后改名 hist_em，老名字还有别名，两个都试
            for fn in ("stock_zh_a_hist_em", "stock_zh_a_hist"):
                f_ = getattr(ak, fn, None)
                if not f_:
                    continue
                try:
                    kl = f_(symbol=code, period="daily", adjust="qfq", start_date=start)
                except Exception:
                    continue
                if kl is not None and len(kl):
                    kl.to_csv(f, index=False, encoding="utf-8-sig")
                    break
        except Exception:
            pass
    rows = []
    try:
        with io.open(f, encoding="utf-8-sig") as fh:
            for r in csv.DictReader(fh):
                rows.append(r)
    except Exception:
        return []
    return rows


def _kline_stats(code):
    rows = kline(code)
    if len(rows) < 25:
        return {}
    closes = [_f(r.get("收盘")) for r in rows]
    highs = [_f(r.get("最高")) for r in rows]
    lows = [_f(r.get("最低")) for r in rows]
    vols = [_f(r.get("成交量")) for r in rows]
    last = closes[-1]
    ma20 = sum(closes[-20:]) / 20
    ma60 = sum(closes[-60:]) / 60 if len(closes) >= 60 else sum(closes) / len(closes)
    hi60 = max(highs[-60:]) if len(highs) >= 60 else max(highs)
    lo60 = min(lows[-60:]) if len(lows) >= 60 else min(lows)
    v5 = sum(vols[-5:]) / 5
    v20 = sum(vols[-20:]) / 20
    # 真实波幅（ATR20）：买点区间要按它给，不能凭感觉画一条线
    trs = []
    for i in range(max(1, len(closes) - 20), len(closes)):
        trs.append(max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1])))
    atr = sum(trs) / len(trs) if trs else 0
    return {
        "last": last, "last_date": (rows[-1].get("日期") or "").strip() if rows else "",
        "ma20": ma20, "ma60": ma60,
        "hi60": hi60, "lo60": lo60,
        "dist_hi": (last / hi60 - 1) if hi60 else 0,
        "dist_lo": (last / lo60 - 1) if lo60 else 0,
        "atr": atr, "atr_pct": atr / last if last else 0,
        "vol_ratio_5_20": (v5 / v20) if v20 else 1.0,
        "ma20_gap": (last / ma20 - 1) if ma20 else 0,
        "bars": len(rows),
    }


def _industry(code):
    return (_ind_map().get(code) or "")


_EXTRA = {}


def _extra_row(code):
    """ETF 与可转债的当期事实。

    live_fund.csv 只有股票，这两类得从各自快照里找。名字拿不到就退回去
    显示代码，但绝不拿别的票的名字充数。
    """
    if not _EXTRA:
        try:
            import pandas as pd
            for tag in ("etf", "cb"):
                p = os.path.join(STORE, "%s_spot.parquet" % tag)
                if not os.path.exists(p):
                    continue
                d = pd.read_parquet(p)
                for _, r in d.iterrows():
                    c = str(r["code"])
                    _EXTRA[c[2:] if len(c) > 6 else c] = {
                        "name": r.get("name") or "", "price": float(r["close"]),
                        "pct": float(r["pct"]), "amount": float(r["amt"]),
                        "kind": tag,
                    }
        except Exception:
            pass
    return _EXTRA.get(code)


def report(code):
    """一份研报的全部原料。

    结构固定：结论 → 因子证据 → 估值 → 位置 → 行业 → 风险 → 买点 → 失效条件。
    每一栏都来自可算的数，没有一句是"预计"。
    池外的票也能出：只是没有因子分，改为"无因子证据"。
    """
    code = str(code or "").strip()
    if code.isdigit():
        code = code.zfill(6)
    base = explain(code)
    if not base.get("ok"):
        f0 = fund_map().get(code) or {}
        if not f0:
            x = _extra_row(code)
            if x:
                f0 = {"name": x["name"], "price": x["price"]}
        if not f0 and not _kline_stats(code):
            return {"ok": False, "error": "取不到这只的行情"}
        base = {"ok": True, "code": code, "name": f0.get("name") or "",
                "industry": ("ETF" if code[0] == "5" or code[:3] == "159"
                             else "可转债" if code[:2] in ("11", "12", "13", "18")
                             else _industry(code)), "price": f0.get("price"),
                "score": None, "parts": [], "state": {}, "rank_score": None,
                "n_pool": 0, "in_pool": False}
    base["in_pool"] = bool(base.get("parts"))

    f = fund_map().get(base["code"], {})
    ks = _kline_stats(base["code"])

    # 行业：同类有多少只、它排第几、行业在这期池子里什么水平
    rows = _cross()
    ind = base.get("industry") or ""
    peers = [r for r in rows if (r.get("industry") or "") == ind]
    ind_n = len(peers)
    ind_rank = None
    if peers:
        same = [r for r in peers]
        # 用与 explain 相同口径的加权分排序
        w = dict((_json("current_weights.json", {}) or {}).get("weights") or {})
        keys = [k for k in ("size_amt", "illiq", "vol20", "turn_chg") if abs(w.get(k, 0) or 0) > 1e-9]
        for k in keys:
            _z_by_industry(rows, k)
        score = lambda r: sum((w.get(k, 0) or 0) * r.get(k + "_z", 0.0) for k in keys)
        same.sort(key=lambda r: -score(r))
        for i, r in enumerate(same, 1):
            if r["code"] == base["code"]:
                ind_rank = i
                break

    pe = _clean(f.get("pe"))
    pb = _clean(f.get("pb"))
    mcap = _clean(f.get("mcap")) or 0
    turn = _clean(f.get("turn")) or 0
    chg60 = _clean(f.get("chg60")) or 0
    chg_ytd = _clean(f.get("chg_ytd")) or 0

    # 现价优先用最新快照。K 线是一天一批抓的，停更两天之后，
    # 买点区间、距 60 日高、均线缺口全都会停在那一天——而盘口早走远了。
    # 用旧价算出来的"买点 16.96—17.77"，实际价可能已经在里面或已经跌破。
    live_p = _live().get(base["code"]) or 0
    price = live_p or ks.get("last") or base.get("price") or 0
    atr_pct = ks.get("atr_pct") or 0
    # 依赖现价的那几个读数就地重算，别让 K 线的旧值跟着一起搬过来
    hi60 = ks.get("hi60") or 0
    lo60 = ks.get("lo60") or 0
    ma20 = ks.get("ma20") or 0
    dist_hi = (price / hi60 - 1) if hi60 else ks.get("dist_hi", 0)
    ma20_gap = (price / ma20 - 1) if ma20 else ks.get("ma20_gap", 0)
    stale = bool(live_p) and abs(live_p - (ks.get("last") or 0)) > 0

    # 长期停牌的票，K 线可能停在几年前。拿几年前的均线给今天的买点，
    # 跟编没有区别——这种票宁可说"给不出"，也别给一个看着像真的数字。
    age = 0
    if ks.get("last_date"):
        try:
            yy, mm, dd = [int(x) for x in ks["last_date"].split("-")]
            age = int(max(0, (time.time() - time.mktime((yy, mm, dd, 0, 0, 0, 0, 0, -1))) / 86400))
        except Exception:
            age = 0
    too_old = age > 20

    # 买点区间：现价到现价 - 1 个 ATR，再留半档给滑点
    buy_lo = price * (1 - atr_pct * 1.4) if (price and not too_old) else 0
    buy_hi = price * (1 + atr_pct * 0.25) if (price and not too_old) else 0
    # 失效价：跌破 20 日均线就是这套逻辑说错了，不是"再等等"。
    # 它必须低于买点下限，否则"在这儿买、跌破这儿跑"是一句空话。
    fail = ks.get("ma20", 0) * 0.97 if ks.get("ma20") else price * 0.92
    if buy_lo and fail >= buy_lo:
        fail = buy_lo * 0.985
    if fail >= price:
        fail = price * 0.93

    risks = []
    if too_old:
        risks.append("K 线停在 %s，%d 天没更新，这只票给不出买点" % (ks.get("last_date"), age))
    if atr_pct > 0.045:
        risks.append("日均波动 %.1f%%，一根大阴线就能把浮盈打光" % (atr_pct * 100))
    if turn > 12:
        risks.append("换手 %.1f%%，筹码换得太快，涨起来也留不住" % turn)
    if mcap and mcap < 3e9:
        risks.append("总市值 %d 亿，盘子小，出货时没有对手盘" % round(mcap / 1e8))
    if ks.get("dist_hi", 0) > 0.12:
        risks.append("距 60 日高点还有 %.0f%%，说明前面那波已经跌下来了" % (ks["dist_hi"] * 100))
    if not risks:
        risks.append("没有突出的单项风险，风险在这套因子里是分散的——十只一起跌才是真风险")

    return {
        "ok": True,
        "code": base["code"],
        "name": base["name"],
        "industry": ind,
        "price": round(price, 2),
        "score": base["score"],
        "rank_score": base.get("rank_score"),
        "parts": base["parts"],
        "state": base["state"],
        "hist": code_hist(base["code"]),
        "fund": {
            "pe": None if pe is None else round(pe, 1),
            "pb": None if pb is None else round(pb, 2),
            "mcap_yi": round(mcap / 1e8, 1) if mcap else None,
            "turn": None if not turn else round(turn, 2),
            "vol_ratio": (lambda v: None if v is None else round(v, 2))(_clean(f.get("vol_ratio"))),
            "chg60": round(chg60, 1),
            "chg_ytd": round(chg_ytd, 1),
        },
        "kline": {
            "ma20": round(ks.get("ma20", 0), 2),
            "ma60": round(ks.get("ma60", 0), 2),
            "hi60": round(ks.get("hi60", 0), 2),
            "lo60": round(ks.get("lo60", 0), 2),
            "dist_hi": round(dist_hi * 100, 1),
            "ma20_gap": round(ma20_gap * 100, 1),
            "last_date": ks.get("last_date") or "",
            "age": age,
            "too_old": too_old,
            "stale": stale,
            "atr_pct": round(atr_pct * 100, 1),
            "vol_5_20": round(ks.get("vol_ratio_5_20", 1), 2),
            "bars": ks.get("bars", 0),
        },
        "peer": {"n": ind_n, "rank": ind_rank},
        "buy": {"lo": round(buy_lo, 2), "hi": round(buy_hi, 2), "fail": round(fail, 2)},
        "risks": risks,
        "n_pool": base.get("n_pool"),
    }


_REPORTS_CACHE = {"key": None, "val": None}


def reports(n=10):
    """给名单里前 n 只各出一份。前端一页放十份，不用来回点。

    这里每只都要算一次横截面因子分，十只就是 1.9 秒。切页回来还要再算一遍，
    所以按「名单指纹 + 权重」缓存一层——名单没变就直接给上次的结果。
    """
    tgt = _load_target()[:n]
    key = (tuple(t["code"] for t in tgt),
           tuple(sorted((_json("current_weights.json", {}) or {}).get("weights", {}).items())))
    if _REPORTS_CACHE["key"] == key:
        return _REPORTS_CACHE["val"]
    out = []
    for t in tgt:
        try:
            r = report(t["code"])
            if r.get("ok"):
                out.append(r)
        except Exception:
            continue
    _REPORTS_CACHE["key"] = key
    _REPORTS_CACHE["val"] = out
    return out


# ---------------------------------------------------------------- 全市场筛选
#
# 模型只给十只，但"最佳标的"这句话本身就要求能往外看：
# 同样便宜、同样跌下来的票，全市场还有九百只。
# 这一层把 5,900 只的估值摊开让人自己筛，筛完点开就是研报。

SORTS = {
    "chg60": "60 日涨幅", "chg_ytd": "年初至今", "pe": "市盈率",
    "pb": "市净率", "mcap": "总市值", "turn": "换手率",
    "amount": "成交额", "price": "价格",
}


def _ind_map():
    d = {}
    for r in _csv("universe_all.csv"):
        c = (r.get("code") or "").strip()
        if c:
            d[c] = (r.get("industry") or "").strip()
    return d


def _screen_out(rows, sort, asc, limit, kind=""):
    """排序 + 截断。None 排在最后：ETF 没有市盈率，不能让它挤到负无穷。"""
    def key(r):
        v = r.get(sort)
        if v is None:
            return float("inf") if asc else float("-inf")
        return v
    rows.sort(key=key, reverse=not asc)
    return {"ok": True, "total": len(rows), "items": rows[:limit],
            "sorted": sort, "asc": asc, "kind": kind}


def _etf_cb_rows(kind):
    """ETF 与可转债的当期事实。估值字段一律留空，不编。

    它们没有市盈率市净率市值，29 倍市盈率这种数是编出来的，编一次就会
    被当成真的用。只有价格、涨跌幅、成交额、量能这几样是实打实的。
    """
    fn = "etf_spot.parquet" if kind == "etf" else "cb_spot.parquet"
    path = os.path.join(STORE, fn)
    if not os.path.exists(path):
        return []
    try:
        import pandas as pd
        d = pd.read_parquet(path)
    except Exception:
        return []
    out = []
    for _, r in d.iterrows():
        code = str(r["code"])
        out.append({
            "code": code[2:] if len(code) > 6 else code,
            "name": r["name"], "price": float(r["close"]),
            "chg": float(r["pct"]), "amount": float(r["amt"]),
            "turn": None, "pe": None, "pb": None, "mcap": None,
            "chg60": None, "chg_ytd": None,
            "industry": "ETF" if kind == "etf" else "转债",
            "kind": kind,
        })
    return out


def screen(p=None):
    """按估值/交易条件筛全市场。

    全用 live_fund.csv 已有的当期事实，不掺任何模型分数——
    筛出来的东西是"符合你条件的"，不是"模型推荐的"，两件事不能混。
    """
    p = p or {}
    limit = max(1, min(int(p.get("limit", 60) or 60), 300))
    sort = p.get("sort") if p.get("sort") in SORTS else "chg60"
    asc = bool(p.get("asc", False))

    def rng(key):
        a, b = _clean(p.get(key + "_min")), _clean(p.get(key + "_max"))
        return a, b

    pe_a, pe_b = rng("pe")
    pb_b = _clean(p.get("pb_max"))
    mc_a, mc_b = rng("mcap")
    turn_a = _clean(p.get("turn_min"))
    c60_a, c60_b = rng("chg60")
    px_a, px_b = _clean(p.get("price_min")), _clean(p.get("price_max"))
    only_loss = bool(p.get("loss"))

    kind = str(p.get("kind") or "stock")

    rows = []
    inds = _ind_map()
    if kind in ("etf", "cb", "both"):
        pool = []
        if kind in ("etf", "both"):
            pool += _etf_cb_rows("etf")
        if kind in ("cb", "both"):
            pool += _etf_cb_rows("cb")
        for r in pool:
            px = r.get("price")
            if px is None:
                continue
            if px_a and px < px_a:
                continue
            if px_b and px > px_b:
                continue
            amt = r.get("amount") or 0
            if p.get("amt_min") and amt < _clean(p.get("amt_min")) * 1e8:
                continue
            rows.append(r)
        return _screen_out(rows, sort, asc, limit, kind)
    for r in _csv(FUND):
        code = (r.get("code") or "").strip()
        if not code or not code.isdigit():
            continue
        px = _clean(r.get("price"))
        if px is None or px <= 0:
            # 盘前集合竞价时东财的"最新价"是空的，昨收还有——用昨收顶上，
            # 否则早上八点打开，全市场一只都筛不出来。
            px = _clean(r.get("prev"))
        if px is None or px <= 0:
            continue
        pe = _clean(r.get("pe"))
        pb = _clean(r.get("pb"))
        mc = _clean(r.get("mcap"))
        turn = _clean(r.get("turn"))
        c60 = _clean(r.get("chg60"))
        cytd = _clean(r.get("chg_ytd"))
        amt = _clean(r.get("amount"))

        # 亏损股：市盈率为负或缺失。想找它们就勾这一项，不想就默认排除。
        is_loss = pe is None or pe < 0
        if only_loss and not is_loss:
            continue
        if not only_loss and is_loss:
            continue

        # ST 与退市整理默认不露面：这套东西是给正常交易准备的，
        # 带上它们就等于把停牌、涨跌停、退市风险混进结果里。
        nm = (r.get("name") or "").strip()
        if not p.get("st") and ("ST" in nm or "退" in nm):
            continue

        if pe_a is not None and (pe is None or pe < pe_a):
            continue
        if pe_b is not None and (pe is None or pe > pe_b):
            continue
        if pb_b is not None and (pb is None or pb > pb_b):
            continue
        if mc_a is not None and (mc is None or mc / 1e8 < mc_a):
            continue
        if mc_b is not None and (mc is None or mc / 1e8 > mc_b):
            continue
        if turn_a is not None and (turn is None or turn < turn_a):
            continue
        if c60_a is not None and (c60 is None or c60 < c60_a):
            continue
        if c60_b is not None and (c60 is None or c60 > c60_b):
            continue
        if px_a is not None and px < px_a:
            continue
        if px_b is not None and px > px_b:
            continue

        rows.append({
            "code": code,
            "name": (r.get("name") or "").strip(),
            "industry": inds.get(code, ""),
            "price": round(px, 2),
            "pe": None if pe is None else round(pe, 1),
            "pb": None if pb is None else round(pb, 2),
            "mcap_yi": None if mc is None else round(mc / 1e8, 1),
            "turn": None if turn is None else round(turn, 2),
            "chg60": None if c60 is None else round(c60, 1),
            "chg_ytd": None if cytd is None else round(cytd, 1),
            "amount_yi": None if amt is None else round(amt / 1e8, 2),
            "loss": is_loss,
        })

    def key(r):
        v = r.get(sort)
        if v is None:
            return (1, 0)       # 缺数一律沉底
        return (0, v)

    rows.sort(key=key, reverse=not asc)
    return {"ok": True, "total": len(rows), "items": rows[:limit], "sorted": sort, "asc": asc}


# ---------------------------------------------------------------- 自选池
#
# 筛出来觉得可以的，先收着。收在一张 json 里，下次打开还在。

WATCH = "watch.json"


def watch_list():
    d = _json(WATCH, {"rows": []}) or {"rows": []}
    rows = d.get("rows") or []
    fund = fund_map()
    live = _live()
    out = []
    for x in rows:
        code = (x.get("code") or "").strip()
        f = fund.get(code, {})
        px = _clean(f.get("price"))
        if px is None:
            px = _clean(live.get(code))
        out.append({
            "code": code,
            "name": x.get("name") or (f.get("name") or ""),
            "price": None if px is None else round(px, 2),
            "pe": _clean(f.get("pe")),
            "pb": _clean(f.get("pb")),
            "mcap_yi": (lambda m: None if m is None else round(m / 1e8, 1))(_clean(f.get("mcap"))),
            "chg60": _clean(f.get("chg60")),
            "ts": x.get("ts"),
            "note": x.get("note") or "",
        })
    return {"ok": True, "items": out}


def watch_add(code, name="", note=""):
    code = (code or "").strip().zfill(6)
    if not code.isdigit():
        return {"ok": False, "error": "代码不对"}
    d = _json(WATCH, {"rows": []}) or {"rows": []}
    rows = [x for x in (d.get("rows") or []) if (x.get("code") or "").strip() != code]
    rows.insert(0, {
        "code": code, "name": name or "",
        "note": note or "", "ts": time.strftime("%Y-%m-%d %H:%M"),
    })
    d["rows"] = rows[:200]
    try:
        with io.open(_p(WATCH), "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "n": len(rows)}


def watch_del(code):
    code = (code or "").strip().zfill(6)
    d = _json(WATCH, {"rows": []}) or {"rows": []}
    d["rows"] = [x for x in (d.get("rows") or []) if (x.get("code") or "").strip() != code]
    try:
        with io.open(_p(WATCH), "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "n": len(d["rows"])}


# ---------------------------------------------------------------- 导出研报
#
# 研报能在界面上读，也能带走。写成 markdown，放 quant_store\out\，
# 文件名带日期，十只一次导出一份合集。

OUTDIR = os.path.join(STORE, "out")


def report_md(code):
    r = report(code)
    if not r.get("ok"):
        return {"ok": False, "error": r.get("error") or "取不到"}
    k, f = r["kline"], r["fund"]
    pct_s = lambda v: "—" if v is None else ("%+.1f%%" % v)
    lines = [
        "# %s（%s）· %s" % (r["name"], r["code"], r["industry"]),
        "",
        "现价 %.2f 元　排名分 %.3f　当期池 %d 只" % (r["price"], r["rank_score"] or 0, r["n_pool"]),
        "",
        "## 一 · 结论",
        "",
        "现价贴在近三个月下沿：距 60 日最高 %s，距 60 日最低 %+.1f%%。20 日线 %.2f，价格在它下面 %.1f%%。"
        % (pct_s(k["dist_hi"]), (r["price"] / k["lo60"] - 1) * 100 if k["lo60"] else 0,
           k["ma20"], abs(k["ma20_gap"])),
        "",
        "## 二 · 因子证据",
        "",
        "| 因子 | 权重 | 池内百分位 | 贡献 |",
        "| --- | --- | --- | --- |",
    ]
    FNZ = {"size_amt": "市值", "illiq": "流动性", "vol20": "波动", "turn_chg": "换手变化"}
    for p in r["parts"]:
        lines.append("| %s | %+.4f | 第 %.0f%% | %+.3f |"
                     % (FNZ.get(p["k"], p["k"]), p["w"], p["pct"], p["contrib"]))
    lines += [
        "",
        "## 三 · 估值",
        "",
        "| 指标 | 值 |",
        "| --- | --- |",
        "| 市盈率（动） | %s |" % ("亏损" if f["pe"] is None else "%.1f 倍" % f["pe"]),
        "| 市净率 | %s |" % ("—" if f["pb"] is None else "%.2f" % f["pb"]),
        "| 总市值 | %s |" % ("—" if f["mcap_yi"] is None else "%.1f 亿" % f["mcap_yi"]),
        "| 换手率 | %s |" % ("—" if f["turn"] is None else "%.2f%%" % f["turn"]),
        "| 量比 | %s |" % ("—" if f["vol_ratio"] is None else "%.2f" % f["vol_ratio"]),
        "| 60 日涨跌 | %s |" % pct_s(f["chg60"]),
        "| 年初至今 | %s |" % pct_s(f["chg_ytd"]),
        "",
        "## 四 · 位置",
        "",
        "| 档位 | 价格 | 距现价 |",
        "| --- | --- | --- |",
        "| 60 日最高 | %.2f | %s |" % (k["hi60"], pct_s(k["dist_hi"])),
        "| 20 日均线 | %.2f | %s |" % (k["ma20"], pct_s(k["ma20_gap"])),
        "| **现价** | **%.2f** | — |" % r["price"],
        "| 60 日均线 | %.2f | %s |" % (k["ma60"], pct_s((r["price"] / k["ma60"] - 1) * 100 if k["ma60"] else None)),
        "| 60 日最低 | %.2f | %s |" % (k["lo60"], pct_s((r["price"] / k["lo60"] - 1) * 100 if k["lo60"] else None)),
        "",
        "## 五 · 怎么下手",
        "",
        "买点区间 **%.2f — %.2f**，失效价 **%.2f**。按日均波动 %.1f%% 给出。" % (
            r["buy"]["lo"], r["buy"]["hi"], r["buy"]["fail"], k["atr_pct"]),
        "",
        "## 六 · 风险",
        "",
    ]
    for x in r["risks"]:
        lines.append("- " + x)
    lines += [
        "",
        "## 七 · 什么时候算这套逻辑错了",
        "",
        "价格跌破 %.2f、5 日量能放大到 20 日的 1.4 倍以上、同行业 %d 只一起跌——三条同时出现才算失效。"
        % (r["buy"]["fail"], r["peer"]["n"]),
        "",
        "> 排名分是横截面名次，不是涨幅预期。本文只整理当期事实，不含预测。",
        "",
        "生成于 " + time.strftime("%Y-%m-%d %H:%M"),
    ]
    txt = "\n".join(lines)

    d = _p(OUTDIR)
    os.makedirs(d, exist_ok=True)
    fn = os.path.join(d, "%s_%s_%s.md" % (time.strftime("%Y%m%d"), r["code"], r["name"]))
    try:
        with io.open(fn, "w", encoding="utf-8") as fh:
            fh.write(txt)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "path": fn, "text": txt}


def report_md_all():
    tgt = _load_target()
    parts = []
    for t in tgt:
        r = report(t["code"])
        if not r.get("ok"):
            continue
        rr = report_md(r["code"])
        if rr.get("ok"):
            parts.append(rr["text"])
    if not parts:
        return {"ok": False, "error": "没有可导出的研报"}
    d = _p(OUTDIR)
    os.makedirs(d, exist_ok=True)
    fn = os.path.join(d, "%s_十只研报合集.md" % time.strftime("%Y%m%d"))
    body = "\n\n---\n\n".join(parts)
    try:
        with io.open(fn, "w", encoding="utf-8") as fh:
            fh.write(body)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "path": fn, "n": len(parts)}


if __name__ == "__main__":
    import sys
    s = snapshot()
    print(json.dumps(s, ensure_ascii=False, indent=1, default=str))
