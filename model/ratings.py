"""Team ratings per stat: a time-weighted ridge regression, fitted per league.

For every finished game there are two rows (one per team):

    stat(team) = average + home·[team at home] + rest·[team on 2nd night of back-to-back]
                 + opp_rest·[rival on back-to-back] + attack(team) + defence(rival)

Rows are weighted by age (half-life per league) and previous seasons count less
(rosters change). Attack and defence are pulled towards 0 (ridge), so a team with few
games stays close to the league average. Home advantage and the back-to-back effect are
measured from the data, not assumed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

import numpy as np

from pipeline.common import parse_iso

# Settings tuned on real data (2025-26 walk-forward + 2026-27 to date), per stat:
#   hl = half-life in days, lam = pull towards average, prev = weight of last season,
#   sd = factor on the measured error spread. "margin" is the separate who-wins model.
_EU = {"pts": {"hl": 90, "lam": 6, "prev": 0.35, "sd": 1.08}, "reb": {"hl": 90, "lam": 10, "prev": 0.2, "sd": 1.08},
       "ast": {"hl": 90, "lam": 9, "prev": 0.35, "sd": 1.08}, "fg3m": {"hl": 60, "lam": 5, "prev": 1.0, "sd": 1.12},
       "margin": {"hl": 250, "lam": 8, "prev": 1.0, "sd": 1.10}}
LEAGUES = {
    "nba": {"name": "NBA", "b2b": True, "p": {
        "pts": {"hl": 90, "lam": 10, "prev": 0.2, "sd": 1.08}, "reb": {"hl": 150, "lam": 20, "prev": 1.0, "sd": 1.04},
        "ast": {"hl": 90, "lam": 5, "prev": 1.0, "sd": 1.12}, "fg3m": {"hl": 150, "lam": 10, "prev": 1.0, "sd": 1.08},
        "margin": {"hl": 60, "lam": 8, "prev": 0.2, "sd": 0.90}}},
    "euroliga": {"name": "EuroLeague", "b2b": False, "p": _EU},
    "acb": {"name": "Liga ACB", "b2b": False, "p": _EU},  # too little ACB history to tune: EuroLeague settings
}


@dataclass
class Fit:
    stat: str
    mu: float
    home: float
    rest: float
    opp_rest: float
    att: dict = field(default_factory=dict)
    dfn: dict = field(default_factory=dict)
    sd_team: float = 0.0
    n_games: int = 0

    def expect(self, team: str, opp: str, at_home: bool, b2b: bool = False, opp_b2b: bool = False) -> dict:
        parts = {
            "average": self.mu,
            "home": self.home if at_home else 0.0,
            "attack": self.att.get(team, 0.0),
            "opp_defence": self.dfn.get(opp, 0.0),
            "fatigue": (self.rest if b2b else 0.0) + (self.opp_rest if opp_b2b else 0.0),
        }
        return {"value": sum(parts.values()), "parts": parts}


def rest_flags(games: list[dict]) -> dict[tuple[str, str], bool]:
    """(game_id, team_id) -> team played the previous day (2nd night of a back-to-back)."""
    last: dict[str, datetime] = {}
    out = {}
    for g in sorted((g for g in games if g.get("date") and g.get("status") != "postponed"), key=lambda g: g["date"]):
        d = parse_iso(g["date"])
        for side in ("home", "away"):
            t = g[side]["id"]
            prev = last.get(t)
            # NBA tip-offs are evening US time; 'previous day' = 18-40 hours earlier
            out[(g["id"], t)] = bool(prev and 0 < (d - prev).total_seconds() / 3600 <= 40)
            last[t] = d
    return out


def fit_stat(games: list[dict], stat: str, league: str, ref: datetime, current_season: str,
             rest: dict | None = None) -> Fit | None:
    cfg = LEAGUES[league]
    S = cfg["p"][stat]
    rows = [g for g in games if g.get("status") == "final" and g.get("box") and g.get("date")
            and parse_iso(g["date"]) < ref
            and g["box"]["home"].get(stat) is not None and g["box"]["away"].get(stat) is not None]
    if len(rows) < 8:
        return None
    teams = sorted({g[s]["id"] for g in rows for s in ("home", "away")})
    ti = {t: i for i, t in enumerate(teams)}
    nT = len(teams)
    # columns: mu, home, rest, opp_rest, att[nT], def[nT]
    P = 4 + 2 * nT
    X, y, w = [], [], []
    use_rest = cfg["b2b"] and rest is not None
    for g in rows:
        age = (ref - parse_iso(g["date"])).total_seconds() / 86400
        wt = 0.5 ** (age / S["hl"])
        if g.get("season") != current_season:
            wt *= S["prev"]
        for side, opp, h in (("home", "away", 1.0), ("away", "home", 0.0)):
            r = np.zeros(P)
            r[0] = 1.0
            r[1] = h
            if use_rest:
                r[2] = 1.0 if rest.get((g["id"], g[side]["id"])) else 0.0
                r[3] = 1.0 if rest.get((g["id"], g[opp]["id"])) else 0.0
            r[4 + ti[g[side]["id"]]] = 1.0
            r[4 + nT + ti[g[opp]["id"]]] = 1.0
            X.append(r)
            y.append(float(g["box"][side][stat]))
            w.append(wt)
    X, y, w = np.array(X), np.array(y), np.array(w)
    lam = np.zeros(P)
    lam[4:] = S["lam"]
    if not use_rest:
        lam[2:4] = 1e6  # switch the rest terms off
    A = X.T @ (X * w[:, None]) + np.diag(lam)
    beta = np.linalg.solve(A, X.T @ (w * y))
    # centre attack/defence so 'mu' is the league average
    a, d = beta[4:4 + nT], beta[4 + nT:]
    beta[0] += a.mean() + d.mean()
    a, d = a - a.mean(), d - d.mean()
    resid = y - (beta[0] + X[:, 1] * beta[1] + X[:, 2] * beta[2] + X[:, 3] * beta[3]
                 + X[:, 4:4 + nT] @ a + X[:, 4 + nT:] @ d)
    cur = np.array([g.get("season") == current_season for g in rows for _ in (0, 1)])
    rr, ww = (resid[cur], w[cur]) if cur.sum() >= 20 else (resid, w)
    sd = float(np.sqrt(np.average(rr ** 2, weights=ww)))
    return Fit(stat=stat, mu=float(beta[0]), home=float(beta[1]),
               rest=float(beta[2]) if use_rest else 0.0, opp_rest=float(beta[3]) if use_rest else 0.0,
               att={t: float(a[i]) for t, i in ti.items()}, dfn={t: float(d[i]) for t, i in ti.items()},
               sd_team=sd, n_games=len(rows))


def game_spread(games: list[dict], fits: dict, ref: datetime, current_season: str, rest: dict | None, league: str = "nba") -> dict:
    """Standard deviation of the margin and of each stat's total, from this season's in-sample errors.

    Each is multiplied by the league's tuned factor, because in-sample errors understate real ones."""
    out = {}
    rows = [g for g in games if g.get("status") == "final" and g.get("box") and g.get("season") == current_season
            and parse_iso(g["date"]) < ref]
    for stat, f in fits.items():
        if not f:
            continue
        k = LEAGUES[league]["p"][stat]["sd"]
        m_err, t_err = [], []
        for g in rows:
            hv, av = g["box"]["home"].get(stat), g["box"]["away"].get(stat)
            if hv is None or av is None:
                continue
            rb = (rest or {})
            eh = f.expect(g["home"]["id"], g["away"]["id"], True, rb.get((g["id"], g["home"]["id"]), False), rb.get((g["id"], g["away"]["id"]), False))["value"]
            ea = f.expect(g["away"]["id"], g["home"]["id"], False, rb.get((g["id"], g["away"]["id"]), False), rb.get((g["id"], g["home"]["id"]), False))["value"]
            m_err.append((hv - av) - (eh - ea))
            t_err.append((hv + av) - (eh + ea))
        if len(m_err) >= 20:
            out[stat] = {"margin": k * float(np.std(m_err)), "total": k * float(np.std(t_err))}
        else:  # early season: assume independent team errors
            out[stat] = {"margin": k * f.sd_team * 2 ** 0.5, "total": k * f.sd_team * 2 ** 0.5}
    return out


@dataclass
class MarginFit:
    home: float
    rest: float
    r: dict
    sd: float
    n_games: int

    def expect(self, home: str, away: str, home_b2b: bool = False, away_b2b: bool = False) -> float:
        return self.home + self.r.get(home, 0.0) - self.r.get(away, 0.0) + self.rest * (int(home_b2b) - int(away_b2b))


def fit_margin(games: list[dict], league: str, ref: datetime, current_season: str, rest: dict | None = None) -> MarginFit | None:
    """Who-wins model: home margin = home court + rating(home) - rating(away) (+ back-to-back difference).
    It gets its own settings because picking winners works best with less pull towards average
    than predicting totals does."""
    cfg = LEAGUES[league]
    P = cfg["p"]["margin"]
    rows = [g for g in games if g.get("status") == "final" and g.get("score") and g.get("date") and parse_iso(g["date"]) < ref]
    if len(rows) < 8:
        return None
    teams = sorted({g[s]["id"] for g in rows for s in ("home", "away")})
    ti = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    use_rest = cfg["b2b"] and rest is not None
    X = np.zeros((len(rows), 2 + n))
    y = np.zeros(len(rows))
    w = np.zeros(len(rows))
    for i, g in enumerate(rows):
        age = (ref - parse_iso(g["date"])).total_seconds() / 86400
        w[i] = 0.5 ** (age / P["hl"]) * (1.0 if g.get("season") == current_season else P["prev"])
        X[i, 0] = 1.0
        if use_rest:
            X[i, 1] = int(bool(rest.get((g["id"], g["home"]["id"])))) - int(bool(rest.get((g["id"], g["away"]["id"]))))
        X[i, 2 + ti[g["home"]["id"]]] += 1.0
        X[i, 2 + ti[g["away"]["id"]]] -= 1.0
        y[i] = g["score"]["home"] - g["score"]["away"]
    L = np.zeros(2 + n)
    L[2:] = P["lam"]
    if not use_rest:
        L[1] = 1e6
    b = np.linalg.solve(X.T @ (X * w[:, None]) + np.diag(L), X.T @ (w * y))
    r = b[2:] - b[2:].mean()
    res = y - X @ b
    cur = np.array([g.get("season") == current_season for g in rows])
    rr, ww = (res[cur], w[cur]) if cur.sum() >= 20 else (res, w)
    sd = float(np.sqrt(np.average(rr ** 2, weights=ww))) * P["sd"]
    return MarginFit(home=float(b[0]), rest=float(b[1]) if use_rest else 0.0, r={t: float(r[i]) for t, i in ti.items()},
                     sd=sd, n_games=len(rows))
