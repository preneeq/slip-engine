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

def markets(grid):
    N = grid.shape[0]; i, j = np.indices(grid.shape); t = i + j
    h, d, a = grid[i > j].sum(), grid[i == j].sum(), grid[i < j].sum()
    o = lambda k: grid[t > k].sum()
    by = grid[1:, 1:].sum()
    return {"Home win": h, "Draw": d, "Away win": a, "Home or Draw": h + d, "Draw or Away": d + a, "Home or Away": h + a,
            "Over 1.5": o(1), "Under 1.5": 1 - o(1), "Over 2.5": o(2), "Under 2.5": 1 - o(2),
            "Over 3.5": o(3), "Under 3.5": 1 - o(3), "BTTS Yes": by, "BTTS No": 1 - by}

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
        return dict(xg=(lh, la), p=markets(self.grid(lh, la)), anchored=anchored,
                    known=(home in self.ix) and (away in self.ix))

def blend(model_p, market_p, w):
    """Shrink model toward de-vigged market where the market prices a selection."""
    return {k: (1 - w) * v + w * market_p[k] if k in market_p else v for k, v in model_p.items()}
