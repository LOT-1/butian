"""步天 · 启动器。

窗口本身是 Windows 原生的（WebView2 渲染），不是浏览器，不是网页版。
选了这条路只有一个原因：策略层已经足够复杂，界面不该再被"手算像素"绑住。
QPainter 画一条曲线要算控制点、要调抗锯齿、要给每个标签写坐标；
CSS 一行就好。省下来的力气放回数据上。

关于缩放：系统开 150% 时，WebView2 会按 1.5 倍渲染，1280 的屏只剩
约 853 个 CSS 像素可用。进程级 DPI 感知能改这一点，但会让 WebView2
在这台机器上静默退出（试过 SetProcessDpiAwareness 1 和 2，都是起不来）。
所以不在进程上动，改由界面的窄屏断点接住——见 app.css 末尾的 @media。
"""
import io
import os
import sys
import time

import webview

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import store  # noqa: E402
import paths  # noqa: E402
import plan21  # noqa: E402

UI = os.path.join(paths.ui_dir(), "index.html")
START_TAB = "plan21"

VERSION = "1.3.0"
LOG = os.path.join(paths.STORE, "startup.log")

# 界面能开起来的最小数据集合。缺一个就意味着首次使用或数据目录损坏，
# 这时代码不能装作没事——白屏比明确提示更让人以为是程序坏了。
MUST_HAVE = ("picks.csv", "live_fund.csv", "universe_all.csv")


def _log(msg):
    try:
        with io.open(LOG, "a", encoding="utf-8") as f:
            f.write("%s %7s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"),
                                     os.getpid(), msg))
    except Exception:
        pass


def boot_state():
    """前端启动时先问一次：数据齐不齐、跑在哪、版本多少。"""
    missing = [f for f in MUST_HAVE
               if not os.path.exists(os.path.join(paths.STORE, f))]
    return {"version": VERSION, "ready": not missing, "missing": missing,
            "store": paths.STORE, "frozen": paths.FROZEN,
            "paths": paths.describe()}


class Api:
    """前端唯一的数据入口。所有方法返回可 JSON 化的 dict。"""

    def start_tab(self):
        return START_TAB

    def boot(self):
        try:
            return boot_state()
        except Exception as e:
            return {"ready": False, "error": str(e), "version": VERSION}

    def snapshot(self):
        try:
            return store.snapshot()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---- 今日计划：读 v20/v21 引擎的产出，不重算
    def plan21(self):
        try:
            return plan21.plan()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def plan21_md(self):
        try:
            return {"ok": True, "text": plan21.markdown()}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def plan21_save(self):
        """把这一页存成 md。文件名带日期，同一天重复导出就覆盖自己。"""
        try:
            import io
            d = plan21.plan()
            name = "步天计划_%s.md" % (d.get("asof") or time.strftime("%Y%m%d"))
            os.makedirs(store.OUTDIR, exist_ok=True)
            p = os.path.join(store.OUTDIR, name)
            with io.open(p, "w", encoding="utf-8") as f:
                f.write(plan21.markdown())
            return {"ok": True, "path": p}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def win_min(self):
        try:
            webview.windows[0].minimize()
        except Exception:
            pass

    def win_max(self):
        try:
            w = webview.windows[0]
            if getattr(w, "maximized", False):
                w.restore()
            else:
                w.maximize()
        except Exception:
            pass

    def win_close(self):
        try:
            webview.windows[0].destroy()
        except Exception:
            pass

    def open_store(self):
        try:
            os.startfile(store.STORE)
        except Exception:
            pass

    # ---- 调参：前端拧滑块后，现场重选一次，不回测、不等两分钟
    def reselect(self, weights=None, top_n=10, max_per_industry=2,
                 capital=50000, buffer_mult=7):
        try:
            return store.reselect(weights=weights, top_n=int(top_n),
                                  max_per_industry=int(max_per_industry),
                                  capital=float(capital),
                                  buffer_mult=int(buffer_mult))
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---- 我的账：能改、能存、能退回
    def save_hold(self, rows=None):
        try:
            return store.save_hold(rows)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def clear_hold(self):
        try:
            return store.clear_hold()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---- 一键刷新行情
    def refresh_price(self):
        try:
            return store.refresh_price()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---- 单票依据
    def explain(self, code=""):
        try:
            return store.explain(code)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---- 研报
    def report(self, code=""):
        try:
            return store.report(code)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def reports(self, n=10):
        try:
            return {"ok": True, "items": store.reports(int(n))}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def fund_refresh(self):
        try:
            return store.fund_refresh()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---- 全市场筛选
    def mx_peek(self, code="", kind="notice"):
        return store.mx_peek(code, kind)

    def mx_fetch(self, code="", kind="notice", name=""):
        return store.mx_fetch(code, kind, name)

    def hit_rate(self):
        return store.hit_rate()

    def screen(self, p=None):
        try:
            return store.screen(p or {})
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---- 自选池
    def watch_list(self):
        try:
            return store.watch_list()
        except Exception as e:
            return {"ok": False, "error": str(e), "items": []}

    def watch_add(self, code="", name="", note=""):
        try:
            return store.watch_add(code, name, note)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def watch_del(self, code=""):
        try:
            return store.watch_del(code)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---- 导出
    def report_md(self, code=""):
        try:
            return store.report_md(code)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def report_md_all(self):
        try:
            return store.report_md_all()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def open_out(self):
        try:
            import subprocess, os
            d = store.OUTDIR
            os.makedirs(d, exist_ok=True)
            subprocess.Popen(["explorer", d])
            return {"ok": True, "path": d}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def copy_text(self, text=""):
        try:
            import tkinter, tkinter.scrolledtext
            r = tkinter.Tk()
            r.withdraw()
            r.clipboard_clear()
            r.clipboard_append(text)
            r.update()
            r.destroy()
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}


def _fatal(title, text):
    """WebView2 缺失、配置文件损坏这类问题，给一个能看懂的弹窗，别只留黑框。"""
    try:
        import tkinter as tk
        from tkinter import messagebox
        r = tk.Tk()
        r.withdraw()
        messagebox.showerror(title, text)
        r.destroy()
    except Exception:
        pass


def _win_size():
    """窗口不能大过屏幕。

    这里曾经写死 1200×736。系统开 125% 缩放时，1200 个 CSS 像素会被放大成
    1500 个物理像素，1280 的屏装不下，右边一整栏落到屏幕外——用户看到的是
    一张被裁掉半边的表，还以为是软件坏了。

    缩放的可靠来源是注册表的 AppliedDPI（120 即 125%）。GetDpiForSystem()
    在未声明 DPI 感知的进程里会被系统"虚拟化"成 96，读出来永远是 1.0 倍，
    用它算等于没算。
    """
    try:
        import ctypes
        u = ctypes.windll.user32
        lw = u.GetSystemMetrics(0)
        lh = u.GetSystemMetrics(1)
    except Exception:
        return 1200, 736
    # 这台机器是 1920×1200、150% 缩放。GetSystemMetrics 在未声明 DPI 感知的
    # 进程里返回的是缩放后的 1280×800 —— 也就是 WebView 页面拿到的 CSS 像素。
    # 窗口宽高就是按 CSS 像素给的，所以这里不用再乘除缩放系数，用了反而少一半。
    # 留 15 像素余量：pywebview 传进去的宽到页面会少十来像素。
    w = min(1215, int(lw * 0.95))
    h = min(770, int(lh * 0.95))
    return max(880, w), max(560, h)


def main():
    global START_TAB
    argv = sys.argv
    for i, a in enumerate(argv):
        if a == "--tab" and i + 1 < len(argv):
            START_TAB = argv[i + 1]

    _log("boot v%s | %s" % (VERSION, paths.describe()))

    seeded = paths.seed_store()
    if seeded:
        _log("seeded %d: %s" % (len(seeded), ",".join(seeded)))

    if not os.path.exists(UI):
        _fatal("步天", "界面文件缺失：%s" % UI)
        _log("ABORT ui missing")
        return

    st = boot_state()
    if not st["ready"]:
        _log("ABORT data missing: %s" % ",".join(st["missing"]))
        _fatal("步天 · 数据未初始化",
               "数据目录缺少以下文件：\n\n%s\n\n目录：%s\n\n"
               "请先运行「初始化数据」，或在命令行执行：\n"
               "  python qdata.py --init"
               % ("\n".join(st["missing"]), st["store"]))
        return

    try:
        w0, h0 = _win_size()
        _log("window %dx%d" % (w0, h0))
        win = webview.create_window(
            "步天",
            url=UI,
            js_api=Api(),
            width=w0,
            height=h0,
            x=40,
            y=24,
            min_size=(860, 600),
            frameless=True,
            easy_drag=True,
            background_color="#0A0B09",
        )

        def _probe():
            """把窗口真正拿到的 CSS 视口记下来。

            窗口宽 1200 不代表页面宽 1200：系统缩放、WebView2 内部换算
            都可能让它打折。布局是按 CSS 像素算的，量错了就是设计得好、
            显示得糟——之前右边一整栏被切掉，就是因为没人量过这个数。
            """
            import time
            # 5 秒而不是 3 秒：首页要等 pywebview 的 api 挂上来再取计划，
            # 机器慢的时候 3 秒只够看到空白页，探针会误报"没数据"。
            time.sleep(5.0)
            try:
                cw = win.evaluate_js("window.innerWidth")
                ch = win.evaluate_js("window.innerHeight")
                dp = win.evaluate_js("window.devicePixelRatio")
                _log("css %sx%s dpr=%s" % (cw, ch, dp))
                # 首屏那句结论是整页最容易坏的东西（字段改名、JS 报错都会让它停住），
                # 启动时把它记进日志，出问题不用远程看屏幕。
                head = win.evaluate_js(
                    "(document.getElementById('p21Head')||{}).textContent")
                rows = win.evaluate_js(
                    "document.querySelectorAll('#p21Table .r').length")
                _log("plan21 head=%r rows=%s" % (head, rows))
                # 告警条是第二道探针：仓位、过期、流水线断点都往这里写，
                # 它空着就说明页面只画了表、没判风险。
                warn = win.evaluate_js(
                    "(document.getElementById('p21Warn')||{}).textContent")
                _log("plan21 warn=%r" % (warn,))
            except Exception as e:
                _log("probe fail %r" % (e,))

        webview.start(_probe, gui="edgechromium", debug=("--debug" in sys.argv))
        _log("exit ok")
    except Exception as e:
        _log("ABORT %r" % (e,))
        _fatal("步天 · 启动失败",
               "窗口引擎启动失败：%s\n\n"
               "通常是缺少 Microsoft Edge WebView2 运行时。\n"
               "请安装 WebView2 Runtime 后重试。" % e)


if __name__ == "__main__":
    main()
