"""API-Football (paid plan) provider: all leagues, multi-day fixtures, odds incl. handicap and team totals, injuries."""
import os, json, time, hashlib, unicodedata, datetime as dt, requests, pandas as pd
from config import LEAGUES

BASE = "https://v3.football.api-sports.io"
CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cache"); os.makedirs(CACHE, exist_ok=True)
REMAINING = [None]; MISMATCH = {}; _last = [0.0]

def _get(path, params, ttl=6 * 3600):
    key = hashlib.md5((path + json.dumps(params, sort_keys=True)).encode()).hexdigest()
    fp = os.path.join(CACHE, key + ".json")
    if os.path.exists(fp) and time.time() - os.path.getmtime(fp) < ttl:
        return json.load(open(fp))
    wait = 0.25 - (time.time() - _last[0])                      # stay under the per-minute limit
    if wait > 0: time.sleep(wait)
    r = requests.get(BASE + path, params=params, timeout=30, headers={"x-apisports-key": os.environ["APIFOOTBALL_KEY"].strip()})
    _last[0] = time.time()
    r.raise_for_status()
    REMAINING[0] = r.headers.get("x-ratelimit-requests-remaining", REMAINING[0])
    j = r.json()
    if j.get("errors"):
        print("API-Football says:", j["errors"]); return []     # not cached, so it retries next time
    data = j.get("response", [])
    json.dump(data, open(fp, "w"))
    return data

def _n(s): return unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower().strip()

def _is_league(league, m):
    """The id must really be the league we think it is (country, and name when known). Otherwise skip, never use silently."""
    cfg, info = LEAGUES[league], m.get("league", {})
    bad = (cfg["country"] != "World" and _n(info.get("country")) != _n(cfg["country"])) or (cfg["name"] and _n(info.get("name")) != _n(cfg["name"]))
    if bad: MISMATCH[league] = f'{info.get("country")} / {info.get("name")}'
    return not bad

def season_for(league, day):
    return day.year if LEAGUES[league]["calendar"] or day.month >= 7 else day.year - 1

def _rows(league, data):
    rows = []
    for m in data:
        g = m["goals"]
        if g["home"] is None or not _is_league(league, m): continue
        rows.append(dict(home=m["teams"]["home"]["name"], away=m["teams"]["away"]["name"], hg=g["home"], ag=g["away"],
                         date=pd.to_datetime(m["fixture"]["date"]).tz_localize(None)))
    return pd.DataFrame(rows, columns=["home", "away", "hg", "ag", "date"])

def history(league, day):
    """Finished matches for the current and previous season."""
    cfg, s0, parts = LEAGUES[league], season_for(league, day), []
    for s in (s0 - 1, s0):
        parts.append(_rows(league, _get("/fixtures", dict(league=cfg["id"], season=s, status="FT"), ttl=24 * 3600)))
    return pd.concat(parts, ignore_index=True)

def results(league, day):
    """Finished matches played on one day (used by the tracker to settle picks)."""
    cfg = LEAGUES[league]
    return _rows(league, _get("/fixtures", dict(league=cfg["id"], season=season_for(league, day), date=day.isoformat(), status="FT"), ttl=3600))

def fixtures(league, day):
    cfg = LEAGUES[league]
    out = _get("/fixtures", dict(league=cfg["id"], season=season_for(league, day), date=day.isoformat()), ttl=3600)
    return [dict(id=m["fixture"]["id"], home=m["teams"]["home"]["name"], away=m["teams"]["away"]["name"], kickoff=m["fixture"]["date"])
            for m in out if m["fixture"]["status"]["short"] == "NS" and _is_league(league, m)]

TOT = {f"{s} {x}" for s in ("Over", "Under") for x in ("0.5", "1.5", "2.5", "3.5", "4.5")}
TEAM = {f"{s} {x}" for s in ("Over", "Under") for x in ("0.5", "1.5")}
import re
def _hand_key(n):
    """'Home -1', 'Away +2.5' ... -> our market name, only for lines we model (multiples of 0.5 from -3.5 to +3.5, not 0)."""
    m = re.match(r"^(Home|Away)\s*([+-]?\d+(?:\.\d+)?)$", n)
    if not m: return None
    h = float(m.group(2))
    return f"{m.group(1)} {h:+g}" if h != 0 and abs(h) <= 3.5 and (h * 2) == int(h * 2) else None
DC = {"Home/Draw": "Home or Draw", "Draw/Away": "Draw or Away", "Home/Away": "Home or Away"}

def odds(fixture_id):
    """Average price across bookmakers per market (needs 2+ bookmakers). Markets are matched by NAME, so ids do not matter."""
    acc = {}
    for resp in _get("/odds", dict(fixture=fixture_id), ttl=1800):
        for bk in resp.get("bookmakers", []):
            for bet in bk["bets"]:
                name = str(bet["name"]).strip().lower()
                for v in bet["values"]:
                    n = str(v["value"]).strip()
                    try: o = float(v["odd"])
                    except (TypeError, ValueError): continue
                    if o <= 1: continue
                    k = None
                    if name == "match winner": k = {"Home": "Home win", "Draw": "Draw", "Away": "Away win"}.get(n)
                    elif name == "goals over/under" and n in TOT: k = n
                    elif name == "both teams score": k = "BTTS " + n if n in ("Yes", "No") else None
                    elif name == "double chance": k = DC.get(n)
                    elif name == "asian handicap": k = _hand_key(n)
                    elif name == "total - home" and n in TEAM: k = "Home " + n
                    elif name == "total - away" and n in TEAM: k = "Away " + n
                    if k: acc.setdefault(k, []).append(o)
    return {k: round(sum(v) / len(v), 3) for k, v in acc.items() if len(v) >= 2}

def injuries(fixture_id):
    return [f'{i["player"]["name"]} ({i["team"]["name"]}): {i["player"]["reason"]}' for i in _get("/injuries", dict(fixture=fixture_id), ttl=3600)]
