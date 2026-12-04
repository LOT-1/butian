import os

import requests, pandas as pd, time
rows=[]
for pn in range(1,60):
    p={"pn":pn,"pz":200,"po":1,"np":1,"fltt":2,"invt":2,"fid":"f3",
       "fs":"m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23","fields":"f12,f14,f100,f20"}
    r=requests.get("https://push2.eastmoney.com/api/qt/clist/get",params=p,
                   headers={"User-Agent":"Mozilla/5.0","Referer":"https://quote.eastmoney.com/"},timeout=12)
    j=r.json(); d=(j.get("data") or {}).get("diff") or []
    if not d: break
    rows += [(x["f12"], x["f14"], x.get("f100") or "", x.get("f20") or 0) for x in d]
    if len(rows) >= ((j["data"].get("total") or 0)): break
    time.sleep(0.3)
df=pd.DataFrame(rows,columns=["code","name","industry","mktcap"]).drop_duplicates("code")
print(df.shape, df["industry"].nunique(), "行业")
print(df.head(3).to_string())
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "industry.csv")
df.to_csv(OUT, index=False, encoding="utf-8-sig")
