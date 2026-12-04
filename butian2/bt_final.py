"""退市股并入后的复核：2只/5日（旧结构）对 10只/20日/缓冲30（候选新结构）。"""
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rebuild_bt as R

p = R.build()
q = p.dropna(subset=["amt20", "vol20", "illiq", "amt_chg", "size"])
rows = []
for kw, label in (
    (dict(top_n=2, step=5, buf_mult=10), "2只·5日·缓冲10（旧）"),
    (dict(top_n=10, step=20, buf_mult=30), "10只·20日·缓冲30"),
    (dict(top_n=10, step=20, buf_mult=10), "10只·20日·缓冲10"),
    (dict(top_n=20, step=20, buf_mult=30), "20只·20日·缓冲30"),
):
    r = R.sim(q, **kw)
    r["方案"] = label
    rows.append(r)
    print(r, flush=True)
print(pd.DataFrame(rows)[["方案", "年化%", "基准年化%", "超额%", "夏普", "回撤%", "换手", "成本%", "前半段%", "后半段%"]].to_string(index=False))
