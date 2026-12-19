"""Walk-forward backtest with REAL historical bookmaker odds (football-data.co.uk).
Usage:   python backtest_odds.py "Premier League"          (default: 3 past seasons + current)
         python backtest_odds.py "Premier League" 2         (2 past seasons)
For every 2-week block it trains only on earlier matches, predicts the block, and checks the picks against what really happened."""
import sys, re, datetime as dt, numpy as np, pandas as pd
import data_csv
from model import DixonColes, markets, dc_grid, implied_lambdas, devig
from config import SETTINGS as S

COLS = {"oh": ("AvgH", "B365H"), "od": ("AvgD", "B365D"), "oa": ("AvgA", "B365A"), "oo": ("Avg>2.5", "B365>2.5"), "ou": ("Avg<2.5", "B365<2.5")}
WS = (0.0, 0.3, 0.5, 0.7, 1.0)          # how much to trust the bookmakers: 0 = model only, 1 = bookmakers only

def _pick(df, cols):
    s = pd.Series(np.nan, index=df.index)
    for c in cols:
        if c in df.columns: s = s.fillna(pd.to_numeric(df[c], errors="coerce"))
    return s

def load(league, today, back):
    div, s0, parts = data_csv.LEAGUE_MAP[league], (today.year if today.month >= 7 else today.year - 1), []
    for i, s in enumerate(range(s0 - back, s0 + 1)):
        df = data_csv._csv(f"{data_csv.BASE}/mmz4281/{s % 100:02d}{(s + 1) % 100:02d}/{div}.csv", 12 * 3600)
        if df is None or not {"Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG"} <= set(df.columns): print("  (no file for season", s, ")"); continue
        d = df.dropna(subset=["Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG"])
        o = pd.DataFrame(dict(home=d.HomeTeam, away=d.AwayTeam, hg=d.FTHG.astype(int), ag=d.FTAG.astype(int), date=data_csv._dates(d.Date), season=i))
        for k, cols in COLS.items(): o[k] = _pick(d, cols).values
        parts.append(o)
    return pd.concat(parts).dropna(subset=["date"]).sort_values("date").reset_index(drop=True)

def won(mk, hg, ag):
    """True if the bet wins. Handicap ties on whole lines count as not won (refund)."""
    t, mg = hg + ag, hg - ag
    h = re.match(r"^(Home|Away) ([+-]\d+(?:\.\d+)?)$", mk)
    if h: return (mg if h.group(1) == "Home" else -mg) + float(h.group(2)) > 0
    return {"Home win": hg > ag, "Draw": hg == ag, "Away win": hg < ag, "Home or Draw": hg >= ag, "Draw or Away": hg <= ag,
            "Home or Away": hg != ag, "Over 0.5": t > 0, "Under 0.5": t < 1, "Over 1.5": t > 1, "Under 1.5": t < 2,
            "Over 2.5": t > 2, "Under 2.5": t < 3, "Over 3.5": t > 3, "Under 3.5": t < 4, "Over 4.5": t > 4, "Under 4.5": t < 5,
            "BTTS Yes": hg > 0 and ag > 0, "BTTS No": not (hg > 0 and ag > 0),
            "Home Over 0.5": hg > 0, "Home Under 0.5": hg < 1, "Home Over 1.5": hg > 1, "Home Under 1.5": hg < 2,
            "Away Over 0.5": ag > 0, "Away Under 0.5": ag < 1, "Away Over 1.5": ag > 1, "Away Under 1.5": ag < 2}[mk]

PRICED = (("Home win", "oh"), ("Draw", "od"), ("Away win", "oa"), ("Over 2.5", "oo"), ("Under 2.5", "ou"))

def run(league, today=None, back=3, block_days=14):
    today = today or dt.date.today()
    df = load(league, today, back)
    t0 = df[df.season == 1].date.min()                      # first season is training-only
    recs, cut = [], t0
    print(f"{league}: {len(df)} matches loaded, testing from {t0.date()}. Please wait, this takes a few minutes ", end="", flush=True)
    while cut <= df.date.max():
        train, test = df[df.date < cut], df[(df.date >= cut) & (df.date < cut + pd.Timedelta(days=block_days))]
        if len(test):
            m = DixonColes(S["xi"]).fit(train, today=cut); print(".", end="", flush=True)
            for r in test.itertuples():
                if np.isnan([r.oh, r.od, r.oa]).any(): continue
                lh, la = m.lambdas(r.home, r.away)
                od = {"Home win": r.oh, "Draw": r.od, "Away win": r.oa}
                if not np.isnan(r.oo) and not np.isnan(r.ou): od.update({"Over 2.5": r.oo, "Under 2.5": r.ou})
                mk = devig(od); mh, ma = implied_lambdas(mk, m.rho)
                for w in WS:
                    a, b = np.exp((1 - w) * np.log(lh) + w * np.log(mh)), np.exp((1 - w) * np.log(la) + w * np.log(ma))
                    recs.append(dict(w=w, p=markets(dc_grid(a, b, m.rho)), od=od, mk=mk, hg=r.hg, ag=r.ag))
        cut += pd.Timedelta(days=block_days)
    print(" done")
    return recs

def summarize(recs, min_edge, max_edge):
    out = {}
    for w in WS:
        R = [r for r in recs if r["w"] == w]
        ll = np.mean([-np.log(max(r["p"][("Home win" if r["hg"] > r["ag"] else "Draw" if r["hg"] == r["ag"] else "Away win")], 1e-9)) for r in R])
        mll = np.mean([-np.log(r["mk"][("Home win" if r["hg"] > r["ag"] else "Draw" if r["hg"] == r["ag"] else "Away win")]) for r in R])
        bets = []
        for r in R:
            cands = [(r["p"][k] * r["od"][k] - 1, k) for k, _ in PRICED if k in r["od"]]
            e, k = max(cands)
            bets.append((e, r["od"][k], won(k, r["hg"], r["ag"])))
        out[w] = dict(n=len(R), ll=ll, mll=mll, bets=bets)
    return out

def roi_line(bets):
    if not bets: return "no bets"
    x = np.array([(o - 1) if y else -1.0 for _, o, y in bets]); n = len(x)
    se = x.std(ddof=1) / np.sqrt(n) if n > 1 else 0
    return f"{n:5d} bets | hit {np.mean([y for _,_,y in bets])*100:4.1f}% | ROI {x.mean()*100:+6.1f}%  (95% range {100*(x.mean()-1.96*se):+.1f}% to {100*(x.mean()+1.96*se):+.1f}%)"

if __name__ == "__main__":
    league = sys.argv[1]; back = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    recs = run(league, back=back)
    if not recs: print("No matches with odds found. Send me any messages shown above."); raise SystemExit
    res = summarize(recs, S["min_edge"], 0.15); lo, hi = S["min_edge"], 0.15
    n = res[WS[0]]["n"]
    print(f"\n=== {league}: {n} matches tested with real odds ===")
    print("\nA) How accurate are the win/draw/loss probabilities? (lower log-loss is better)")
    print(f"   Bookmakers alone (odds with margin removed): {res[WS[0]]['mll']:.4f}")
    for w in WS: print(f"   Our model, trust bookmakers {int(w*100):3d}%:          {res[w]['ll']:.4f}")
    print("\nB) Would the value picks have made money?  (one pick per match, flat 1 unit, edge "
          f"{lo*100:.0f}% to {hi*100:.0f}%)")
    for w in WS:
        print(f"   trust bookmakers {int(w*100):3d}%: " + roi_line([b for b in res[w]["bets"] if lo <= b[0] <= hi]))
    w0 = S["w_market"]; B = res[min(WS, key=lambda x: abs(x - w0))]["bets"]
    print(f"\nC) Edge size check at the current setting ({int(w0*100)}%):")
    for a, b_, lab in ((lo, 0.08, "4%-8%"), (0.08, 0.15, "8%-15%"), (0.15, 9, "15%+ ")):
        print(f"   edge {lab}: " + roi_line([b for b in B if a <= b[0] < b_]))
    print("\nD) Banker picks: when the model says 70%+, how often did it happen?")
    R = [r for r in recs if r["w"] == w0]; pr, hit = [], []
    for r in R:
        c = [(r["p"][k], k) for k in r["p"] if r["p"][k] >= S["banker_p"] and k != "Home or Away" and not re.match(r"^(Home|Away) [+-]\d+$", k)]
        if c: p, k = max(c); pr.append(p); hit.append(won(k, r["hg"], r["ag"]))
    if pr: print(f"   {len(pr)} banker legs | model said {np.mean(pr)*100:.1f}% | actually won {np.mean(hit)*100:.1f}%")
    best = min(WS, key=lambda w: res[w]["ll"])
    print(f"\nMost accurate setting: trust bookmakers {int(best*100)}%.")
    print("How to read this: ROI near 0% or negative with a wide range means NO proven edge. Only trust value picks if ROI is clearly above 0 with the whole 95% range above 0.")
