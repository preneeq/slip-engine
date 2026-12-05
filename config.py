"""League registry. IDs are API-Football (api-sports.io) league ids: verify any you add
via GET /leagues?name=... . calendar=True means season = calendar year (MLS, Brazil...).
min_matches gates modelling: below it, a league is analysed but never gets value slips."""
LEAGUES = {
    # Africa / Ghana
    "Ghana Premier League":    dict(id=570, calendar=False, min_matches=100),
    "Nigeria NPFL":            dict(id=332, calendar=False, min_matches=100),
    "South Africa PSL":        dict(id=288, calendar=False, min_matches=100),
    "Egypt Premier League":    dict(id=233, calendar=False, min_matches=100),
    "CAF Champions League":    dict(id=12,  calendar=False, min_matches=60),
    # Europe top flight
    "Premier League":          dict(id=39,  calendar=False, min_matches=150),
    "Championship":            dict(id=40,  calendar=False, min_matches=200),
    "La Liga":                 dict(id=140, calendar=False, min_matches=150),
    "Serie A":                 dict(id=135, calendar=False, min_matches=150),
    "Bundesliga":              dict(id=78,  calendar=False, min_matches=120),
    "Ligue 1":                 dict(id=61,  calendar=False, min_matches=120),
    "Eredivisie":              dict(id=88,  calendar=False, min_matches=120),
    "Primeira Liga":           dict(id=94,  calendar=False, min_matches=120),
    "Belgian Pro League":      dict(id=144, calendar=False, min_matches=120),
    "Turkish Super Lig":       dict(id=203, calendar=False, min_matches=120),
    "Scottish Premiership":    dict(id=179, calendar=False, min_matches=120),
    "Greek Super League":      dict(id=197, calendar=False, min_matches=100),
    # Europe cups
    "Champions League":        dict(id=2,   calendar=False, min_matches=80),
    "Europa League":           dict(id=3,   calendar=False, min_matches=80),
    "Conference League":       dict(id=848, calendar=False, min_matches=80),
    # Americas
    "MLS":                     dict(id=253, calendar=True,  min_matches=150),
    "Brazil Serie A":          dict(id=71,  calendar=True,  min_matches=150),
    "Argentina Liga":          dict(id=128, calendar=True,  min_matches=100),
}

# Bet365-style market keys the engine understands (API-Football bet ids)
BET_IDS = {"1x2": 1, "ou": 5, "btts": 8, "dc": 12}

SETTINGS = dict(
    xi=0.003,            # time-decay per day in Dixon-Coles
    history_seasons=2,   # seasons pulled per league
    w_market=1.0,        # 0 = model only, 1 = bookmaker-implied goals. Backtests (Premier League, Championship, League One): 1.0 was most accurate
    min_edge=0.04, max_edge=0.10,   # edges above max_edge were model errors in backtests
    show_value=False,    # Value picks lost money in all three backtests, so they are switched off
    banker_p=0.70,       # min probability per banker leg
    legs_per_slip=3,
    kelly_fraction=0.25, kelly_cap=0.03,
    llm_clamp=(0.85, 1.15),
)
