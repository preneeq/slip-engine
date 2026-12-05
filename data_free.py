"""Free data provider: football-data.org (fixtures + results) and The Odds API (odds).
Same interface as data.py: history(), fixtures(), odds(), injuries()."""
import os, json, time, hashlib, re, difflib, unicodedata, datetime as dt, requests, pandas as pd
from config import LEAGUES

CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cache"); os.makedirs(CACHE, exist_ok=True)
FD = "https://api.football-data.org/v4"
ODDS = "https://api.the-odds-api.com/v4"

# our league name -> (football-data.org code, The Odds API sport key)
LEAGUE_MAP = {
    "Premier League": ("PL", "soccer_epl"), "Championship": ("ELC", "soccer_efl_champ"),
    "La Liga": ("PD", "soccer_spain_la_liga"), "Serie A": ("SA", "soccer_italy_serie_a"),
    "Bundesliga": ("BL1", "soccer_germany_bundesliga"), "Ligue 1": ("FL1", "soccer_france_ligue_one"),
    "Eredivisie": ("DED", "soccer_netherlands_eredivisie"), "Primeira Liga": ("PPL", "soccer_portugal_primeira_liga"),
    "Champions League": ("CL", "soccer_uefa_champs_league"), "Brazil Serie A": ("BSA", "soccer_brazil_campeonato"),
}
_last = [0.0]; _ODDS = {}      # fixture id -> {market: price}

def _cached(key, ttl):
    fp = os.path.join(CACHE, hashlib.md5(key.encode()).hexdigest() + ".json")
    if os.path.exists(fp) and time.time() - os.path.getmtime(fp) < ttl: return json.load(open(fp)), fp
    return None, fp

def _fd(path, params, ttl):
    hit, fp = _cached(path + json.dumps(params, sort_keys=True), ttl)
    if hit is not None: return hit
    wait = 6.5 - (time.time() - _last[0])            # free tier allows 10 requests/minute
    if wait > 0: time.sleep(wait)
    r = requests.get(FD + path, params=params, headers={"X-Auth-Token": os.environ["FOOTBALL_DATA_KEY"].strip()}, timeout=30)
    _last[0] = time.time()
    if r.status_code != 200:
        print(f"football-data.org says ({r.status_code}):", r.text[:200]); return {}
    j = r.json(); json.dump(j, open(fp, "w")); return j

def season_for(league, day):
    return day.year if LEAGUES[league]["calendar"] or day.month >= 7 else day.year - 1

def history(league, day):
    code, s0, rows = LEAGUE_MAP[league][0], season_for(league, day), []
    for s in (s0 - 1, s0):
        for m in _fd(f"/competitions/{code}/matches", dict(season=s, status="FINISHED"), 24 * 3600).get("matches", []):
            ft = m["score"]["fullTime"]
            if ft["home"] is None: continue
            rows.append(dict(home=m["homeTeam"]["name"], away=m["awayTeam"]["name"], hg=ft["home"], ag=ft["away"],
                             date=pd.to_datetime(m["utcDate"]).tz_localize(None)))
    return pd.DataFrame(rows)

# ---------- team-name matching between the two services ----------
STOP = {"fc", "afc", "cf", "sc", "ac", "as", "ssc", "fk", "rc", "rcd", "ud", "cd", "sv", "vfl", "vfb", "tsg", "fsv", "sl", "ca", "us", "og", "ogc", "hsc", "aj", "cp"}
ALIAS = {"internazionale milano": "inter milan", "internazionale": "inter milan", "inter": "inter milan",
         "manchester utd": "manchester united", "man utd": "manchester united", "man city": "manchester city",
         "spurs": "tottenham hotspur", "tottenham": "tottenham hotspur", "wolves": "wolverhampton wanderers",
         "newcastle": "newcastle united", "nottingham": "nottingham forest", "paris saint germain": "paris saint germain",
         "sporting": "sporting lisbon", "sporting lisbon": "sporting lisbon"}
def norm(n):
    n = unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().lower()
    t = [w for w in re.sub(r"[^a-z0-9 ]", " ", n.replace("&", " and ")).split() if w not in STOP and not w.isdigit()]
    s = " ".join(t); return ALIAS.get(s, s)
def same(a, b):
    a, b = norm(a), norm(b)
    if a == b: return True
    ta, tb = set(a.split()), set(b.split())
    if ta and tb and (ta <= tb or tb <= ta) and min(len(ta), len(tb)) >= 1 and max(len(a), len(b)) > 3: return True
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.8

def _fetch_odds(league):
    key = os.environ.get("ODDS_API_KEY", "").strip()
    if not key: return []
    sport = LEAGUE_MAP[league][1]
    q = dict(apiKey=key, regions=os.environ.get("ODDS_REGIONS", "uk,eu"), markets="h2h,totals", oddsFormat="decimal")
    hit, fp = _cached(sport + json.dumps(q, sort_keys=True), 1800)
    if hit is not None: return hit
    r = requests.get(f"{ODDS}/sports/{sport}/odds", params=q, timeout=30)
    if r.status_code != 200: print(f"The Odds API says ({r.status_code}):", r.text[:200]); return []
    print(f"  odds credits left this month: {r.headers.get('x-requests-remaining', '?')}")
    j = r.json(); json.dump(j, open(fp, "w")); return j

def _avg_prices(ev):
    """Average price across bookmakers (conservative: avoids inflating edges with the single best price)."""
    acc = {}
    for bk in ev.get("bookmakers", []):
        for mk in bk.get("markets", []):
            for o in mk["outcomes"]:
                if mk["key"] == "h2h":
                    k = "Draw" if o["name"] == "Draw" else "Home win" if o["name"] == ev["home_team"] else "Away win"
                elif mk["key"] == "totals" and o.get("point") in (1.5, 2.5, 3.5):
                    k = f'{o["name"]} {o["point"]}'
                else: continue
                acc.setdefault(k, []).append(float(o["price"]))
    return {k: round(sum(v) / len(v), 3) for k, v in acc.items() if len(v) >= 2}   # need 2+ bookmakers to trust a price

def fixtures(league, day):
    code = LEAGUE_MAP[league][0]
    j = _fd(f"/competitions/{code}/matches", dict(dateFrom=day.isoformat(), dateTo=day.isoformat()), 3600)
    fx = [dict(id=m["id"], home=m["homeTeam"]["name"], away=m["awayTeam"]["name"], kickoff=m["utcDate"])
          for m in j.get("matches", []) if m["status"] in ("SCHEDULED", "TIMED")]
    if fx:
        events, miss = _fetch_odds(league), 0
        for f in fx:
            ev = next((e for e in events if same(f["home"], e["home_team"]) and same(f["away"], e["away_team"])), None)
            _ODDS[f["id"]] = _avg_prices(ev) if ev else {}
            miss += ev is None
        if events and miss: print(f"  {league}: {miss} match(es) had no odds match (fair-odds only)")
    return fx

def odds(fixture_id): return _ODDS.get(fixture_id, {})
def injuries(fixture_id): return []        # not available on the free services


# ---------- map football-data.org team names onto the names used in football-data.co.uk history ----------
NAME_FIX = {"club atletico de madrid": "Ath Madrid", "atletico madrid": "Ath Madrid", "athletic club": "Ath Bilbao",
    "real betis balompie": "Betis", "real betis": "Betis", "real sociedad de futbol": "Sociedad", "real sociedad": "Sociedad",
    "rayo vallecano de madrid": "Vallecano", "rayo vallecano": "Vallecano", "celta de vigo": "Celta", "celta vigo": "Celta",
    "espanyol de barcelona": "Espanol", "espanyol": "Espanol", "deportivo alaves": "Alaves", "borussia monchengladbach": "M'gladbach",
    "eintracht frankfurt": "Ein Frankfurt", "bayer leverkusen": "Leverkusen", "borussia dortmund": "Dortmund",
    "paris saint germain": "Paris SG", "internazionale milano": "Inter", "hellas verona": "Verona", "wolverhampton wanderers": "Wolves",
    "tottenham hotspur": "Tottenham", "newcastle united": "Newcastle", "nottingham forest": "Nott'm Forest",
    "manchester united": "Man United", "manchester city": "Man City", "sheffield wednesday": "Sheffield Weds",
    "queens park rangers": "QPR", "west bromwich albion": "West Brom", "koln": "FC Koln", "st pauli": "St Pauli",
    "mainz 05": "Mainz", "mainz": "Mainz", "sporting clube de portugal": "Sp Lisbon", "sporting braga": "Sp Braga",
    "psv": "PSV Eindhoven", "az": "AZ Alkmaar", "go ahead eagles": "Go Ahead Eagles"}

def _pre(a, b):
    ta, tb = [w for w in a.split() if len(w) > 1], [w for w in b.split() if len(w) > 1]
    if not ta or not tb: return 0.0
    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    return 0.9 if all(any(l.startswith(w) or w.startswith(l) for l in long_) for w in short) else 0.0

def to_history_names(fx, teams):
    """Returns (fixtures renamed to the history spelling, list of fixtures that could not be matched safely)."""
    cand = {t: norm(t) for t in teams}
    def pick(name):
        if name in cand: return name
        n = norm(name); fixed = NAME_FIX.get(n)
        if fixed in cand: return fixed
        sc = sorted(((max(difflib.SequenceMatcher(None, n, c).ratio(), _pre(n, c)), t) for t, c in cand.items()), reverse=True)
        if sc and sc[0][0] >= 0.75 and (len(sc) == 1 or sc[0][0] - sc[1][0] >= 0.05): return sc[0][1]
        return None
    ok, bad = [], []
    for f in fx:
        h, a = pick(f["home"]), pick(f["away"])
        if h and a and h != a: ok.append(dict(f, home=h, away=a))
        else: bad.append(f'{f["home"]} v {f["away"]}')
    return ok, bad
