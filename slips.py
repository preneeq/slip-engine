from config import SETTINGS as S
from itertools import combinations

def legs_for(match, p, odds, push=None):
    out = []
    for mk, pr in p.items():
        o, ps = odds.get(mk), float((push or {}).get(mk, 0.0))
        out.append(dict(fid=match.get("id"), q=match.get("q"), league=match.get("league"), match=f'{match["home"]} v {match["away"]}', kickoff=match.get("kickoff"), market=mk,
                        p=float(pr), push=ps, odds=o, fair=(1 - ps) / max(pr, 1e-9), edge=(pr * o + ps - 1) if o else None))
    return out

def _price(legs):
    P = 1.0; O = 1.0; priced = True
    for l in legs:
        P *= l["p"]
        if l["odds"]: O *= l["odds"]
        else: priced = False; O *= l["fair"]
    return P, O, priced

def stake(P, O, bank):
    ev = P * O - 1
    if ev <= 0 or O <= 1: return 0.0
    return round(min(ev / (O - 1) * S["kelly_fraction"], S["kelly_cap"]) * bank, 2)

def build(all_legs, bank=1000, valueable=None):
    """all_legs: list of legs from legs_for over every match. One leg per match per slip (no correlated legs).
    valueable: set of matches allowed to produce value slips (data-quality gate)."""
    by_match = {}
    all_legs = [l for l in all_legs if not l.get("push")]     # whole-number handicaps can be refunded: finder only, not automatic slips
    for l in all_legs: by_match.setdefault(l.get("fid") or l["match"], []).append(l)
    n = S["legs_per_slip"]
    bankers = [max((l for l in ls if ls[0].get("q") != "model" and S["banker_p"] <= l["p"] <= S.get("banker_max_p", 1.0) and l["market"] not in ("Home or Away",)),
                   key=lambda l: l["p"], default=None) for ls in by_match.values()]
    bankers = sorted([b for b in bankers if b], key=lambda l: -l["p"])
    vals = [max((l for l in ls if l["edge"] is not None and S["min_edge"] <= l["edge"] <= S.get("max_edge", 0.15) and l["p"] >= 0.30),
                key=lambda l: l["edge"], default=None) for m, ls in by_match.items() if valueable is None or ls[0]["match"] in valueable]
    vals = sorted([v for v in vals if v], key=lambda l: -l["edge"]) if S.get("show_value", False) else []
    # coverage pick: the single best-supported selection for every match, banker or not
    def _cov(l):   # prefer a real value pick (edge over threshold and a sensible chance), otherwise the likeliest outcome
        good = S.get("show_value", False) and l["edge"] is not None and S["min_edge"] <= l["edge"] <= S.get("max_edge", 0.15) and l["p"] >= 0.30
        return (1, l["edge"]) if good else (0, l["p"])
    coverage = sorted([max([l for l in ls if l["p"] <= S.get("banker_max_p", 1.0)] or ls, key=_cov) for ls in by_match.values()], key=lambda l: -l["p"])
    def pack(legs, kind):
        out = []
        for i in range(0, len(legs), n):
            c = legs[i:i+n]; P, O, priced = _price(c)
            out.append(dict(kind=kind, legs=c, win_prob=P, odds=O, priced=priced, stake=stake(P, O, bank) if priced else 0))
        return out
    return dict(banker=pack(bankers, "Banker"), value=pack(vals, "Value"),
                singles=[dict(kind="Single", legs=[v], win_prob=v["p"], odds=v["odds"], priced=True,
                              stake=stake(v["p"], v["odds"], bank)) for v in vals[:8]],
                coverage=coverage)

def hhmm(k):
    """Kickoff as HH:MM GMT (UTC) when the kickoff string carries a time."""
    return k[11:16] if isinstance(k, str) and len(k) > 15 and k[10] == "T" else ""

def fmt(slip):
    L = [f'*{slip["kind"]}* | win chance {slip["win_prob"]*100:.0f}% | odds {slip["odds"]:.2f}' + ("" if slip["priced"] else " (fair)")]
    for l in slip["legs"]:
        e = f' edge {l["edge"]*100:+.0f}%' if l["edge"] is not None else ""
        L.append(f'• {l["match"]}' + (f' [{hhmm(l.get("kickoff"))} GMT]' if hhmm(l.get("kickoff")) else '') + f': {l["market"]} @ {l["odds"] or round(l["fair"],2)} ({l["p"]*100:.0f}%{e})')
    if slip["stake"]: L.append(f'Stake: {slip["stake"]} (¼ Kelly, capped)')
    return "\n".join(L)
