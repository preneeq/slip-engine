"""Checks every league id against API-Football and shows what data exists for it.
Run once after getting your paid key:   python check_leagues.py"""
import os, sys
import data
from config import LEAGUES

print(f"{'Our name':28} {'id':>4}  Result")
bad = 0
for name, cfg in LEAGUES.items():
    try:
        r = data._get("/leagues", dict(id=cfg["id"]), ttl=7 * 24 * 3600)
    except Exception as e:
        print(f"{name:28} {cfg['id']:>4}  ERROR {e}"); bad += 1; continue
    if not r: print(f"{name:28} {cfg['id']:>4}  NOT FOUND (id wrong)"); bad += 1; continue
    L, C = r[0]["league"], r[0]["country"]["name"]
    cov = (r[0]["seasons"][-1].get("coverage") or {}) if r[0].get("seasons") else {}
    ok = (cfg["country"] == "World" or data._n(C) == data._n(cfg["country"])) and (not cfg["name"] or data._n(L["name"]) == data._n(cfg["name"]))
    bad += not ok
    flags = f"odds={'yes' if cov.get('odds') else 'no'} injuries={'yes' if cov.get('injuries') else 'no'}"
    print(f"{name:28} {cfg['id']:>4}  {'OK      ' if ok else 'MISMATCH'} {C} / {L['name']}   {flags}")
print(f"\n{len(LEAGUES) - bad} fine, {bad} need attention. Send me any MISMATCH, NOT FOUND or ERROR lines.")
print("requests left today:", data.REMAINING[0])
