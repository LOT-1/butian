"""日更流水线。Windows 的 run_live.bat 只是这个脚本的一层壳。

为什么把逻辑从 .bat 搬到 .py
---------------------------
.bat 里那六行 `python xx.py` 只有 Windows 能跑，Mac 和 Linux 的人拿到源码
等于只能看。而且每加一步都要改 bat，改完 Windows 能跑、别处不能跑。
逻辑写在这里，哪都能跑；bat 只负责双击。

输出格式是给界面看的，不要改：
    ===== 时间 =====
    [STEP] 名字 说明
    [STEP] 名字 结束 code=N
    [DONE] 时间
plan21.py 靠 [STEP] 数到第几步、靠 [DONE] 判断有没有跑完。

    python butian2/run_live.py                  全流程
    python butian2/run_live.py --steps data_gate,v20_pick   只跑两步（调试用）
"""
import os
import subprocess
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
PY = sys.executable
LOG = os.path.join(BASE, "live_run.log")

# 名字, 脚本, 说明, 失败是否继续
STEPS = [
    ("sync_raw", os.path.join(BASE, "sync_raw.py"), "补日线", True),
    ("fetch_spot", os.path.join(ROOT, "fetch_spot.py"), "全市场快照", True),
    ("data_gate", os.path.join(BASE, "data_gate.py"), "数据完整度", False),
    ("ml_daily", os.path.join(BASE, "ml_daily.py"), "全市场打分", False),
    ("quality_gate", os.path.join(BASE, "quality_gate.py"), "基本面体检", False),
    ("v20_pick", os.path.join(BASE, "v20_pick.py"), "生成买入计划", False),
]


def _ensure_newline(path):
    """追加之前先保证文件以换行结尾。

    这条不起眼的检查救的是分块识别：上一次跑被 Ctrl+C 掐断时，
    最后写下的 `^C` 没有换行，下一轮的 `=====` 头会直接黏在它后面——
    `^C===== 2026-12-05 11:57 =====` 这样一行，解析器认不出这是块头，
    就会退回去用上一个块的时间戳，界面显示的是昨天的流水线。
    """
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return
    with open(path, "rb") as f:
        f.seek(-1, os.SEEK_END)
        tail = f.read(1)
    if tail not in (b"\n", b"\r"):
        with open(path, "ab") as f:
            f.write(b"\n")


def log(line, quiet=False):
    if not quiet:
        print(line, flush=True)
    _ensure_newline(LOG)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def main():
    only = None
    for i, a in enumerate(sys.argv):
        if a == "--steps" and i + 1 < len(sys.argv):
            only = set(x.strip() for x in sys.argv[i + 1].split(",") if x.strip())

    log("===== %s =====" % time.strftime("%Y-%m-%d %H:%M"))
    t0 = time.time()
    for name, path, note, keep_going in STEPS:
        if only and name not in only:
            continue
        if not os.path.exists(path):
            log("[STEP] %s 结束 code=404（脚本不在：%s）" % (name, path))
            if not keep_going:
                return 1
            continue
        log("[STEP] %s %s" % (name, note))
        # 子进程的输出同时进日志：界面只看状态，人排查要看报错原文
        with open(LOG, "a", encoding="utf-8") as f:
            code = subprocess.call([PY, path], cwd=BASE, stdout=f, stderr=subprocess.STDOUT)
        log("[STEP] %s 结束 code=%d（%.0f 秒）" % (name, code, time.time() - t0))
        if code != 0 and not keep_going:
            log("[DONE-FAIL] %s 在第 %s 步停住" % (time.strftime("%Y-%m-%d %H:%M"), name))
            print("\n流水线在 %s 停住了。看 %s 里这一段的报错。" % (name, LOG))
            return 1

    log("[DONE] %s" % time.strftime("%Y-%m-%d %H:%M"))
    print("\n跑完了，用时 %.1f 分钟。计划在 quant_store/trade_plan.csv。" % ((time.time() - t0) / 60))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
