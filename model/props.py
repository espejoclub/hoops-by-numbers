"""Player estimates with probabilities (player props).

For each player and stat:
  expected = per-minute rate × expected minutes × opponent factor
  - per-minute rate: his games weighted towards recent ones (last season counts half), with a small
    pull towards the league rate so a few games don't decide it;
  - expected minutes: weighted towards his last few games;
  - opponent factor: how much the rival allows of that stat compared with an average team.
The spread around it is a negative binomial (a count distribution that allows more variation than
a Poisson), with the extra variation measured from real games for each league and stat.
"""
from __future__ import annotations

import math
from bisect import bisect_left
from collections import defaultdict

from pipeline.common import STATS

CALL_MIN = 0.85
COMBOS = {"pra": ["pts", "reb", "ast"], "pr": ["pts", "reb"], "pa": ["pts", "ast"], "ra": ["reb", "ast"]}
ALL = STATS + list(COMBOS)
MIN_LINE = {"pts": 4.5, "reb": 1.5, "ast": 1.5, "fg3m": 0.5, "pra": 9.5, "pr": 7.5, "pa": 7.5, "ra": 3.5}
LINE_STEP = {"pts": 2, "reb": 1, "ast": 1, "fg3m": 1, "pra": 2, "pr": 2, "pa": 2, "ra": 1}
# "X or more" thresholds shown for each player (the usual bookmaker milestones)
MILESTONES = {"pts": [5, 10, 15, 20, 25, 30, 35, 40], "reb": [2, 4, 6, 8, 10, 12, 14], "ast": [2, 4, 6, 8, 10, 12],
              "fg3m": [1, 2, 3, 4, 5, 6], "pra": [10, 15, 20, 25, 30, 35, 40, 45, 50],
              "pr": [10, 15, 20, 25, 30, 35, 40], "pa": [10, 15, 20, 25, 30, 35, 40], "ra": [4, 6, 8, 10, 12, 14, 16]}
RATE_HL = 15      # player games for the per-minute rate to lose half its weight
MIN_HL = 4        # player games for minutes to lose half their weight
PRIOR_MIN = 20    # pull towards league rate, in minutes
# extra variation (negative binomial alpha) per league and stat, measured on real games
ALPHA = {  # chosen so that calls said to be ~87% landed ~87% of the time in the walk-forward test
    "nba": {"pts": 0.19, "reb": 0.10, "ast": 0.07, "fg3m": 0.12},        # 2025-26, 21,341 player-games
    "euroliga": {"pts": 0.23, "reb": 0.10, "ast": 0.05, "fg3m": 0.15},   # 2025-26, 6,585 player-games
    "acb": {"pts": 0.22, "reb": 0.10, "ast": 0.10, "fg3m": 0.25},        # 2026-27 so far, 1,499 player-games
}
# combined stats (points+rebounds+assists etc.), measured the same way on the same games
for _lg, _a in {"nba": {"pra": 0.15, "pr": 0.15, "pa": 0.15, "ra": 0.07},
                "euroliga": {"pra": 0.21, "pr": 0.21, "pa": 0.21, "ra": 0.09},
                "acb": {"pra": 0.15, "pr": 0.18, "pa": 0.18, "ra": 0.11}}.items():
    ALPHA[_lg].update(_a)


def value(row: dict, k: str) -> float:
    """A stat or a combined stat from a box-score row."""
    return sum(row.get(x, 0) for x in COMBOS[k]) if k in COMBOS else row.get(k, 0)


# ---------- distribution ----------
def nb_cdf(k: int, mu: float, alpha: float) -> float:
    """P(Y <= k) for a negative binomial with mean mu and variance mu + alpha·mu²."""
    if k < 0:
        return 0.0
    if mu <= 0:
        return 1.0
    if alpha <= 1e-6:
        term = math.exp(-mu)
        s = term
        for y in range(1, k + 1):
            term *= mu / y
            s += term
        return min(1.0, s)
    r = 1.0 / alpha
    p = r / (r + mu)
    logp0 = r * math.log(p)
    term = math.exp(logp0)
    s = term
    for y in range(1, k + 1):
        term *= (y - 1 + r) / y * (1 - p)
        s += term
    return min(1.0, s)


def p_over(line: float, mu: float, alpha: float) -> float:
    """P(Y > line) for a .5 line."""
    return 1.0 - nb_cdf(int(math.floor(line)), mu, alpha)


def call_line(mu: float, alpha: float, stat: str) -> dict | None:
    """Highest .5 line he goes over with at least CALL_MIN chance."""
    best = None
    k = int(MIN_LINE[stat])
    while True:
        line = k + 0.5
        p = p_over(line, mu, alpha)
        if p < CALL_MIN:
            break
        best = {"line": line, "p": round(p, 3)}
        k += 1
    if best and best["line"] < MIN_LINE[stat]:
        return None
    return best


def under_line(mu: float, alpha: float, stat: str) -> dict | None:
    """Lowest .5 line he stays under with at least CALL_MIN chance."""
    line = max(MIN_LINE[stat], math.floor(mu) + 0.5)
    for _ in range(200):
        p = 1.0 - p_over(line, mu, alpha)
        if p >= CALL_MIN:
            return {"line": line, "p": round(p, 3)}
        line += 1
    return None


def lines_for(mu: float, alpha: float, stat: str) -> list[dict]:
    step = LINE_STEP[stat]
    centre = math.floor(mu) + 0.5
    out = []
    for i in (-2, -1, 0, 1, 2):
        line = centre + i * step
        if line < 0.5:
            continue
        out.append({"line": line, "over": round(p_over(line, mu, alpha), 3)})
    return out


# ---------- history index ----------
class Index:
    """Fast look-ups of team games and player appearances before a date."""

    def __init__(self, games: list[dict]):
        self.team_dates: dict[str, list[str]] = defaultdict(list)
        self.apps: dict[str, list[dict]] = defaultdict(list)
        self.league_rate: dict[str, dict[str, float]] = {}
        tot = defaultdict(lambda: defaultdict(float))
        for g in sorted((g for g in games if g.get("status") == "final" and g.get("players") and g.get("date")),
                        key=lambda g: g["date"]):
            for side in ("home", "away"):
                tid = g[side]["id"]
                self.team_dates[tid].append(g["date"])
                for p in g["players"][side]:
                    if p.get("min", 0) <= 0:
                        continue
                    self.apps[p["id"]].append({"date": g["date"], "season": g.get("season"), "team": tid,
                                               "min": p["min"], **{k: p.get(k, 0) for k in STATS},
                                               "name": p["name"]})
                    for k in STATS + ["min"]:
                        tot[g.get("season")][k] += p.get(k, 0)
        for season, t in tot.items():
            self.league_rate[season] = {k: t[k] / t["min"] for k in STATS} if t["min"] else {}
        self.app_dates = {pid: [a["date"] for a in apps] for pid, apps in self.apps.items()}
        self.team_players: dict[str, set] = defaultdict(set)
        for pid, apps in self.apps.items():
            for a in apps:
                self.team_players[a["team"]].add(pid)

    def before(self, pid: str, date: str) -> list[dict]:
        i = bisect_left(self.app_dates.get(pid, []), date)
        return self.apps.get(pid, [])[:i]

    def team_before(self, tid: str, date: str) -> list[str]:
        d = self.team_dates.get(tid, [])
        return d[:bisect_left(d, date)]


def roster_candidates(index: Index, tid: str, date: str, season: str, last_n: int = 3) -> list[str]:
    """Players likely to play: appeared for this team in at least one of its last `last_n` games
    this season, and at least 3 times this season."""
    tdates = [d for d in index.team_before(tid, date)]
    recent = set(tdates[-last_n:])
    out = []
    for pid in index.team_players.get(tid, ()):
        apps = index.before(pid, date)
        if not apps or apps[-1]["team"] != tid or apps[-1]["date"] not in recent:
            continue
        if sum(1 for a in apps if a["season"] == season and a["team"] == tid) < 3:
            continue
        out.append(pid)
    return out


def project(index: Index, pid: str, date: str, season: str, opp_factor: dict[str, float]) -> dict | None:
    apps = index.before(pid, date)
    cur = [a for a in apps if a["season"] == season]
    if len(cur) < 3:
        return None
    lr = index.league_rate.get(season) or next(iter(index.league_rate.values()))
    # per-minute rates, recent games weigh more, last season half
    num = {k: PRIOR_MIN * lr.get(k, 0) for k in STATS}
    den = float(PRIOR_MIN)
    n = len(apps)
    for i, a in enumerate(apps[-82:]):
        age = min(n, 82) - 1 - i
        w = 0.5 ** (age / RATE_HL) * (1.0 if a["season"] == season else 0.5)
        for k in STATS:
            num[k] += w * a[k]
        den += w * a["min"]
    rate = {k: num[k] / den for k in STATS}
    # minutes: his last games, recent first
    wsum = msum = 0.0
    last = cur[-10:]
    for i, a in enumerate(last):
        w = 0.5 ** ((len(last) - 1 - i) / MIN_HL)
        wsum += w
        msum += w * a["min"]
    mins = msum / wsum
    mu = {k: rate[k] * mins * opp_factor.get(k, 1.0) for k in STATS}
    return {"id": pid, "name": apps[-1]["name"], "min": round(mins, 1), "mu": mu, "rate": rate,
            "season_avg": {k: round(sum(a[k] for a in cur) / len(cur), 1) for k in STATS + ["min"]},
            "last10": [{k: a[k] for k in ["date", "min"] + STATS} for a in cur[-10:]], "gp": len(cur)}


def opp_factors(fits: dict, opp: str) -> dict[str, float]:
    """How much the rival allows of each stat compared with an average team (1.0 = average)."""
    out = {}
    for k in STATS:
        f = fits.get(k)
        if f and f.mu > 0:
            out[k] = max(0.85, min(1.15, 1 + f.dfn.get(opp, 0.0) / f.mu))
        else:
            out[k] = 1.0
    return out


# Measured on real games (walk-forward 2025-27):
# - team-mates of a missing player gain BOOST[k] × (his minutes share) × freed minutes × his rate
BOOST = {"nba": {"min": 0.27, "pts": 0.37, "reb": 0.28, "ast": 0.30, "fg3m": 0.30},
         "euroliga": {"min": 0.32, "pts": 0.33, "reb": 0.12, "ast": 0.51, "fg3m": 0.30},
         "acb": {"min": 0.32, "pts": 0.33, "reb": 0.12, "ast": 0.51, "fg3m": 0.30}}
# - NBA bench players get more in expected blowouts (starters' points barely change);
#   (expected margin threshold, multiplier for players projected 10-20 min)
BLOWOUT = {"nba": [(12, 1.14), (8, 1.05)]}


def blowout_factor(league: str, proj_min: float, exp_margin: float | None) -> float:
    if exp_margin is None or league not in BLOWOUT or proj_min >= 28:
        return 1.0
    for thr, mult in BLOWOUT[league]:
        if abs(exp_margin) >= thr:
            return mult if proj_min < 20 else 1 + (mult - 1) / 2
    return 1.0


def team_props(index: Index, league: str, fits: dict, tid: str, opp: str, date: str, season: str,
               out_ids: set[str] | None = None, max_players: int = 10, freed_min: float = 0.0,
               exp_margin: float | None = None, pts_scale: float = 1.0) -> list[dict]:
    of = opp_factors(fits, opp)
    bst = BOOST.get(league, BOOST["nba"])
    rows = []
    for pid in roster_candidates(index, tid, date, season):
        if out_ids and pid in out_ids:
            continue
        p = project(index, pid, date, season, of)
        if not p or p["min"] < 10:
            continue
        share = p["min"] / (240.0 if league == "nba" else 200.0)
        bf = blowout_factor(league, p["min"], exp_margin)
        p["min"] = round(p["min"] + bst["min"] * share * freed_min, 1)
        mus = {}
        for k in STATS:
            mu = (p["mu"][k] + bst[k] * share * freed_min * p["rate"][k]) * bf
            if k == "pts":
                mu *= max(0.9, min(1.1, pts_scale))  # follow the team total when the betting line moves it
            mus[k] = mu
        for k, parts in COMBOS.items():
            mus[k] = sum(mus[x] for x in parts)
        stats = {}
        for k in ALL:
            a = ALPHA[league][k]
            mu = mus[k]
            c = call_line(mu, a, k)
            hits = sum(1 for g in p["last10"] if value(g, k) > c["line"]) if c else None
            u = under_line(mu, a, k)
            u_hits = sum(1 for g in p["last10"] if value(g, k) < u["line"]) if u else None
            ms = [{"x": x, "p": round(p_over(x - 0.5, mu, a), 3)} for x in MILESTONES[k]]
            stats[k] = {"mu": round(mu, 2), "alpha": a, "call": c, "call_hits": hits, "under": u,
                        "under_hits": u_hits, "ms": ms}
        rows.append({"id": pid, "name": p["name"], "min": p["min"], "gp": p["gp"], "season": p["season_avg"],
                     "last10": p["last10"], "stats": stats})
    rows.sort(key=lambda r: -r["min"])
    return rows[:max_players]
