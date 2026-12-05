"""Daily run:  python main.py [today|YYYY-MM-DD] ["League name" ...]  -> slips for every covered league."""
import sys, os, json, datetime as dt, traceback
from config import LEAGUES, SETTINGS as S
import data as data_api, data_free, data_csv, llm, slips, notify, tracker
from model import DixonColes, devig, blend

def write_json(day, res, all_legs, notes, skipped, bank):
    os.makedirs("docs", exist_ok=True)
    payload = dict(date=str(day), generated=dt.datetime.utcnow().isoformat() + "Z", bank=bank,
                   matches=len({l["match"] for l in all_legs}), legs=all_legs, banker=res.get("banker", []), value=res.get("value", []),
                   singles=res.get("singles", []), coverage=res.get("coverage", []), notes=notes, skipped=skipped)
    json.dump(payload, open("docs/slips.json", "w"), default=float, indent=1)

def providers():
    if os.environ.get("PROVIDER") == "apifootball": return [(data_api, list(LEAGUES))]
    ps = [(data_csv, list(data_csv.LEAGUE_MAP))]                      # no key needed: Europe top flights + lower divisions
    if os.environ.get("FOOTBALL_DATA_KEY"): ps.append((data_free, list(data_free.LEAGUE_MAP)))   # adds Champions League, Brazil
    return ps

def run(day, bank=1000, only=None):
    all_legs, notes, ok_value, skipped, seen = [], [], set(), [], set()
    for prov, names in providers():
        for league in names:
            if league in seen or (only and league not in only): continue
            seen.add(league)
            try:
                fx, src = prov.fixtures(league, day), prov
                if not fx and prov is data_csv and league in data_free.LEAGUE_MAP and os.environ.get("FOOTBALL_DATA_KEY"):
                    fx, src = data_free.fixtures(league, day), data_free     # free list is out of date: ask football-data.org instead
                if not fx: continue
                hist = prov.history(league, day)
                need = LEAGUES[league]["min_matches"] if prov is data_api else 80
                if len(hist) < need: skipped.append(f"{league} (only {len(hist)} past matches)"); continue
                m = DixonColes(S["xi"]).fit(hist, today=hist["date"].max())
                if src is not prov:
                    fx, bad = data_free.to_history_names(fx, sorted(set(hist.home) | set(hist.away)))
                    if bad: skipped.append(f"{league}: team names not matched for " + ", ".join(bad))
                    print(f"  {league}: {len(fx)} fixture(s) from football-data.org" + (f", {len(bad)} skipped (names)" if bad else ""))
                for f in fx:
                    f["league"] = league
                    od = src.odds(f["id"])
                    base = m.predict(f["home"], f["away"])
                    mult, note = llm.adjust(f["home"], f["away"], base["xg"], src.injuries(f["id"]))
                    pred = m.predict(f["home"], f["away"], mult, market=devig(od) if od else None, w=S["w_market"])
                    p = pred["p"]
                    name = f'{f["home"]} v {f["away"]}'
                    if od and pred["known"]: ok_value.add(name)       # value slips only where both teams have history AND odds exist
                    all_legs += slips.legs_for(f, p, od)
                    if note: notes.append(f"{name}: {note}")
            except Exception:
                traceback.print_exc(); skipped.append(f"{league} (error)")
    if not all_legs:
        write_json(day, {}, [], notes, skipped, bank)
        return notify.telegram(f"No modelled fixtures for {day}." + (f" Skipped: {', '.join(skipped)}" if skipped else ""))
    res = slips.build(all_legs, bank, ok_value)
    try: tracker.log(day, res)
    except Exception as e: print("tracker could not save:", e)
    write_json(day, res, all_legs, notes, skipped, bank)
    msg = [f"*Slips for {day}* – {len({l['match'] for l in all_legs})} matches"]
    for k in ("banker", "value", "singles"):
        msg += [slips.fmt(s) for s in res[k]]
    msg.append("*Best pick per match*\n" + "\n".join(
        f'• {l["match"]}' + (f' [{slips.hhmm(l.get("kickoff"))} GMT]' if slips.hhmm(l.get("kickoff")) else '') + f': {l["market"]} ({l["p"]*100:.0f}%)' for l in res["coverage"]))
    if notes: msg.append("*News adjustments*\n" + "\n".join(notes))
    if skipped: msg.append("Skipped: " + ", ".join(skipped))
    msg.append("_Probabilities, not guarantees. Bet responsibly._")
    notify.telegram("\n\n".join(msg))

if __name__ == "__main__":
    a = sys.argv[1:]
    day = dt.date.today() if not a or a[0] == "today" else dt.date.fromisoformat(a[0])
    run(day, only=a[1:] or None)   # e.g.  python main.py today "League One" "Ligue 2"
