"""一条命令建库。断在哪，重跑就接着来。

为什么要有它
------------
README 里写的是四条命令：crawl_full → em_industry → rebuild_bt → ml_lab。
每条都跑对了才有数据。但第一次跑的人会遇到：抓了一半断网、行业表忘了跑、
面板重建报错、特征表缺列——每一样都要自己判断该退回哪一步。
这条流水线就是把这四步串起来，加上"该跳过就跳过"和"错了就停在哪一步"。

    python butian2/build_db.py           增量：缺什么补什么
    python butian2/build_db.py --force   全部重跑（行业表也重抓）
    python butian2/build_db.py --skip-crawl   只重建面板与特征

耗时参考（8 核、千兆、5,600 只 × 8.8 年）：
    抓取 约 60 分钟（首次；之后增量几分钟）
    行业 约 20 秒
    面板 约 3 分钟
    特征 约 4 分钟
"""
import os
import subprocess
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
LOG = os.path.join(BASE, "build.log")
FORCE = "--force" in sys.argv
SKIP_CRAWL = "--skip-crawl" in sys.argv


def log(line):
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def run(name, script, mins, skip_if=None, why=""):
    p = os.path.join(BASE, script)
    if skip_if and os.path.exists(skip_if) and not FORCE:
        log("[跳过] %-14s %s 已存在" % (name, os.path.basename(skip_if)))
        return True
    log("[开始] %-14s 预计 %s 分钟 %s" % (name, mins, why))
    t0 = time.time()
    code = subprocess.call([PY, p], cwd=BASE)
    dt = time.time() - t0
    if code != 0:
        log("[失败] %-14s 退出码 %d，用了 %.1f 分钟" % (name, code, dt / 60))
        log("       重跑本脚本会从这里继续；看 build.log 上方的报错。")
        return False
    log("[完成] %-14s %.1f 分钟" % (name, dt / 60))
    return True


def n_raw():
    d = os.path.join(BASE, "raw")
    return len([x for x in os.listdir(d) if x.endswith(".parquet")]) if os.path.isdir(d) else 0


def main():
    log("")
    log("===== %s 建库开始 =====" % time.strftime("%Y-%m-%d %H:%M:%S"))

    if not os.path.exists(os.path.join(BASE, "universe.csv")):
        log("[失败] universe.csv 不在。它不该缺——检查仓库是否完整。")
        return 1

    steps = []
    if SKIP_CRAWL:
        log("[跳过] 抓取（--skip-crawl）")
    else:
        steps.append(("抓取", "crawl_full.py", "60", None, "断点续跑，已下的不重下"))

    steps += [
        ("行业", "em_industry.py", "1", os.path.join(BASE, "industry.csv"), "129 个行业分类"),
        ("面板", "rebuild_bt.py", "3", None, "拼成一张长表"),
        ("特征", "ml_lab.py", "4", None, "16 个特征与未来 20 日超额"),
    ]

    for name, script, mins, skip_if, why in steps:
        if not run(name, script, mins, skip_if, why):
            return 1

    log("[结果] raw %d 只" % n_raw())
    for f in ("panel_all.parquet", "features_ml.parquet", "industry.csv"):
        p = os.path.join(BASE, f)
        if os.path.exists(p):
            log("       %-20s %6.1f MB" % (f, os.path.getsize(p) / 1024 ** 2))
        else:
            log("       %-20s 缺" % f)
    log("===== 建库完成，用时见上 =====")
    log("下一步：python butian2/run_live.py   或   python start.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
