"""League registry. IDs are API-Football (api-sports.io) league ids: verify any you add
via GET /leagues?name=... . calendar=True means season = calendar year (MLS, Brazil...).
min_matches gates modelling: below it, a league is analysed but never gets value slips."""
# (our name, API-Football id, country, official API name or None, calendar-year season?)
# The country (and name when known) are checked against what the API returns, so a wrong id is skipped, never used silently.
_L = [
 # Africa
 ("Ghana Premier League", 570, "Ghana", None, 0), ("Nigeria NPFL", 332, "Nigeria", None, 0), ("South Africa PSL", 288, "South-Africa", None, 0),
 ("Egypt Premier League", 233, "Egypt", None, 0), ("Morocco Botola Pro", 200, "Morocco", None, 0), ("Tunisia Ligue 1", 202, "Tunisia", None, 0),
 ("Algeria Ligue 1", 186, "Algeria", None, 0),
 # England
 ("Premier League", 39, "England", "Premier League", 0), ("Championship", 40, "England", "Championship", 0),
 ("League One", 41, "England", "League One", 0), ("League Two", 42, "England", "League Two", 0), ("National League", 43, "England", "National League", 0),
 # Scotland
 ("Scottish Premiership", 179, "Scotland", "Premiership", 0), ("Scottish Championship", 180, "Scotland", "Championship", 0),
 ("Scottish League One", 183, "Scotland", "League One", 0), ("Scottish League Two", 184, "Scotland", "League Two", 0),
 # Spain, Italy, Germany, France
 ("La Liga", 140, "Spain", "La Liga", 0), ("Segunda Division", 141, "Spain", None, 0),
 ("Serie A", 135, "Italy", "Serie A", 0), ("Serie B", 136, "Italy", "Serie B", 0),
 ("Bundesliga", 78, "Germany", "Bundesliga", 0), ("2. Bundesliga", 79, "Germany", "2. Bundesliga", 0), ("3. Liga", 80, "Germany", "3. Liga", 0),
 ("Ligue 1", 61, "France", "Ligue 1", 0), ("Ligue 2", 62, "France", "Ligue 2", 0),
 # Rest of Europe
 ("Eredivisie", 88, "Netherlands", "Eredivisie", 0), ("Eerste Divisie", 89, "Netherlands", None, 0),
 ("Primeira Liga", 94, "Portugal", None, 0), ("Liga Portugal 2", 95, "Portugal", None, 0),
 ("Belgian Pro League", 144, "Belgium", None, 0), ("Belgian Challenger Pro", 145, "Belgium", None, 0),
 ("Turkish Super Lig", 203, "Turkey", None, 0), ("Turkish 1. Lig", 204, "Turkey", None, 0),
 ("Greek Super League", 197, "Greece", None, 0), ("Swiss Super League", 207, "Switzerland", None, 0),
 ("Austrian Bundesliga", 218, "Austria", None, 0), ("Danish Superliga", 119, "Denmark", None, 0),
 ("Swedish Allsvenskan", 113, "Sweden", None, 1), ("Norwegian Eliteserien", 103, "Norway", None, 1),
 ("Polish Ekstraklasa", 106, "Poland", None, 0), ("Czech First League", 345, "Czech-Republic", None, 0),
 ("Croatian HNL", 210, "Croatia", None, 0), ("Russian Premier League", 235, "Russia", None, 0),
 ("Ukrainian Premier League", 333, "Ukraine", None, 0), ("Romanian Liga I", 283, "Romania", None, 0),
 # Americas
 ("MLS", 253, "USA", None, 1), ("Liga MX", 262, "Mexico", None, 0), ("Brazil Serie A", 71, "Brazil", None, 1),
 ("Brazil Serie B", 72, "Brazil", None, 1), ("Argentina Liga", 128, "Argentina", None, 1), ("Colombia Primera A", 239, "Colombia", None, 1),
 ("Chile Primera", 265, "Chile", None, 1), ("Uruguay Primera", 268, "Uruguay", None, 1),
 # Asia / Oceania
 ("J1 League", 98, "Japan", None, 1), ("J2 League", 99, "Japan", None, 1), ("K League 1", 292, "South-Korea", None, 1),
 ("Chinese Super League", 169, "China", None, 1), ("Saudi Pro League", 307, "Saudi-Arabia", None, 0), ("A-League", 188, "Australia", None, 0),
 # Cups (no country check)
 ("CAF Champions League", 12, "World", None, 0), ("CAF Confederation Cup", 20, "World", None, 0),
 ("Champions League", 2, "World", None, 0), ("Europa League", 3, "World", None, 0), ("Conference League", 848, "World", None, 0),
]
LEAGUES = {n: dict(id=i, country=co, name=nm, calendar=bool(cal), min_matches=60 if co == "World" else 100) for n, i, co, nm, cal in _L}

# Bet365-style market keys the engine understands (API-Football bet ids)
BET_IDS = {"1x2": 1, "ou": 5, "btts": 8, "dc": 12}

SETTINGS = dict(
    xi=0.003,            # time-decay per day in Dixon-Coles
    history_seasons=2,   # seasons pulled per league
    w_market=1.0,        # 0 = model only, 1 = bookmaker-implied goals. Backtests (Premier League, Championship, League One): 1.0 was most accurate
    min_edge=0.04, max_edge=0.10,   # edges above max_edge were model errors in backtests
    banker_max_p=0.91,   # skip near-certain legs that pay almost nothing (e.g. Over 0.5)
    show_value=False,    # Value picks lost money in all three backtests, so they are switched off
    banker_p=0.70,       # min probability per banker leg
    legs_per_slip=3,
    kelly_fraction=0.25, kelly_cap=0.03,
    llm_clamp=(0.85, 1.15),
)
