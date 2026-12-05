"""Walk-forward backtest. Fit on everything before each block, predict the block, score it.
Usage: python backtest.py "Premier League"      (needs APIFOOTBALL_KEY)  or import run(df, odds_df).
Optional odds_df columns: home, away, date, oh, od, oa (closing odds) enable ROI + market-blend tuning."""
import sys, numpy as np, pandas as pd
from model import DixonColes, devig

def run(df, block_days=14, warmup=120, w_market=0.0, min_edge=0.04, odds_df=None):
    df = df.sort_values("date").reset_index(drop=True)
    if odds_df is not None: df = df.merge(odds_df, on=["home", "away", "date"], how="left")
    rows, start = [], df["date"].min() + pd.Timedelta(days=0)
    cut = df["date"].iloc[warmup]
    while cut < df["date"].max():
        train, test = df[df.date < cut], df[(df.date >= cut) & (df.date < cut + pd.Timedelta(days=block_days))]
        if len(test):
            m = DixonColes().fit(train, today=cut)
            for r in test.itertuples():
                pr = m.predict(r.home, r.away)["p"]
                if w_market and hasattr(r, "oh") and not np.isnan(getattr(r, "oh", np.nan)):
                    mk = devig({"Home win": r.oh, "Draw": r.od, "Away win": r.oa})
                    pr = {k: (1 - w_market) * v + w_market * mk.get(k, v) for k, v in pr.items()}
                res = "Home win" if r.hg > r.ag else "Draw" if r.hg == r.ag else "Away win"
                rows.append(dict(p=[pr["Home win"], pr["Draw"], pr["Away win"]], res=res, hg=r.hg, ag=r.ag, po25=pr["Over 2.5"],
                                 odds=[getattr(r, "oh", np.nan), getattr(r, "od", np.nan), getattr(r, "oa", np.nan)]))
        cut += pd.Timedelta(days=block_days)
    return score(rows, min_edge)

def score(rows, min_edge):
    names = ["Home win", "Draw", "Away win"]
    P = np.array([r["p"] for r in rows]); Y = np.array([[r["res"] == n for n in names] for r in rows], float)
    brier = ((P - Y) ** 2).sum(1).mean(); ll = -np.log((P * Y).sum(1).clip(1e-9)).mean()
    rps = np.mean([((np.cumsum(p) - np.cumsum(y)) ** 2)[:2].sum() / 2 for p, y in zip(P, Y)])
    over = np.array([r["hg"] + r["ag"] > 2 for r in rows]); po = np.array([r["po25"] for r in rows])
    bins = np.linspace(0, 1, 11); cal = []
    for lo, hi in zip(bins[:-1], bins[1:]):
        k = (P.ravel() >= lo) & (P.ravel() < hi)
        if k.sum() > 20: cal.append((round(lo, 1), int(k.sum()), round(P.ravel()[k].mean(), 3), round(Y.ravel()[k].mean(), 3)))
    out = dict(n=len(rows), brier=round(brier, 4), logloss=round(ll, 4), rps=round(rps, 4),
               ou25_brier=round(((po - over) ** 2).mean(), 4), calibration=cal)
    O = np.array([r["odds"] for r in rows], float)
    if not np.isnan(O).all():
        bets = [(P[i, j] * O[i, j] - 1 >= min_edge, O[i, j], Y[i, j]) for i in range(len(P)) for j in range(3) if not np.isnan(O[i, j])]
        placed = [(o, y) for ok, o, y in bets if ok]
        if placed:
            prof = sum((o - 1) if y else -1 for o, y in placed)
            out.update(bets=len(placed), hit_rate=round(np.mean([y for _, y in placed]), 3), roi=round(prof / len(placed), 4))
    return out

if __name__ == "__main__":
    import datetime as dt; from data import history
    print(run(history(sys.argv[1], dt.date.today())))
