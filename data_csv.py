"""Free, no-key data provider: football-data.co.uk (results + upcoming fixtures WITH bookmaker odds).
Covers top flights and lower divisions across Europe. Same interface as the other providers."""
import os, io, time, requests, pandas as pd, hashlib, datetime as dt
CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cache"); os.makedirs(CACHE, exist_ok=True)
BASE = "https://www.football-data.co.uk"

LEAGUE_MAP = {   # our name -> football-data.co.uk division code
    "Premier League": "E0", "Championship": "E1", "League One": "E2", "League Two": "E3", "National League": "EC",
    "Scottish Premiership": "SC0", "Scottish Championship": "SC1", "Scottish League One": "SC2", "Scottish League Two": "SC3",
    "Bundesliga": "D1", "2. Bundesliga": "D2", "La Liga": "SP1", "Segunda Division": "SP2",
    "Serie A": "I1", "Serie B": "I2", "Ligue 1": "F1", "Ligue 2": "F2",
    "Eredivisie": "N1", "Belgian Pro League": "B1", "Primeira Liga": "P1", "Turkish Super Lig": "T1", "Greek Super League": "G1",
}
# which odds columns to use for each market (first one found wins): average price first, so edges are not inflated by the single best price
COLS = {"Home win": ("AvgH", "B365H", "MaxH"), "Draw": ("AvgD", "B365D", "MaxD"), "Away win": ("AvgA", "B365A", "MaxA"),
        "Over 2.5": ("Avg>2.5", "B365>2.5", "Max>2.5"), "Under 2.5": ("Avg<2.5", "B365<2.5", "Max<2.5")}
_ODDS = {}

def _last_sunday(y, m):
    d = dt.date(y, m + 1, 1) - dt.timedelta(days=1)
    return d - dt.timedelta(days=(d.weekday() + 1) % 7)

def _kickoff(day, t):
    """The site lists UK local times. Convert to UTC (= Ghana time, GMT all year). No time listed -> date only."""
    try:
        hh, mm = str(t).strip()[:5].split(":"); local = dt.datetime(day.year, day.month, day.day, int(hh), int(mm))
    except Exception:
        return str(day)
    bst = _last_sunday(day.year, 3) <= day < _last_sunday(day.year, 10)
    return (local - dt.timedelta(hours=1 if bst else 0)).strftime("%Y-%m-%dT%H:%M:00Z")

def _csv(url, ttl):
    fp = os.path.join(CACHE, hashlib.md5((url + "v2").encode()).hexdigest() + ".csv")
    if not (os.path.exists(fp) and time.time() - os.path.getmtime(fp) < ttl):
        r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code != 200:
            print(f"football-data.co.uk says ({r.status_code}) for {url}"); return None
        try: text = r.content.decode("utf-8-sig")        # utf-8-sig removes the invisible marker at the start of the file
        except UnicodeDecodeError: text = r.content.decode("latin-1")
        open(fp, "w", encoding="utf-8").write(text)
    try:
        df = pd.read_csv(fp, encoding="utf-8-sig", on_bad_lines="skip")
        df.columns = [str(c).strip().lstrip("\ufeff") for c in df.columns]
        return df
    except Exception as e: print("Could not read", url, e); return None

def _dates(s):
    try: return pd.to_datetime(s, dayfirst=True, format="mixed", errors="coerce")
    except (TypeError, ValueError): return pd.to_datetime(s, dayfirst=True, errors="coerce")

def history(league, day):
    div, s0, parts = LEAGUE_MAP[league], (day.year if day.month >= 7 else day.year - 1), []
    for s in (s0 - 1, s0):
        df = _csv(f"{BASE}/mmz4281/{s % 100:02d}{(s + 1) % 100:02d}/{div}.csv", 12 * 3600)
        if df is None or not {"Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG"} <= set(df.columns): continue
        d = df.dropna(subset=["Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG"])
        parts.append(pd.DataFrame(dict(home=d.HomeTeam, away=d.AwayTeam, hg=d.FTHG.astype(int), ag=d.FTAG.astype(int), date=_dates(d.Date))))
    if not parts: return pd.DataFrame(columns=["home", "away", "hg", "ag", "date"])
    out = pd.concat(parts).dropna(subset=["date"])
    return out

def fixtures(league, day):
    df = _csv(f"{BASE}/fixtures.csv", 3600)
    if df is None or "Div" not in df.columns: return []
    df = df[(df["Div"] == LEAGUE_MAP[league])].copy()
    df["d"] = _dates(df["Date"]).dt.date
    out = []
    for r in df[df["d"] == day].itertuples(index=False):
        row = r._asdict(); fid = f'{LEAGUE_MAP[league]}|{day}|{row["HomeTeam"]}|{row["AwayTeam"]}'
        px = {}
        for mk, cols in COLS.items():
            for c in cols:
                v = pd.to_numeric(row.get(c), errors="coerce")
                if c in row and pd.notna(v) and v > 1: px[mk] = float(v); break
        _ODDS[fid] = px
        out.append(dict(id=fid, home=row["HomeTeam"], away=row["AwayTeam"], kickoff=_kickoff(day, row.get("Time"))))
    return out

def odds(fixture_id): return _ODDS.get(fixture_id, {})
def injuries(fixture_id): return []
