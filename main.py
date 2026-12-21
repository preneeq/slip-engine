"""Daily run:  python main.py [today|YYYY-MM-DD] ["League name" ...] [--days=7]
Builds slips for several days (default 7) and writes docs/slips-DATE.json plus docs/days.json for the dashboard."""
import sys, os, json, glob, datetime as dt, traceback
from config import LEAGUES, SETTINGS as S
import data as data_api, data_free, data_csv, llm, slips, notify, tracker
from model import DixonColes, devig

_FITS = {}      # one model per league per run, reused for every day

def providers():
    if os.environ.get("PROVIDER") == "apifootball": return [(data_api, list(LEAGUES))]
    ps = [(data_csv, list(data_csv.LEAGUE_MAP))]                      # free: Europe top flights + lower divisions
    if os.environ.get("FOOTBALL_DATA_KEY"): ps.append((data_free, list(data_free.LEAGUE_MAP)))
    return ps

def _fit(prov, league, day):
    k = (id(prov), league)
    if k not in _FITS:
        hist = prov.history(league, day)
        need = LEAGUES[league]["min_matches"] if prov is data_api else 80
        _FITS[k] = (None, hist) if len(hist) < need else (DixonColes(S["xi"]).fit(hist, today=hist["date"].max()), hist)
    return _FITS[k]

def write_json(day, res, all_legs, notes, skipped, bank, latest=False):
    """Compact format: a table of matches plus one small row per market, so a day with hundreds of matches stays small."""
    os.makedirs("docs", exist_ok=True)
    mk, mi, ms, mix, rows = [], {}, [], {}, []
    for l in all_legs:
        if not (0.05 <= l["p"] <= 0.97): continue                    # leave out near-impossible and near-certain legs
        if l["match"] not in mix:
            mix[l["match"]] = len(ms); ms.append(dict(m=l["match"], l=l.get("league"), k=l.get("kickoff"), f=l.get("fid"), q=l.get("q")))
        if l["market"] not in mi: mi[l["market"]] = len(mk); mk.append(l["market"])
        rows.append([mix[l["match"]], mi[l["market"]], round(l["p"] * 1000), round(l.get("push", 0) * 1000), l["odds"]])
    matches = len({l["match"] for l in all_legs})
    payload = dict(date=str(day), generated=dt.datetime.utcnow().isoformat() + "Z", bank=bank, matches=matches, ms=ms, mk=mk, rows=rows,
                   banker=res.get("banker", []), value=res.get("value", []), singles=res.get("singles", []), coverage=res.get("coverage", []),
                   notes=notes, skipped=skipped)
    for fp in ([f"docs/slips-{day}.json"] + (["docs/slips.json"] if latest else [])):
        json.dump(payload, open(fp, "w"), default=float, separators=(",", ":"))
    return matches

def _fit_api(g):
    k = ("api", g["id"])
    if k not in _FITS:
        rem = data_api.REMAINING[0]
        if rem is not None and int(rem) < 1500: _FITS[k] = (None, -1)            # protect the daily request allowance
        else:
            hist = data_api.history_id(g["id"], g["season"])
            _FITS[k] = (None, len(hist)) if len(hist) < 80 else (DixonColes(S["xi"]).fit(hist, today=hist["date"].max()), len(hist))
    return _FITS[k]

def run_api(day, bank=1000, only=None, latest=False):
    """Paid plan: take EVERY league that has a match on the day, not a fixed list."""
    all_legs, notes, ok_value, skipped = [], [], set(), []
    groups = data_api.fixtures_for_day(day)
    prices = data_api.odds_for_day(day) if groups else {}
    thin, quota, unknown, singles = [], [], 0, 0
    for g in sorted(groups.values(), key=lambda g: -len(g["fixtures"])):
        name = data_api.label(g)
        if only and name not in only: continue
        try:
            m, n = _fit_api(g)
            if m is None:
                (quota if n < 0 else thin).append(name); continue
            for f in g["fixtures"]:
                od = prices.get(f["id"], {})
                if not od and not prices and singles < 300: od = data_api.odds(f["id"]); singles += 1      # day-level prices unavailable
                mult, note = (1.0, 1.0), ""
                if os.environ.get("ANTHROPIC_API_KEY"):
                    mult, note = llm.adjust(f["home"], f["away"], m.predict(f["home"], f["away"])["xg"], data_api.injuries(f["id"]))
                pred = m.predict(f["home"], f["away"], mult, market=devig(od) if od else None, w=S["w_market"])
                if not od and not pred["known"]: unknown += 1; continue     # no prices and a team the model has never seen
                f.update(league=name, q="priced" if od else "model")
                if od and pred["known"]: ok_value.add(f'{f["home"]} v {f["away"]}')
                all_legs += slips.legs_for(f, pred["p"], od, pred["push"])
                if note: notes.append(f'{f["home"]} v {f["away"]}: {note}')
        except Exception:
            traceback.print_exc(); skipped.append(f"{name} (error)")
    if thin: skipped.append(f"{len(thin)} leagues left out for too little history")
    if quota: skipped.append(f"{len(quota)} leagues left out to protect today's request allowance")
    if unknown: skipped.append(f"{unknown} matches left out (no bookmaker prices and unfamiliar teams)")
    return finish(day, all_legs, notes, ok_value, skipped, bank, latest)

def run(day, bank=1000, only=None, latest=False):
    if os.environ.get("PROVIDER") == "apifootball": return run_api(day, bank, only, latest)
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
                m, hist = _fit(prov, league, day)
                if m is None: skipped.append(f"{league} (only {len(hist)} past matches)"); continue
                if src is not prov:
                    fx, bad = data_free.to_history_names(fx, sorted(set(hist.home) | set(hist.away)))
                    if bad: skipped.append(f"{league}: team names not matched for " + ", ".join(bad))
                    print(f"  {league}: {len(fx)} fixture(s) from football-data.org" + (f", {len(bad)} skipped (names)" if bad else ""))
                for f in fx:
                    f["league"] = league
                    od = src.odds(f["id"])
                    base = m.predict(f["home"], f["away"])
                    mult, note = llm.adjust(f["home"], f["away"], base["xg"], src.injuries(f["id"]) if os.environ.get("ANTHROPIC_API_KEY") else [])
                    pred = m.predict(f["home"], f["away"], mult, market=devig(od) if od else None, w=S["w_market"])
                    name = f'{f["home"]} v {f["away"]}'
                    if od and pred["known"]: ok_value.add(name)       # value slips only where both teams have history AND odds exist
                    all_legs += slips.legs_for(f, pred["p"], od, pred["push"])
                    if note: notes.append(f"{name}: {note}")
            except Exception:
                traceback.print_exc(); skipped.append(f"{league} (error)")
    return finish(day, all_legs, notes, ok_value, skipped, bank, latest)

def finish(day, all_legs, notes, ok_value, skipped, bank, latest):
    if not all_legs:
        n = write_json(day, {}, [], notes, skipped, bank, latest)
        notify.telegram(f"No modelled fixtures for {day}." + (f" Skipped: {', '.join(skipped)}" if skipped else ""))
        return dict(date=str(day), matches=n)
    res = slips.build(all_legs, bank, ok_value)
    try: tracker.log(day, res)
    except Exception as e: print("tracker could not save:", e)
    n = write_json(day, res, all_legs, notes, skipped, bank, latest)
    msg = [f"*Slips for {day}* – {n} matches"]
    for k in ("banker", "value", "singles"):
        msg += [slips.fmt(s) for s in res[k]]
    msg.append("*Best pick per match*\n" + "\n".join(
        f'• {l["match"]}' + (f' [{slips.hhmm(l.get("kickoff"))} GMT]' if slips.hhmm(l.get("kickoff")) else '') + f': {l["market"]} ({l["p"]*100:.0f}%)' for l in res["coverage"][:40]) + (f"\n…and {len(res['coverage']) - 40} more matches on the page" if len(res["coverage"]) > 40 else ""))
    if notes: msg.append("*News adjustments*\n" + "\n".join(notes))
    if skipped: msg.append("Skipped: " + ", ".join(skipped))
    msg.append("_Probabilities, not guarantees. Bet responsibly._")
    notify.telegram("\n\n".join(msg))
    return dict(date=str(day), matches=n)

def write_index(day0, infos):
    os.makedirs("docs", exist_ok=True)
    json.dump(dict(generated=dt.datetime.utcnow().isoformat() + "Z", days=infos), open("docs/days.json", "w"))
    for fp in glob.glob("docs/slips-*.json"):                          # keep the folder small: drop days older than yesterday
        try:
            if dt.date.fromisoformat(os.path.basename(fp)[6:16]) < day0 - dt.timedelta(days=1): os.remove(fp)
        except ValueError: pass

if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    opt = dict(x[2:].split("=", 1) for x in sys.argv[1:] if x.startswith("--") and "=" in x)
    day0 = dt.date.today() if not a or a[0] == "today" else dt.date.fromisoformat(a[0])
    n = max(1, int(opt.get("days", os.environ.get("DAYS", "7"))))
    infos = [run(day0 + dt.timedelta(days=k), only=a[1:] or None, latest=(k == 0)) for k in range(n)]
    write_index(day0, infos)
    if data_api.REMAINING[0] is not None: print("API-Football requests left today:", data_api.REMAINING[0])
