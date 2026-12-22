"""Time-decayed Dixon-Coles with market blending."""
import numpy as np, pandas as pd
from scipy.optimize import minimize
from scipy.stats import poisson

def _tau(x, y, lh, la, rho):
    t = np.ones_like(lh)
    t = np.where((x == 0) & (y == 0), 1 - lh * la * rho, t)
    t = np.where((x == 0) & (y == 1), 1 + lh * rho, t)
    t = np.where((x == 1) & (y == 0), 1 + la * rho, t)
    t = np.where((x == 1) & (y == 1), 1 - rho, t)
    return t

HLINES = [x / 2 for x in range(-7, 8) if x != 0]      # -3.5, -3, ... -0.5, +0.5 ... +3.5

def _hand(grid):
    """Handicap markets for Home and Away. win = chance the bet wins; push = chance of an exact tie on a whole line (stake refunded)."""
    i, j = np.indices(grid.shape); mg = i - j; win, push = {}, {}
    for side, sg in (("Home", 1), ("Away", -1)):
        for h in HLINES:
            adj = sg * mg + h; k = f"{side} {h:+g}"
            win[k] = grid[adj > 0].sum()
            if h == int(h): push[k] = grid[adj == 0].sum()
    return win, push

def pushes(grid): return _hand(grid)[1]

def markets(grid):
    out = _markets(grid); out.update(_hand(grid)[0]); return out

def _markets(grid):
    i, j = np.indices(grid.shape); t, mg = i + j, i - j          # total goals, home margin
    h, d, a = grid[i > j].sum(), grid[i == j].sum(), grid[i < j].sum()
    o = lambda k: grid[t > k].sum()
    by = grid[1:, 1:].sum()
    return {"Home win": h, "Draw": d, "Away win": a, "Home or Draw": h + d, "Draw or Away": d + a, "Home or Away": h + a,
            "Over 0.5": o(0), "Under 0.5": 1 - o(0),
            "Over 1.5": o(1), "Under 1.5": 1 - o(1), "Over 2.5": o(2), "Under 2.5": 1 - o(2),
            "Over 3.5": o(3), "Under 3.5": 1 - o(3), "Over 4.5": o(4), "Under 4.5": 1 - o(4),
            "BTTS Yes": by, "BTTS No": 1 - by,
            # team totals
            "Home Over 0.5": grid[i >= 1].sum(), "Home Under 0.5": grid[i < 1].sum(),
            "Home Over 1.5": grid[i >= 2].sum(), "Home Under 1.5": grid[i < 2].sum(),
            "Away Over 0.5": grid[j >= 1].sum(), "Away Under 0.5": grid[j < 1].sum(),
            "Away Over 1.5": grid[j >= 2].sum(), "Away Under 1.5": grid[j < 2].sum()}

def devig(odds):
    """Proportional de-vig for the 1X2, O/U 2.5 and BTTS pairs when both sides are priced."""
    out = {}
    for grp in (["Home win", "Draw", "Away win"], ["Over 2.5", "Under 2.5"], ["BTTS Yes", "BTTS No"]):
        if all(k in odds for k in grp):
            inv = {k: 1 / odds[k] for k in grp}; s = sum(inv.values())
            out.update({k: v / s for k, v in inv.items()})
    return out

def dc_grid(lh, la, rho, G=10):
    g = np.outer(poisson.pmf(np.arange(G), lh), poisson.pmf(np.arange(G), la))
    for (i, j), f in {(0, 0): 1 - lh*la*rho, (0, 1): 1 + lh*rho, (1, 0): 1 + la*rho, (1, 1): 1 - rho}.items():
        g[i, j] *= f
    return g / g.sum()

def implied_lambdas(mp, rho):
    """Expected goals (home, away) whose 1X2 and Over/Under 2.5 probabilities best match the de-vigged market."""
    keys = [k for k in ("Home win", "Draw", "Away win", "Over 2.5", "Under 2.5") if k in mp]
    def loss(x):
        p = markets(dc_grid(np.exp(x[0]), np.exp(x[1]), rho))
        return sum((p[k] - mp[k]) ** 2 for k in keys)
    r = minimize(loss, np.log([1.4, 1.1]), method="Nelder-Mead", options=dict(xatol=1e-3, fatol=1e-10))
    return float(np.exp(r.x[0])), float(np.exp(r.x[1]))

def market_only(od, rho=-0.05):
    """For matches the model has no history for (cups, friendlies, new leagues): use the bookmakers' own expected goals.
    Needs the full win/draw/win price set. Every other market (handicaps, totals, BTTS...) follows from it."""
    mp = devig(od)
    if not all(k in mp for k in ("Home win", "Draw", "Away win")): return None
    lh, la = implied_lambdas(mp, rho); g = dc_grid(lh, la, rho)
    return dict(xg=(lh, la), p=markets(g), push=pushes(g), anchored=True, known=False)

class DixonColes:
    def __init__(self, xi=0.003, max_goals=10, ridge=8.0):
        self.xi, self.G, self.ridge = xi, max_goals, ridge

    def fit(self, df, today=None):
        df = df.dropna().copy()
        today = today or df["date"].max()
        self.teams = sorted(set(df.home) | set(df.away)); n = len(self.teams)
        ix = {t: k for k, t in enumerate(self.teams)}
        hi, ai = df.home.map(ix).values, df.away.map(ix).values
        x, y = df.hg.values, df.ag.values
        w = np.exp(-self.xi * (today - df["date"]).dt.days.clip(lower=0).values)
        def nll(p):
            a, d, h, rho = p[:n], p[n:2*n], p[2*n], p[2*n+1]
            lh, la = np.exp(a[hi] + d[ai] + h), np.exp(a[ai] + d[hi])
            tau = np.clip(_tau(x, y, lh, la, rho), 1e-6, None)
            ll = w * (np.log(tau) + poisson.logpmf(x, lh) + poisson.logpmf(y, la))
            return -ll.sum() + 50 * a.mean() ** 2 + self.ridge * (np.sum(a**2) + np.sum(d**2))  # identifiability + shrinkage toward league average
        p0 = np.zeros(2*n + 2); p0[2*n] = 0.25
        r = minimize(nll, p0, method="L-BFGS-B", bounds=[(None, None)] * (2*n + 1) + [(-0.25, 0.25)])
        self.a, self.d, self.h, self.rho = r.x[:n], r.x[n:2*n], r.x[2*n], r.x[2*n+1]
        self.ix, self.n_matches = ix, len(df)
        return self

    def lambdas(self, home, away):
        a_h, d_h = (self.a[self.ix[home]], self.d[self.ix[home]]) if home in self.ix else (0, 0)  # unseen team -> league average
        a_a, d_a = (self.a[self.ix[away]], self.d[self.ix[away]]) if away in self.ix else (0, 0)
        return float(np.exp(a_h + d_a + self.h)), float(np.exp(a_a + d_h))

    def grid(self, lh, la):
        return dc_grid(lh, la, self.rho, self.G)

    def predict(self, home, away, mult=(1.0, 1.0), market=None, w=0.5):
        lh, la = self.lambdas(home, away)
        lh, la = lh * mult[0], la * mult[1]
        anchored = False
        if market and all(k in market for k in ("Home win", "Draw", "Away win")):
            mh, ma = implied_lambdas(market, self.rho)
            lh, la = float(np.exp((1 - w) * np.log(lh) + w * np.log(mh))), float(np.exp((1 - w) * np.log(la) + w * np.log(ma)))
            anchored = True
        g = self.grid(lh, la)
        return dict(xg=(lh, la), p=markets(g), push=pushes(g), anchored=anchored,
                    known=(home in self.ix) and (away in self.ix))

def blend(model_p, market_p, w):
    """Shrink model toward de-vigged market where the market prices a selection."""
    return {k: (1 - w) * v + w * market_p[k] if k in market_p else v for k, v in model_p.items()}
