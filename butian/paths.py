"""步天 · 路径解析。

三个根必须分清，否则打包后必崩：

    资源根  只读：ui/、quant_core.py、出厂配置、图标
            源码运行时 = stock_tools；打包运行时 = PyInstaller 解包目录

    数据根  可写：quant_store（面板、榜单、快照、导出）
            源码运行时 = stock_tools/quant_store（与改造前完全一致）
            打包运行时 = 优先 exe 同级 data/（便携），不可写则回落
                        %LOCALAPPDATA%\\Butian\\data

    配置     读写：quant_config.json
            数据根里有就用数据根的，没有就从资源根复制一份出厂版过去。

改造前的 store.py 用 BASE = dirname(dirname(__file__))，打包后 __file__
指向临时解包目录：onefile 退出即删，数据全丢；onedir 落在只读区，写入失败。
"""
import os
import shutil
import sys

FROZEN = bool(getattr(sys, "frozen", False))

APP = "Butian"
CONFIG_NAME = "quant_config.json"
STORE_NAME = "quant_store"


def exe_dir():
    if FROZEN:
        return os.path.dirname(os.path.abspath(sys.executable))
    return resource_root()


def resource_root():
    """只读资源根。打包时 PyInstaller 把 datas 解到这里。"""
    if FROZEN:
        return getattr(sys, "_MEIPASS", exe_dir())
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _writable(path):
    """真正试写一次，不能只信 os.access——Windows 上目录权限和 ACL 都不可靠。"""
    probe = os.path.join(path, ".probe")
    try:
        os.makedirs(path, exist_ok=True)
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except Exception:
        return False


def data_root():
    """可写数据目录（quant_store 的父级不在这里，直接返回 store 本体）。"""
    env = os.environ.get("BUTIAN_STORE")
    if env:
        return env
    if not FROZEN:
        return os.path.join(resource_root(), STORE_NAME)

    portable = os.path.join(exe_dir(), "store")
    if _writable(portable):
        return portable

    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    fallback = os.path.join(base, APP, STORE_NAME)
    os.makedirs(fallback, exist_ok=True)
    return fallback


STORE = data_root()


def config_file():
    """配置文件。

    源码模式必须落在 stock_tools\\quant_config.json——全部迭代脚本
    （quant_iterate / _write_roundN / picks / quant_run）都写这一份，
    程序若去读 quant_store 里的副本，会读到过期的 exposure 与权重。
    quant_store 里那份是历史拷贝，只作备份，不作读源。

    打包模式没有源码目录可写，落在数据目录，首次从资源根复制出厂版。
    """
    if not FROZEN:
        own = os.path.join(resource_root(), CONFIG_NAME)
        if os.path.exists(own):
            return own
        return os.path.join(STORE, CONFIG_NAME)

    own = os.path.join(STORE, CONFIG_NAME)
    if os.path.exists(own):
        return own
    for cand in (os.path.join(resource_root(), CONFIG_NAME),
                 os.path.join(exe_dir(), CONFIG_NAME)):
        if os.path.exists(cand):
            try:
                shutil.copyfile(cand, own)
                return own
            except Exception:
                return cand
    return own


def ui_dir():
    return os.path.join(resource_root(), "butian", "ui")


def ensure(path):
    os.makedirs(path, exist_ok=True)
    return path


SEEDS = ("picks.csv", "live_fund.csv", "universe_all.csv", "last_cross.csv",
         "oos_net.csv", "benchmark_net.csv", "benchmark_meta.json",
         "model_compare.csv", "snapshot_log.csv", "quant_config.json",
         "current_weights.json", "grid.json", "spot_push.json",
         "spot_picks.csv", "watch.json", "market_temp.csv")


def seed_store():
    """首次启动把出厂数据铺进数据目录。

    原则：只补缺，绝不覆盖。用户已经有的数据（哪怕只有一天快照）
    优先于出厂版，否则一场更新会把他的历史清掉。

    返回新建的文件名列表，写进日志——售后第一句话就是问「日志里 seed 了几项」。
    """
    os.makedirs(STORE, exist_ok=True)
    for sub in ("out", "snapshots", "reports"):
        os.makedirs(os.path.join(STORE, sub), exist_ok=True)

    src = os.path.join(resource_root(), "seeds")
    if not os.path.isdir(src):
        return []

    created = []
    for name in SEEDS:
        dst = os.path.join(STORE, name)
        if os.path.exists(dst):
            continue
        s = os.path.join(src, name)
        if os.path.exists(s):
            try:
                shutil.copyfile(s, dst)
                created.append(name)
            except Exception:
                pass
    return created


def describe():
    """给「关于」页和日志用的一行说明，出了问题一眼能看出数据在哪。"""
    return "资源 %s | 数据 %s | 配置 %s | frozen=%s" % (
        resource_root(), STORE, config_file(), FROZEN)
