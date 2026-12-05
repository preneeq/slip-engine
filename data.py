import os, json, time, hashlib, datetime as dt, requests, pandas as pd
from config import LEAGUES, BET_IDS

BASE = "https://v3.football.api-sports.io"
CACHE = os.path.join(os.path.dirname(__file__), ".cache"); os.makedirs(CACHE, exist_ok=True)

def _get(path, params, ttl=6*3600):
    key = hashlib.md5((path + json.dumps(params, sort_keys=True)).encode()).hexdigest()
    fp = os.path.join(CACHE, key + ".json")
    if os.path.exists(fp) and time.time() - os.path.getmtime(fp) < ttl:
        return json.load(open(fp))
    r = requests.get(BASE + path, params=params, timeout=30,
                     headers={"x-apisports-key": os.environ["APIFOOTBALL_KEY"]})
    r.raise_for_status()
    j = r.json()
    if j.get("errors"):                       # e.g. plan limits, bad key, daily quota used up
        print("API-Football says:", j["errors"])
        return []                             # not cached, so it retries next time
    data = j.get("response", [])
    json.dump(data, open(fp, "w"))
    return data

def season_for(league, day):
    return day.year if LEAGUES[league]["calendar"] or day.month >= 7 else day.year - 1

def history(league, day):
    """Finished matches for current + previous seasons -> DataFrame(home, away, hg, ag, date)."""
    cfg, rows = LEAGUES[league], []
    s0 = season_for(league, day)
    for s in range(s0 - 1, s0 + 1):
        for m in _get("/fixtures", dict(league=cfg["id"], season=s, status="FT"), ttl=24*3600):
            g = m["goals"]
            if g["home"] is None: continue
            rows.append(dict(home=m["teams"]["home"]["name"], away=m["teams"]["away"]["name"],
                             hg=g["home"], ag=g["away"], date=pd.to_datetime(m["fixture"]["date"]).tz_localize(None)))
    return pd.DataFrame(rows)

def fixtures(league, day):
    cfg = LEAGUES[league]
    out = _get("/fixtures", dict(league=cfg["id"], season=season_for(league, day), date=day.isoformat()), ttl=3600)
    return [dict(id=m["fixture"]["id"], home=m["teams"]["home"]["name"], away=m["teams"]["away"]["name"],
                 kickoff=m["fixture"]["date"]) for m in out if m["fixture"]["status"]["short"] == "NS"]

def odds(fixture_id):
    """Best available price per market across all bookmakers (line shopping).
    Returns {'Home win': 1.9, 'Over 2.5': 1.8, ...}. Empty dict if no bookmaker prices the match."""
    best = {}
    def put(k, v):
        v = float(v)
        if v > best.get(k, 0): best[k] = v
    for resp in _get("/odds", dict(fixture=fixture_id), ttl=1800):
        for bk in resp.get("bookmakers", []):
            for bet in bk["bets"]:
                for v in bet["values"]:
                    n = str(v["value"])
                    if bet["id"] == BET_IDS["1x2"]:
                        put({"Home": "Home win", "Draw": "Draw", "Away": "Away win"}.get(n, n), v["odd"])
                    elif bet["id"] == BET_IDS["ou"] and n in ("Over 1.5", "Under 1.5", "Over 2.5", "Under 2.5", "Over 3.5", "Under 3.5"):
                        put(n, v["odd"])
                    elif bet["id"] == BET_IDS["btts"]:
                        put("BTTS " + n, v["odd"])
                    elif bet["id"] == BET_IDS["dc"]:
                        put({"Home/Draw": "Home or Draw", "Draw/Away": "Draw or Away", "Home/Away": "Home or Away"}.get(n, n), v["odd"])
    return best

def injuries(fixture_id):
    return [f'{i["player"]["name"]} ({i["team"]["name"]}): {i["player"]["reason"]}'
            for i in _get("/injuries", dict(fixture=fixture_id), ttl=3600)]
