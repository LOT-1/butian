## 提问之前

跑一遍体检，把输出贴上来。八成的问题在那里就已经有答案：

```bash
python butian2/doctor.py
```

## 提 issue

请带上这四样，缺一样我大概只能猜：

1. `python butian2/doctor.py` 的完整输出
2. 你执行的命令，和它吐出来的报错原文（不要截一半）
3. 如果问题出在流水线：`butian2/live_run.log` 最后 40 行
4. 系统（Windows / macOS / Linux）与 Python 版本

## 什么不是 bug

- **"明天买什么"** —— 操作口径是每 20 个交易日换一次仓，中间不动，日内判断它不做也做不好。
- **"改成能赚更多"** —— 单票满仓、高频、止损、择时这四类方案都被九年数据否掉了，数字在 `docs/strategy.md`。想加新方案，用同样的口径回测，负结果一样欢迎。
- **代客理财、内幕消息、荐股** —— 不接。

## 改代码

```bash
git clone https://github.com/LOT-1/butian.git
cd butian
pip install -r requirements.txt
python tests/test_pure.py      # 全绿再动手
```

改动原则，按重要性排：

1. **不许引入未来数据。** 任何特征只能用 t 日及之前的信息。写的时候问自己一句：这一行在今天收盘时，真的拿得到吗。
2. **不许悄悄改口径。** 换阈值、换持有期、换成本假设，都得在 `docs/strategy.md` 里重跑一遍、把新旧数字并排放。改代码不改文档等于把结论藏起来。
3. **负结果也要留。** 试过没用的方案写进 `docs/strategy.md` 的"被数据否掉的十件事"，别人就不用再试一遍。
4. **注释写"为什么"。** 这个仓库里解释"这行为什么存在"的注释比代码本身长，是故意的——三个月后的人（包括我自己）只看得懂原因，看不懂意图。

提交信息用一句话说清"改了什么、为什么"，不要写 "update" / "fix bug"。

## 测试

`tests/test_pure.py` 只测那些"错了不会报错、只会静静给出错答案"的地方：分档阈值、字段解析、交易日历兜底、数据闸判据。回测要跑一小时，不进 CI。

CI 跑 Python 3.10 与 3.12 两个版本，只装引擎依赖，不装 pywebview——Linux 上它要 GTK 或 Qt，装一次比跑测试还久。界面不在 CI 覆盖范围内。

## 一个提醒

仓库不带行情数据，也不带任何 API key。别人机器上的 `quant_store/` 和你的是两回事，`git pull` 不会同步出结果。

---

## In English

Issues and PRs in English are fine.

Before opening an issue, run `python butian2/doctor.py` and paste the whole output — most setup problems are answered there. Include the exact command you ran, the full traceback (not a screenshot, not half of it), and your OS plus Python version.

Pull requests: run `python tests/test_pure.py` first. Two rules matter more than style — never let a feature see data later than day *t* (look-ahead is the one bug that looks like profit), and never change a threshold, holding period or cost assumption without re-running the backtest and putting old and new numbers side by side in `docs/strategy.md`. Negative results are welcome; they go into the "ten things the data killed" section so the next person doesn't repeat them.

CI runs Python 3.10 and 3.12: syntax check over `butian/`, `butian2/`, `tests/`, plus the pure-logic tests. It deliberately does not install pywebview (needs GTK/Qt on Linux), so the desktop UI is not covered.
