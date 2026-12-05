"""Offline test with synthetic league: checks fit, predict, backtest, slip build."""
import numpy as np, pandas as pd, slips
from model import DixonColes, devig, blend
import backtest
rng = np.random.default_rng(1); T = [f"T{i}" for i in range(12)]
att = dict(zip(T, rng.normal(0, .25, 12))); dfn = dict(zip(T, rng.normal(0, .2, 12)))
rows = []; d0 = pd.Timestamp("2025-08-01")
for k in range(380):
    h, a = rng.choice(T, 2, replace=False)
    rows.append(dict(home=h, away=a, hg=rng.poisson(np.exp(.2 + att[h] + dfn[a])), ag=rng.poisson(np.exp(att[a] + dfn[h])),
                     date=d0 + pd.Timedelta(days=k // 2)))
df = pd.DataFrame(rows)
m = DixonColes().fit(df)
p = m.predict("T1", "T2"); print("xg", p["xg"], "sum1x2", sum(p["p"][k] for k in ("Home win", "Draw", "Away win")))
print(backtest.run(df, warmup=150))
fx = dict(home="T1", away="T2", kickoff="x")
odds = {"Home win": 2.2, "Draw": 3.4, "Away win": 3.5, "Over 2.5": 1.9, "Under 2.5": 1.95}
legs = slips.legs_for(fx, blend(p["p"], devig(odds), .5), odds)
r = slips.build(legs, 1000, {"T1 v T2"}); print(len(r["banker"]), len(r["value"]), len(r["coverage"]))
print(slips.fmt((r["banker"] or r["value"] or r["singles"])[0]) if (r["banker"] or r["value"] or r["singles"]) else "no slips")
