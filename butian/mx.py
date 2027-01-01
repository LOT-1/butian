"""妙想 MCP 的本地封装：查公告、查研报观点，清洗成能读的几句话。

为什么要包一层：
1. 原始返回是一整段 HTML 塞在 JSON 里，一条公告几千字，五条就五万字。
   界面上不可能塞这个，必须只留标题、日期、一句摘要、链接。
2. 每次调用要花积分，所以结果缓存到 quant_store/mx_cache/。
   同一只票同一天只查一次；要新的就删缓存。

积分原则：只在用户点按钮时才调，启动和翻页都不调。
"""

import io
import json
import os
import re
import time

import requests

URL = "https://mxapi.eastmoney.com/mxds/mcp"

# Key 不再写死。妙想按积分计费，仓库里放一个能用的 key，等于把钱包挂在门口。
# 用之前自己申请一个，设进环境变量：
#   Windows:  set EM_API_KEY=em_xxx
#   macOS:    export EM_API_KEY=em_xxx
KEY = os.environ.get("EM_API_KEY", "")
BASE = {
    "em_api_key": KEY,
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
}

try:
    import paths
    STORE = paths.STORE          # 打包后数据根在 exe 同级 store/ 或 LOCALAPPDATA
except Exception:
    STORE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "quant_store")
CACHE = os.path.join(STORE, "mx_cache")


def _parse(r):
    txt = (r.text or "").strip()
    if not txt:
        return None
    if txt.startswith("event:") or txt.startswith("data:"):
        for line in txt.split("\n"):
            if line.startswith("data:"):
                try:
                    return json.loads(line[5:].strip())
                except Exception:
                    pass
        return None
    try:
        return r.json()
    except Exception:
        return None


def call(tool, query, timeout=90):
    if not KEY:
        return None
    s = requests.Session()
    r = s.post(URL, headers=BASE, timeout=20, json={
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                   "clientInfo": {"name": "butian", "version": "0.1"}}})
    sid = r.headers.get("mcp-session-id")
    hdr = dict(BASE)
    if sid:
        hdr["mcp-session-id"] = sid
    try:
        s.post(URL, headers=hdr, timeout=10,
               json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    except Exception:
        pass
    r2 = s.post(URL, headers=hdr, timeout=timeout, json={
        "jsonrpc": "2.0", "id": 2, "method": "tools/call",
        "params": {"name": tool, "arguments": {"query": query}}})
    d = _parse(r2)
    if not d or "error" in d:
        return None
    content = (d.get("result") or {}).get("content") or []
    txt = "\n".join(c.get("text") or "" for c in content if c.get("type") == "text")
    if not txt:
        return None
    try:
        return json.loads(txt)
    except Exception:
        return None


TAG = re.compile(r"<[^>]+>")
WS = re.compile(r"[ \t\r\f\v]+")


def clean(s, n=110):
    """去 HTML、压缩空白、截断。公告正文里全是 table 和 &nbsp;。"""
    s = (s or "").replace("&nbsp;", " ").replace("&amp;", "&")
    s = TAG.sub(" ", s)
    s = re.sub(r"\n+", " ", s)
    s = WS.sub(" ", s).strip()
    return s[:n] + ("…" if len(s) > n else "")


BOILER = re.compile(
    r"((证券代码|证券简称|公告编号)[：:]\s*[^\s]*\s*)+"
    r"|(本公司|董事会)[^。]{0,110}(虚假记载|重大遗漏|法律责任)[^。]{0,20}。\s*")

# 标题里的正负面词。把文本变成能看得懂的标签，比让人读完全文强。
GOOD = ("回购", "增持", "中标", "订单", "业绩预增", "股权激励", "分红", "分红派息")
BAD = ("减持", "问询", "处罚", "立案", "终止", "亏损", "预减", "下修",
       "质押", "冻结", "诉讼", "退市", "停牌", "更正", "非标")


def flag(title):
    t = title or ""
    g = [w for w in GOOD if w in t]
    b = [w for w in BAD if w in t]
    if b:
        return ("bad", b[0])
    if g:
        return ("good", g[0])
    return ("", "")


def strip_dup(body, title):
    """摘要开头往往重复"公司全名 + 文件名"，标题里已经说了，删掉。
    公告正文第一句几乎都是这个结构，不删的话每条摘要都像复读。"""
    body = (body or "").lstrip(" ·●•")
    for _ in range(2):
        m = re.match(r"[^\s]{2,26}(?:股份有限公司|有限公司|集团|控股)\s*", body)
        if not m:
            break
        body = body[m.end():].lstrip()
    t = re.sub(r"^[^\s:：]{2,10}[:：]", "", title or "").strip()
    if t and len(t) >= 8 and t[:10] in body[:70]:
        k = body.find(t[:10])
        body = (body[:k] + body[k + len(t):]).strip()
    return body


def _rows(d):
    """妙想返回 {'data':[{columns,items,sheetName}]}，把每个 sheet 摊成 dict 列表。"""
    out = []
    for sh in (d or {}).get("data") or []:
        cols = sh.get("columns") or []
        for it in sh.get("items") or []:
            if len(it) == len(cols):
                out.append(dict(zip(cols, it)))
            elif len(it) + 1 == len(cols):
                # 第一列常常是标的名称，items 里没有它
                out.append(dict(zip(cols[1:], it)))
    return out


def notice(code, name="", days=90):
    """最近公告：只要标题、日期、一句摘要、链接。"""
    q = "%s %s 最近 %d 天的公告" % (name, code, days if name else code)
    d = call("mx_finance_search_notice", q)
    items = []
    for r in _rows(d)[:8]:
        t = clean(r.get("标题") or "", 60)
        if not t:
            continue
        body = strip_dup(BOILER.sub("", clean(r.get("摘要") or "", 200)).strip(), t)
        f, w = flag(t)
        items.append({
            "t": t, "d": (r.get("发布时间") or "")[:10],
            "s": body[:96] + ("…" if len(body) > 96 else ""),
            "u": r.get("跳转链接") or "", "f": f, "w": w,
        })
    return items


def news(code, name="", days=30):
    """券商观点与新闻。研报里给的是评级、目标价这一类判断。"""
    q = "%s %s 最近 %d 天的研报观点和评级" % (name, code, days if name else code)
    d = call("mx_finance_search_news", q)
    items = []
    for r in _rows(d)[:8]:
        t = clean(r.get("标题") or "", 70)
        if not t:
            continue
        f, w = flag(t)
        items.append({
            "t": t, "d": (r.get("发布时间") or "")[:10],
            "s": clean(r.get("摘要") or "", 130),
            "u": r.get("跳转链接") or r.get("链接") or "", "f": f, "w": w,
        })
    return items


def cached(kind, code, name="", ttl_h=20, force=False):
    """按天缓存。同一只票同一天只花一次积分。"""
    os.makedirs(CACHE, exist_ok=True)
    f = os.path.join(CACHE, "%s_%s.json" % (kind, code))
    if not force and os.path.exists(f):
        try:
            d = json.load(open(f, encoding="utf-8"))
            if time.time() - (d.get("ts") or 0) < ttl_h * 3600:
                return d
        except Exception:
            pass
    fn = notice if kind == "notice" else news
    items = fn(code, name) or []
    d = {"ts": time.time(), "at": time.strftime("%Y-%m-%d %H:%M"), "items": items}
    try:
        with io.open(f, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False)
    except Exception:
        pass
    return d


if __name__ == "__main__":
    import sys
    kind = sys.argv[1] if len(sys.argv) > 1 else "notice"
    code = sys.argv[2] if len(sys.argv) > 2 else "688093"
    name = sys.argv[3] if len(sys.argv) > 3 else ""
    d = cached(kind, code, name, force=True)
    print("查到", len(d["items"]), "条")
    for x in d["items"]:
        print("·", x["d"], x["t"])
        print("   ", x["s"])
