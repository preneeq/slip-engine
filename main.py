"""Daily run:  python main.py [today|YYYY-MM-DD] ["League name" ...] [--days=7]
Builds slips for several days (default 7) and writes docs/slips-DATE.json plus docs/days.json for the dashboard."""
import sys, os, json, glob, datetime as dt, traceback
import pandas as pd
from config import LEAGUES, SETTINGS as S
import data as data_api, data_free, data_csv, llm, slips, notify, tracker
from model import DixonColes, devig, market_only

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

def _carry(day, fresh):
    """Matches that already kicked off are no longer returned as upcoming. Keep them from the earlier file, so the page does not lose them."""
    fp = f"docs/slips-{day}.json"
    if not os.path.exists(fp): return None
    try: old = json.load(open(fp))
    except Exception: return None
    if "rows" not in old: return None
    now, keep = pd.Timestamp.utcnow().tz_localize(None), {}
    for i, x in enumerate(old["ms"]):
        k = str(x.get("k") or "")
        if x.get("f") in fresh or len(k) <= 10: continue
        try:
            if pd.to_datetime(k, utc=True).tz_convert(None) < now: keep[i] = x
        except Exception: pass
    return old, keep

def write_json(day, res, all_legs, notes, skipped, bank, latest=False, na=None):
    """Compact format: a table of matches plus one small row per market, so a day with hundreds of matches stays small."""
    os.makedirs("docs", exist_ok=True)
    mk, mi, ms, mix, rows = [], {}, [], {}, []
    for l in all_legs:
        if not (0.05 <= l["p"] <= 0.97): continue                    # leave out near-impossible and near-certain legs
        key = l.get("fid") or l["match"]                                # two fixtures can share team names, so key by fixture id
        if key not in mix:
            mix[key] = len(ms); ms.append(dict(m=l["match"], l=l.get("league"), k=l.get("kickoff"), f=l.get("fid"), q=l.get("q")))
        if l["market"] not in mi: mi[l["market"]] = len(mk); mk.append(l["market"])
        rows.append([mix[key], mi[l["market"]], round(l["p"] * 1000), round(l.get("push", 0) * 1000), l["odds"]])
    matches, coverage = len({l.get("fid") or l["match"] for l in all_legs}), list(res.get("coverage", []))
    c = _carry(day, {l.get("fid") for l in all_legs})
    if c:
        old, keep = c; newi = {}
        for i, x in keep.items(): newi[i] = len(ms); ms.append(x)
        for r in old["rows"]:
            if r[0] in newi:
                name = old["mk"][r[1]]
                if name not in mi: mi[name] = len(mk); mk.append(name)
                rows.append([newi[r[0]], mi[name], r[2], r[3], r[4]])
        fids = {x.get("f") for x in keep.values()}
        coverage += [x for x in old.get("coverage", []) if x.get("fid") in fids]
        matches += len(keep)
    payload = dict(date=str(day), generated=dt.datetime.utcnow().isoformat() + "Z", bank=bank, matches=matches, ms=ms, mk=mk, rows=rows,
                   banker=res.get("banker", []), value=res.get("value", []), singles=res.get("singles", []), coverage=coverage,
                   notes=notes, skipped=skipped, na=(na or [])[:500])
    for fp in ([f"docs/slips-{day}.json"] + (["docs/slips.json"] if latest else [])):
        json.dump(payload, open(fp, "w"), default=float, separators=(",", ":"))
    return matches

def _fit_api(g):
    k = ("api", g["id"])
    if k not in _FITS:
        rem = data_api.REMAINING[0]
        if rem is not None and int(rem) < 800: _FITS[k] = (None, -1)            # protect the daily request allowance
        else:
            hist = data_api.history_id(g["id"], g["season"])
            _FITS[k] = (None, len(hist)) if len(hist) < 80 else (DixonColes(S["xi"]).fit(hist, today=hist["date"].max()), len(hist))
    return _FITS[k]

def run_api(day, bank=1000, only=None, latest=False):
    """Paid plan: take EVERY match the service lists for the day. A model is fitted where there is enough history;
    anywhere else, matches that have bookmaker prices are still analysed from those prices. Only matches with neither are set aside."""
    all_legs, notes, ok_value, skipped, na = [], [], set(), [], []
    groups = data_api.fixtures_for_day(day)
    prices = data_api.odds_for_day(day) if groups else {}
    singles, from_prices = 0, 0
    for g in sorted(groups.values(), key=lambda g: (g["id"] not in data_api._BY_ID, -len(g["fixtures"]))):     # well-known leagues first
        name = data_api.label(g)
        if only and name not in only: continue
        try:
            m, n = (None, 0) if g.get("noisy") else _fit_api(g)
            why = "too little history" if n >= 0 else "request allowance protected"
            for f in g["fixtures"]:
                od = prices.get(f["id"], {})
                if not od and not prices and singles < 300: od = data_api.odds(f["id"]); singles += 1      # day-level prices unavailable
                f.update(league=name, q="priced" if od else "model")
                if m is None:                                    # no model for this competition
                    pred = market_only(od) if od else None
                    if pred is None:
                        na.append(dict(m=f'{f["home"]} v {f["away"]}', l=name, k=f["kickoff"], f=f["id"], r=f"no bookmaker prices and {why}")); continue
                    from_prices += 1
                else:
                    mult, note = (1.0, 1.0), ""
                    if os.environ.get("ANTHROPIC_API_KEY"):
                        mult, note = llm.adjust(f["home"], f["away"], m.predict(f["home"], f["away"])["xg"], data_api.injuries(f["id"]))
                    pred = m.predict(f["home"], f["away"], mult, market=devig(od) if od else None, w=S["w_market"])
                    if not od and not pred["known"]:
                        na.append(dict(m=f'{f["home"]} v {f["away"]}', l=name, k=f["kickoff"], f=f["id"], r="no bookmaker prices and unfamiliar teams")); continue
                    if od and pred["known"]: ok_value.add(f'{f["home"]} v {f["away"]}')
                    if note: notes.append(f'{f["home"]} v {f["away"]}: {note}')
                all_legs += slips.legs_for(f, pred["p"], od, pred["push"])
        except Exception:
            traceback.print_exc(); skipped.append(f"{name} (error)")
    if from_prices: skipped.append(f"{from_prices} matches analysed from bookmaker prices alone (no model for their competition)")
    if na: skipped.append(f"{len(na)} matches seen but not analysed: no prices and not enough history (listed at the bottom of the page)")
    return finish(day, all_legs, notes, ok_value, skipped, bank, latest, na)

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

def finish(day, all_legs, notes, ok_value, skipped, bank, latest, na=None):
    if not all_legs:
        n = write_json(day, {}, [], notes, skipped, bank, latest, na)
        notify.telegram(f"No modelled fixtures for {day}." + (f" Skipped: {', '.join(skipped)}" if skipped else ""))
        return dict(date=str(day), matches=n)
    res = slips.build(all_legs, bank, ok_value)
    try: tracker.log(day, res)
    except Exception as e: print("tracker could not save:", e)
    n = write_json(day, res, all_legs, notes, skipped, bank, latest, na)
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
    """List every day that has a saved file, not just the days built in this run, so a short refresh never hides the later days."""
    os.makedirs("docs", exist_ok=True)
    days = {}
    for fp in glob.glob("docs/slips-*.json"):
        try: d = dt.date.fromisoformat(os.path.basename(fp)[6:16])
        except ValueError: continue
        if d < day0 - dt.timedelta(days=1): os.remove(fp); continue            # keep the folder small: drop days older than yesterday
        if d >= day0:
            try: days[str(d)] = dict(date=str(d), matches=json.load(open(fp)).get("matches", 0))
            except Exception: pass
    for i in infos: days[i["date"]] = i                                       # this run's fresh counts win
    json.dump(dict(generated=dt.datetime.utcnow().isoformat() + "Z", days=[days[k] for k in sorted(days)]), open("docs/days.json", "w"))

if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    opt = dict(x[2:].split("=", 1) for x in sys.argv[1:] if x.startswith("--") and "=" in x)
    day0 = dt.date.today() if not a or a[0] == "today" else dt.date.fromisoformat(a[0])
    n = max(1, int(opt.get("days", os.environ.get("DAYS", "7"))))
    infos = [run(day0 + dt.timedelta(days=k), only=a[1:] or None, latest=(k == 0)) for k in range(n)]
    write_index(day0, infos)
    if data_api.REMAINING[0] is not None: print("API-Football requests left today:", data_api.REMAINING[0])
