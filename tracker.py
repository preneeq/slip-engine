"""Results tracker. Slips are saved automatically by main.py (folder: tracker/picks.csv).
Run   python tracker.py   a few days later: it fills in finished results and prints how the slips really performed."""
import os, datetime as dt, pandas as pd
import data_csv, data as data_api
from config import LEAGUES
from backtest_odds import won

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tracker"); FILE = os.path.join(DIR, "picks.csv")
COLS = ["date", "league", "match", "market", "p", "odds", "fair", "slip_id", "kind", "slip_prob", "slip_odds", "priced", "result", "fid"]

def _read():
    df = pd.read_csv(FILE, dtype={"result": str}) if os.path.exists(FILE) else pd.DataFrame(columns=COLS)
    for c in COLS:
        if c not in df.columns: df[c] = None                     # files saved by older versions lack some columns
    return df

def log(day, res):
    os.makedirs(DIR, exist_ok=True)
    df, day = _read(), str(day)
    keep = df[~((df["date"] == day) & df["result"].isna())].to_dict("records")     # re-running a day replaces its unsettled picks
    rows = []
    for kind in ("banker", "value", "singles"):
        for i, s in enumerate(res.get(kind, [])):
            for l in s["legs"]:
                rows.append(dict(date=day, league=l.get("league"), match=l["match"], market=l["market"], p=l["p"], odds=l["odds"], fair=l["fair"],
                                 slip_id=f"{day}-{kind}-{i+1}", kind=s["kind"], slip_prob=s["win_prob"], slip_odds=s["odds"], priced=bool(s["priced"]), result=None, fid=l.get("fid")))
    for i, l in enumerate(res.get("coverage", [])):
        rows.append(dict(date=day, league=l.get("league"), match=l["match"], market=l["market"], p=l["p"], odds=l["odds"], fair=l["fair"],
                         slip_id=f"{day}-pick-{i+1}", kind="Pick", slip_prob=l["p"], slip_odds=l["odds"] or l["fair"], priced=bool(l["odds"]), result=None, fid=l.get("fid")))
    pd.DataFrame(keep + rows, columns=COLS).to_csv(FILE, index=False)

def settle():
    os.makedirs(DIR, exist_ok=True)                      # the folder does not exist yet on a fresh copy (e.g. on GitHub)
    df = _read(); cache, n = {}, 0
    if df.empty: print("No picks saved yet, nothing to settle."); return df
    api = os.environ.get("PROVIDER") == "apifootball"
    for idx, r in df[df["result"].isna()].iterrows():
        day = pd.to_datetime(r["date"]).date()
        if day >= dt.date.today(): continue
        if api:                                          # match by fixture id: no team-name problems, every league works
            if pd.isna(r["fid"]): continue
            if day not in cache: cache[day] = data_api.finished_by_date(day)
            res = cache[day].get(int(r["fid"]))
            if res: df.at[idx, "result"] = "W" if won(r["market"], int(res[0]), int(res[1])) else "L"; n += 1
            continue
        if r["league"] not in data_csv.LEAGUE_MAP: continue
        if (r["league"], day) not in cache: cache[(r["league"], day)] = data_csv.history(r["league"], day)
        h = cache[(r["league"], day)]; home, away = str(r["match"]).split(" v ", 1)
        hit = h[(h["home"] == home) & (h["away"] == away) & ((h["date"].dt.normalize() - pd.Timestamp(day)).abs() <= pd.Timedelta(days=1))]
        if len(hit):
            df.at[idx, "result"] = "W" if won(r["market"], int(hit.iloc[0]["hg"]), int(hit.iloc[0]["ag"])) else "L"; n += 1
    df.to_csv(FILE, index=False); print(f"Filled in {n} new result(s)."); return df

def report():
    df = _read()
    if df.empty: print("No picks saved yet. Run main.py first."); return
    done = df[df["result"].notna()]
    print(f"\nSaved {len(df)} picks over {df['date'].nunique()} day(s): {len(done)} have results, {len(df)-len(done)} are still waiting.")
    print("(The free results file updates a few times a week, so recent matches can take days to appear.)")
    if done.empty: return
    print("\nSINGLE PICKS BY CHANCE: did things happen as often as the model said?")
    d = done.assign(won=done["result"] == "W", band=pd.cut(done["p"], [0, .5, .6, .7, .8, 1.0], labels=["under 50%", "50-60%", "60-70%", "70-80%", "80%+"]))
    for b, g in d.groupby("band", observed=True):
        print(f"   {b:>9}: {len(g):4d} picks | model said {g['p'].mean()*100:4.1f}% | happened {g['won'].mean()*100:4.1f}%")
    rows = []
    for sid, g in df.groupby("slip_id"):
        if g["result"].isna().any(): continue
        rows.append(dict(kind=g["kind"].iloc[0], prob=g["slip_prob"].iloc[0], odds=g["slip_odds"].iloc[0], priced=bool(g["priced"].iloc[0]), won=(g["result"] == "W").all()))
    if rows:
        S = pd.DataFrame(rows); print("\nWHOLE SLIPS (every leg must win):")
        for k, g in S.groupby("kind"):
            line = f"   {k:>7}: {len(g):4d} slips | model said {g['prob'].mean()*100:4.1f}% | won {g['won'].mean()*100:4.1f}%"
            p = g[g["priced"]]
            if len(p) >= 5: line += f" | profit at bookmaker prices {((p['won']*(p['odds']-1)) - (~p['won'])).mean()*100:+.1f}% per unit ({len(p)} priced)"
            print(line)
    print("\nBelow about 100 picks these numbers are mostly luck. Keep logging.")

if __name__ == "__main__":
    settle(); report()
