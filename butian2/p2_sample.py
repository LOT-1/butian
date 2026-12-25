# coding=utf-8
r"""P2 可复现真实日线样本层。

用途：为成本口径、执行口径、三重障碍标注等 P2 实证提供**真实、可复现、带溯源**的
日线面板。数据源为腾讯证券公开前复权日线接口（web.ifzq.gtimg.cn），
与 butian 线上 fetch_spot.py 的行情源一致。

重要边界：
  1. 本脚本抽取的是**分层固定样本**，不是全市场 5,839 只面板；
     任何结果只能用于口径对照与方法验证，不得外推为全市场策略收益。
  2. 腾讯该接口单次最多返回约 640 根 K 线且忽略 start，只按 end 向前截取，
     因此必须按 end 逐段向前翻页；所有段在同一时刻抓取，前复权口径自洽。
  3. 缓存默认落在公开仓之外（--cache-dir），不把行情数据提交进公开仓库。

用法：
  python butian2/p2_sample.py --build --n 120 --cache-dir <私有目录>
  python butian2/p2_sample.py --load  --cache-dir <私有目录>
"""
import argparse
import hashlib
import json
import os
import random
import time
import urllib.request

QT_LIST = "https://qt.gtimg.cn/q=%s"
KLINE = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=%s,day,,%s,640,qfq"
SEED = 20261225
START = "2018-01-01"
END = "2026-12-24"
PAGE = 640
HTTP_TIMEOUT = 20
SLEEP = 0.22
UA = "Mozilla/5.0 (compatible; butian-p2-sample/1.0)"

# 分层候选代码空间：按步长预筛，降低探测请求数
CANDIDATE_SPECS = (
    ("main_sh", "sh", 600000, 603999, 8),
    ("main_sz", "sz", 1, 3999, 8),
    ("gem", "sz", 300000, 301999, 8),
    ("star", "sh", 688000, 688999, 8),
)
LAYER_QUOTA = {"main_sh": 36, "main_sz": 24, "gem": 30, "star": 30}


def _get(url, retries=5):
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:
                time.sleep(SLEEP)
                return r.read()
        except Exception as e:
            last = e
            # 501 / 429 为腾讯侧频控，指数退避而非硬刷
            code = getattr(e, "code", None)
            backoff = (1.5 if code in (429, 501) else 0.5) * (2 ** i)
            time.sleep(min(backoff, 8.0))
    raise RuntimeError("GET failed %s: %s" % (url[:100], last))


def _decode(body):
    for enc in ("gb18030", "utf-8"):
        try:
            return body.decode(enc)
        except UnicodeDecodeError:
            continue
    return body.decode("utf-8", "replace")


def probe_universe():
    """探测候选代码有效性，返回 {layer: [code, ...]}。"""
    rng = random.Random(SEED)
    layers = {}
    for layer, prefix, lo, hi, step in CANDIDATE_SPECS:
        codes = ["%s%06d" % (prefix, c) for c in range(lo, hi + 1, step)]
        rng.shuffle(codes)
        ok = []
        for i in range(0, len(codes), 80):
            batch = codes[i:i + 80]
            txt = _decode(_get(QT_LIST % ",".join(batch)))
            for line in txt.splitlines():
                if not line.startswith("v_"):
                    continue
                head, _, payload = line.partition("=")
                code = head[2:]
                fields = payload.strip().strip('"').split("~")
                if len(fields) < 35:
                    continue
                name = fields[1].strip()
                if not name or "退" in name or "ST" in name.upper():
                    continue
                try:
                    if float(fields[3]) <= 0:
                        continue
                except ValueError:
                    continue
                ok.append((code, name))
        layers[layer] = ok
    return layers


def select_sample(layers):
    """按固定种子分层抽样，返回 [(code, name, layer), ...]。"""
    rng = random.Random(SEED + 1)
    out = []
    for layer, quota in LAYER_QUOTA.items():
        pool = sorted(layers.get(layer, []))
        pick = rng.sample(pool, min(quota, len(pool)))
        out.extend((c, n, layer) for c, n in pick)
    return sorted(out, key=lambda x: x[0])


def fetch_kline(code, end=END, start=START, max_pages=6):
    """按 end 逐段向前拉取前复权日线，合并去重后按日期升序。"""
    rows = {}
    cur_end = end
    for _ in range(max_pages):
        txt = _decode(_get(KLINE % (code, cur_end)))
        d = json.loads(txt)
        node = d.get("data")
        if not isinstance(node, dict) or code not in node:
            break
        arr = node[code].get("qfqday") or node[code].get("day") or []
        if not arr:
            break
        added = 0
        oldest = None
        for r in arr:
            day = r[0]
            if day < start or day > end:
                continue
            if day not in rows:
                rows[day] = [float(x) for x in r[1:6]]
                added += 1
            if oldest is None or day < oldest:
                oldest = day
        time.sleep(sleep)
        if len(arr) < PAGE or added == 0 or oldest is None or oldest <= start:
            break
        # 下一页 end 设为已取到的最早一日的前一自然日，留 4 天余量防节假日
        y, m, dd = (int(x) for x in oldest.split("-"))
        import datetime
        prev = datetime.date(y, m, dd) - datetime.timedelta(days=4)
        cur_end = prev.isoformat()
    return [[day] + rows[day] for day in sorted(rows)]


def build(cache_dir, n=120, start=START, end=END, resume=False):
    global START, END
    START, END = start, end
    os.makedirs(cache_dir, exist_ok=True)
    meta_path = os.path.join(cache_dir, "dataset_manifest.json")
    existing = {}
    if resume and os.path.exists(meta_path):
        with open(meta_path, encoding="utf-8") as f:
            prev = json.load(f)
        existing = {x["code"]: x for x in prev.get("codes", [])}
    layers = probe_universe()
    sample = select_sample(layers)
    sample = sample[:n]
    meta = {
        "source": "tencent_web_ifzq_fqkline",
        "url_template": KLINE,
        "seed": SEED,
        "adjust": "qfq",
        "start": START,
        "end": END,
        "requested": len(sample),
        "captured_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "scope_warning": "分层固定样本，仅用于口径对照与方法验证，禁止外推为全市场策略收益",
        "codes": [],
        "failures": [],
    }
    for idx, (code, name, layer) in enumerate(sample, 1):
        if code in existing and os.path.exists(os.path.join(cache_dir, code + ".csv")):
            meta["codes"].append(existing[code])
            continue
        try:
            rows = fetch_kline(code, end=END, start=START)
        except Exception as e:
            print("  SKIP %s (%s)" % (code, e))
            meta["failures"].append({"code": code, "layer": layer, "reason": str(e)[:120]})
            continue
        if len(rows) < 250:
            print("  SKIP %s (only %d rows)" % (code, len(rows)))
            meta["failures"].append({"code": code, "layer": layer, "reason": "short_history:%d" % len(rows)})
            continue
        body = ("\n".join(",".join([r[0]] + ["%.6f" % x for x in r[1:]]) for r in rows) + "\n").encode("utf-8")
        sha = hashlib.sha256(body).hexdigest()
        fp = os.path.join(cache_dir, code + ".csv")
        with open(fp, "wb") as f:
            f.write(body)
        rows_by_code[code] = rows
        meta["codes"].append({
            "code": code, "name": name, "layer": layer,
            "rows": len(rows), "first": rows[0][0], "last": rows[-1][0],
            "sha256": sha,
        })
        if idx % 20 == 0 or idx == len(sample):
            print("  %d/%d  %s rows=%d" % (idx, len(sample), code, len(rows)))
    mp = os.path.join(cache_dir, "dataset_manifest.json")
    with open(mp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)
    all_sha = hashlib.sha256(json.dumps(
        [(x["code"], x["sha256"]) for x in meta["codes"]], sort_keys=True
    ).encode("utf-8")).hexdigest()
    meta["dataset_sha256"] = all_sha
    with open(mp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)
    print("BUILT %d codes, dataset_sha256=%s" % (len(meta["codes"]), all_sha[:16]))
    return meta


def load(cache_dir, verify=True):
    mp = os.path.join(cache_dir, "dataset_manifest.json")
    with open(mp, encoding="utf-8") as f:
        meta = json.load(f)
    if verify:
        for item in meta["codes"]:
            fp = os.path.join(cache_dir, item["code"] + ".csv")
            sha = hashlib.sha256(open(fp, "rb").read()).hexdigest()
            if sha != item["sha256"]:
                raise ValueError("cache hash mismatch: %s" % item["code"])
        all_sha = hashlib.sha256(json.dumps(
            [(x["code"], x["sha256"]) for x in meta["codes"]], sort_keys=True
        ).encode("utf-8")).hexdigest()
        if all_sha != meta.get("dataset_sha256"):
            raise ValueError("dataset manifest hash mismatch")
    return meta


def read_panel(cache_dir):
    """返回 {code: [(date, open, close, high, low, volume), ...]}。"""
    meta = load(cache_dir)
    out = {}
    for item in meta["codes"]:
        rows = []
        with open(os.path.join(cache_dir, item["code"] + ".csv"), encoding="utf-8") as f:
            for line in f:
                p = line.strip().split(",")
                if len(p) != 6:
                    continue
                rows.append((p[0],) + tuple(float(x) for x in p[1:]))
        out[item["code"]] = rows
    return out, meta


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--resume", action="store_true", help="保留已缓存代码，仅补抓缺失项")
    ap.add_argument("--load", action="store_true")
    ap.add_argument("--n", type=int, default=120)
    ap.add_argument("--start", default=START)
    ap.add_argument("--end", default=END)
    ap.add_argument("--cache-dir", default=os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "..", "..",
        "private_backup", "p2_sample"))
    a = ap.parse_args()
    d = os.path.abspath(a.cache_dir)
    if a.build:
        m = build(d, a.n, a.start, a.end, resume=a.resume)
    elif a.load:
        m = load(d)
        print("VERIFIED %d codes, dataset_sha256=%s" % (len(m["codes"]), m["dataset_sha256"][:16]))
    else:
        ap.print_help()
