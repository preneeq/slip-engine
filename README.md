# Slip Engine
Daily football slip generator: API-Football data -> Dixon-Coles model -> market blend -> optional LLM news nudge -> slips -> Telegram.

## Setup
1. `pip install -r requirements.txt`; copy `.env.example` to `.env` values into your environment.
2. Get an API-Football key (api-sports.io). Confirm odds + stats coverage per league on their coverage page.
3. `python selftest.py` (offline check), then `python main.py` or `python main.py 2026-12-05`.
4. Before trusting any league: `python backtest.py "Premier League"`. Look at calibration and ROI. Tune `w_market` and `min_edge` in config.py.
5. Automate: push to GitHub, add the four secrets, `.github/workflows/daily.yml` runs daily at 07:00 Ghana time.

## Adding leagues
Add a line in config.py with the API-Football league id. Leagues with too little history are analysed but never get value slips.
Ghana Premier League/NPFL often lack bookmaker odds in feeds: they produce fair-odds slips only, so check prices on your betting site by hand.

## Tracker
Slips are saved automatically to tracker/picks.csv. A few days later run: python tracker.py (fills in results, prints how the slips really performed).

## Backtest
python backtest_odds.py "League One"  (uses real past odds; Value picks are OFF by default because three backtests found no edge).

## Dashboard
`main.py` writes `docs/slips.json`; `docs/index.html` renders it. Locally: `cd docs && python -m http.server 8000` then open http://localhost:8000.
Online (free): push to GitHub, Settings > Pages > deploy from branch `main`, folder `/docs`. The daily workflow commits fresh data each morning.

## Data sources (free)
- `data_csv.py`: football-data.co.uk, NO key needed. Top flights plus lower divisions (League One/Two, Ligue 2, Serie B, 2. Bundesliga, Segunda, Scottish tiers, etc.) with bookmaker odds included.
- `data_free.py`: optional, adds Champions League and Brazil. Needs a football-data.org key (FOOTBALL_DATA_KEY) and optionally ODDS_API_KEY.
- `data.py`: API-Football (paid plan) for African leagues. Use by setting PROVIDER=apifootball.

## Double-click use (Windows)
Fill in keys.bat once (Notepad). Then: Start.bat = build today's slips + open the dashboard; Open-Dashboard.bat = just view the latest slips; Check-Results.bat = fill in results and show how slips performed.
## Cloud (phone, no laptop needed)
Push this folder to GitHub, add secrets FOOTBALL_DATA_KEY and ODDS_API_KEY, turn on Pages (branch main, folder /docs). The workflow runs every morning.

## Paid API-Football setup (more leagues, 3-day predictions, handicap markets)
Secrets/keys needed: APIFOOTBALL_KEY. Set PROVIDER=apifootball (the GitHub workflow already does). Run `python check_leagues.py` once to verify league ids.
`python main.py today --days=7` builds today + 6 more days (a week). Files: docs/days.json (index) and docs/slips-DATE.json (one per day).
