"""一条命令打开界面。哪天不用 Windows 了，这个文件照样能用。

    python start.py           正常启动
    python start.py --keep    关窗口后不退出终端（方便看报错）

Windows 上 bat 双击也能开，但 bat 只有 Windows 认识；这个脚本哪都能跑。
界面缺 pywebview 时先补装一次，装不上就明说，不要静默退出——
`pythonw` 没有控制台，缺依赖时程序会直接消失，看起来像"程序坏了"。
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(ROOT, "butian", "app.py")
PY = sys.executable


def ensure_webview():
    try:
        import webview  # noqa: F401
        return True
    except Exception:
        pass
    print("缺 pywebview，正在安装 ...")
    r = subprocess.call([PY, "-m", "pip", "install", "pywebview"])
    if r != 0:
        print("装不上。检查网络，或手动执行：%s -m pip install pywebview" % PY)
        return False
    try:
        import webview  # noqa: F401
        return True
    except Exception as e:
        print("装完仍导入失败：%s" % e)
        return False


def main():
    if not os.path.exists(APP):
        print("找不到 %s。要在这个仓库的根目录下运行。" % APP)
        return 1
    if not ensure_webview():
        return 1
    print("启动界面 ...")
    return subprocess.call([PY, APP], cwd=ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
