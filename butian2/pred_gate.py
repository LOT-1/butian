"""检验：预测分的绝对水平，能不能当择时闸门

逻辑：每天取 pred 最高的 5 只（行业互斥），记下这 5 只的平均预测分，
再看它们未来 20 日的实际超额。如果"预测分高"的那些日子超额也高，
说明模型对自己有把握时会选得更准，可以用绝对阈值决定今天买不买。
"""
import numpy as np
import pandas as pd

p = pd.read_parquet("ml_pred.parquet")
p["date"] = pd.to_datetime(p["date"])
p = p.dropna(subset=["pred", "fwd20"])

mkt = p.groupby("date")["fwd20"].mean().rename("mkt")


def day_top5(g):
    g = g.sort_values("pred", ascending=False)
    used, prs, rts = set(), [], []
    for code, ind, pr, fw in zip(g["code"], g["industry"], g["pred"], g["fwd20"]):
        if ind in used:
            continue
        used.add(ind)
        prs.append(pr)
        rts.append(fw)
        if len(prs) == 5:
            break
    return pd.Series({"pred_mean": float(np.mean(prs)), "ret": float(np.mean(rts)), "n": len(prs)})


res = p.groupby("date", group_keys=False).apply(day_top5)
res = res.join(mkt)
res["excess"] = res["ret"] - res["mkt"]
res = res[res["n"] == 5]

res["bin"] = pd.qcut(res["pred_mean"], 5, labels=False, duplicates="drop")
print("=== 按 top5 平均预测分五等分 ===")
print(res.groupby("bin").agg(
    days=("excess", "size"),
    pred=("pred_mean", "mean"),
    ret=("ret", "mean"),
    mkt=("mkt", "mean"),
    excess=("excess", "mean"),
    win=("excess", lambda x: (x > 0).mean()),
).round(4).to_string())

print("\n=== 细分十档 ===")
res["d"] = pd.qcut(res["pred_mean"], 10, labels=False, duplicates="drop")
print(res.groupby("d").agg(
    days=("excess", "size"), pred=("pred_mean", "mean"), excess=("excess", "mean"),
    win=("excess", lambda x: (x > 0).mean()),
).round(4).to_string())

print("\n=== 相关系数 ===")
print("pred_mean vs excess: %.4f" % res["pred_mean"].corr(res["excess"]))
print("pred_mean vs ret:    %.4f" % res["pred_mean"].corr(res["ret"]))
print("\ntop5 平均预测分分布：")
print(res["pred_mean"].describe().round(4).to_string())
res.to_csv("pred_gate.csv", encoding="utf-8-sig")
print("\n已落盘 pred_gate.csv，%d 个交易日" % len(res))
