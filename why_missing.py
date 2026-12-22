"""Finds out why a match is missing from the page.
Usage:   python why_missing.py Inter Lazio 2026-12-21        (date is optional, default today)
Needs your key in the environment (keys.bat does that when you use Why-Missing.bat)."""
import sys, os, json, datetime as dt
import data

a = sys.argv[1:]
if len(a) < 2:
    print('Usage: python why_missing.py "Inter" "Lazio" 2026-12-21'); raise SystemExit
h, w = a[0].lower(), a[1].lower()
day = dt.date.fromisoformat(a[2]) if len(a) > 2 else dt.date.today()
fx = data._get("/fixtures", dict(date=day.isoformat()), ttl=0)
hit = [m for m in fx if (h in m["teams"]["home"]["name"].lower() and w in m["teams"]["away"]["name"].lower())
       or (w in m["teams"]["home"]["name"].lower() and h in m["teams"]["away"]["name"].lower())]
if not hit:
    print(f"The service lists no match with '{a[0]}' and '{a[1]}' on {day}. Check the date and spelling; the match may be on another day."); raise SystemExit
m = hit[0]; L = m["league"]; st = m["fixture"]["status"]["short"]; fid = m["fixture"]["id"]
print(f'Found: {m["teams"]["home"]["name"]} v {m["teams"]["away"]["name"]} | {L["country"]} - {L["name"]} (id {L["id"]}, season {L["season"]})')
print(f'Status: {st} ({m["fixture"]["status"]["long"]}) | kickoff {m["fixture"]["date"]}')
why = []
if st not in ("NS", "TBD"): why.append(f"it is not an upcoming match any more (status {st}: started, finished, postponed or cancelled)")
hist = data.history_id(L["id"], L["season"]); print(f"Past matches available for the model: {len(hist)} (needs 80)")
if len(hist) < 80: print("This competition has too little history for a model, so the match is analysed from bookmaker prices only")
else:
    teams = set(hist.home) | set(hist.away)
    for t in (m["teams"]["home"]["name"], m["teams"]["away"]["name"]):
        if t not in teams: print(f"Note: the model has not seen '{t}' in this league's history, so it uses an average team")
px = data.odds(fid); print(f"Bookmaker prices found: {len(px)} markets" + ("" if px else "  (match will show 'model only')"))
if not px and len(hist) >= 80:
    try: data._get("/odds", dict(fixture=fid), ttl=0)
    except Exception: pass
fp = f"docs/slips-{day}.json"
if os.path.exists(fp):
    page = json.load(open(fp)); names = [x["m"] for x in page.get("ms", [])]
    on = any(h in n.lower() and w in n.lower() for n in names)
    print(f"Saved page data for {day}: {'THE MATCH IS ON THE PAGE' if on else 'match not in the saved page data'} | skipped notes: {page.get('skipped')}")
else: print(f"No saved page file {fp} on this computer. Open the page on GitHub and read the grey Skipped box instead.")
if len(hist) < 80 and not px: why.append("no bookmaker prices and too little history: it is listed under 'seen but not analysed' at the bottom of the page")
print("\nLikely reason:", "; ".join(why) if why else "none found here. If it is still missing on the page, the last run probably ran before the match was listed, or the quota guard skipped the league. Run the workflow again and check the Skipped box.")
