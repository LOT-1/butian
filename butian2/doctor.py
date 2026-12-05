"""开跑之前先体检。任何一条红了，就别往下走。

新手八成的时间耗在环境上：依赖没装、装错解释器、数据源连不上、
盘里没空间。这些错了，程序给出的报错都是莫名其妙的——
`ModuleNotFoundError` 看着像代码坏了，其实是没装包；
"没有拿到数据"看着像接口死了，其实是公司网络拦了。

所以先跑这个，一条一条过。它只读不写，不改任何东西。

    python butian2/doctor.py
"""
import os
import shutil
import socket
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
STORE = os.path.join(ROOT, "quant_store")
RAW = os.path.join(BASE, "raw")

P, W, F = [], [], []


def ok(m):
    P.append(m)


def warn(m):
    W.append(m)


def bad(m):
    F.append(m)


def need(mod, pkg=None, why=""):
    try:
        m = __import__(mod)
        v = getattr(m, "__version__", "")
        ok("%s %s%s" % (mod, v, ("  " + why) if why else ""))
        return True
    except Exception as e:
        bad("缺 %s（pip install %s）%s  [%s]" % (mod, pkg or mod, why, e))
        return False


def net(host, port=443, name=""):
    t0 = time.time()
    try:
        socket.create_connection((host, port), timeout=5).close()
        ok("%s 可达（%.1f 秒）" % (name or host, time.time() - t0))
        return True
    except Exception as e:
        bad("%s 连不上：%s" % (name or host, e))
        return False


print("=" * 60)
print(" 步天 · 环境体检")
print("=" * 60)

# 1 解释器
v = sys.version_info
if v >= (3, 9):
    ok("Python %d.%d.%d" % v[:3])
elif v >= (3, 8):
    warn("Python %d.%d.%d 能跑，但 3.9 以下 pandas 新版装不上" % v[:3])
else:
    bad("Python %d.%d.%d 太旧，要 3.9 以上" % v[:3])
print("  解释器 %s" % sys.executable)

# 2 依赖
print("\n-- 依赖")
need("pandas", why="数据层")
need("numpy", why="数值")
have_arrow = need("pyarrow", why="parquet 读写")
need("sklearn", "scikit-learn", why="机器学习引擎")
need("requests", why="抓行情")
have_web = need("webview", "pywebview", why="界面（只跑引擎可以不装）")

# 3 网络
print("\n-- 数据源")
net("qt.gtimg.cn", name="腾讯行情（日线主力）")
net("hq.sinajs.cn", name="新浪行情（备用）")
net("push2.eastmoney.com", name="东财（快照/财务）")

# 4 磁盘
print("\n-- 磁盘")
try:
    free = shutil.disk_usage(ROOT).free / 1024 ** 3
    if free >= 5:
        ok("剩余 %.1f GB" % free)
    elif free >= 2:
        warn("剩余 %.1f GB，全量库约需 2 GB" % free)
    else:
        bad("剩余 %.1f GB，不够建库（需要 2 GB 以上）" % free)
except Exception as e:
    warn("磁盘空间查不到：%s" % e)

# 5 数据状态
print("\n-- 数据")
n_raw = len([x for x in os.listdir(RAW) if x.endswith(".parquet")]) if os.path.isdir(RAW) else 0
if n_raw >= 5000:
    ok("raw %d 只，像样" % n_raw)
elif n_raw > 0:
    warn("raw 只有 %d 只，是样本还是没抓完？" % n_raw)
else:
    warn("raw 是空的，先跑 python butian2/build_db.py")

for f in ("universe.csv", "industry.csv"):
    p = os.path.join(BASE, f)
    if os.path.exists(p):
        ok("%s 在" % f)
    else:
        warn("%s 缺，建库时会生成" % f)

if os.path.isdir(STORE):
    ok("quant_store 在")
else:
    warn("quant_store 不在，第一次跑引擎时会创建")

# 6 结论
print("\n" + "=" * 60)
for x in P:
    print("  OK    " + x)
for x in W:
    print("  注意  " + x)
for x in F:
    print("  故障  " + x)
print("=" * 60)

if F:
    print("有 %d 项故障，先修好再跑。界面装不上可以先跑引擎，不下单也能出计划。" % len(F))
    if not have_arrow:
        print("其中最要紧的是 pyarrow：没有它连 parquet 都读不了。")
    sys.exit(1)

print("环境没问题。下一步：")
if n_raw < 5000:
    print("  python butian2/build_db.py     建库（首次约一小时）")
else:
    print("  python butian2/build_db.py     补到今天")
print("  python start.py                打开界面")
if not have_web:
    print("（界面依赖没装齐，只能跑引擎；要图形界面先 pip install pywebview）")
