"""Bets that work against each other in the same game, measured on real games.

Correlations between a player's results once our expectation is taken out (2025-26 walk-forward):
  same player: points-threes +0.66, points-rebounds +0.30, rebounds-assists +0.22, points-assists +0.21
  team-mates: about 0 (NBA -0.00, EuroLeague -0.05)  -> no conflict worth flagging
  player's points vs the game's total points: +0.15
Two bets conflict when a good outcome for one makes the other less likely. Their chance together
is worked out with a normal approximation and compared with what it would be if they were unrelated.
"""
from __future__ import annotations

import math

from model.props import COMBOS

RHO = {"nba": {("pts", "reb"): 0.30, ("pts", "ast"): 0.21, ("reb", "ast"): 0.22, ("pts", "fg3m"): 0.66,
               ("reb", "fg3m"): 0.12, ("ast", "fg3m"): 0.11},
       "euroliga": {("pts", "reb"): 0.30, ("pts", "ast"): 0.17, ("reb", "ast"): 0.18, ("pts", "fg3m"): 0.65,
                    ("reb", "fg3m"): 0.12, ("ast", "fg3m"): 0.12}}
RHO["acb"] = RHO["euroliga"]
RHO_GAME_PTS = {"nba": 0.14, "euroliga": 0.16, "acb": 0.16}
MIN_DROP = 0.02  # flag when together they are at least 2 points below "unrelated"


def _phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def _inv_phi(p):
    p = min(max(p, 1e-9), 1 - 1e-9)
    lo, hi = -9.0, 9.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if _phi(mid) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def both(p1: float, p2: float, rho: float) -> float:
    """P(A and B) for events with chances p1, p2 whose underlying normals correlate rho."""
    h, k = _inv_phi(p1), _inv_phi(p2)
    rho = max(-0.999, min(0.999, rho))
    n = 40
    tot = 0.0
    for i in range(n + 1):  # Simpson's rule on Plackett's identity
        r = rho * i / n
        w = 1 if i in (0, n) else (4 if i % 2 else 2)
        tot += w * math.exp(-(h * h - 2 * h * k * r + k * k) / (2 * (1 - r * r))) / math.sqrt(1 - r * r)
    return min(p1, p2, max(0.0, p1 * p2 + tot * (rho / n / 3) / (2 * math.pi)))


def _parts(k):
    return COMBOS.get(k, [k])


def stat_corr(league: str, k1: str, k2: str, mu: dict, alpha: dict) -> float:
    """Correlation between two (possibly combined) stats of the same player."""
    R = RHO.get(league, RHO["nba"])
    var = {s: mu[s] + alpha[s] * mu[s] ** 2 for s in ("pts", "reb", "ast", "fg3m")}

    def cov(a, b):
        if a == b:
            return var[a]
        r = R.get((a, b), R.get((b, a), 0.0))
        return r * math.sqrt(var[a] * var[b])

    A, B = _parts(k1), _parts(k2)
    c = sum(cov(a, b) for a in A for b in B)
    va = sum(cov(a, b) for a in A for b in A)
    vb = sum(cov(a, b) for a in B for b in B)
    return c / math.sqrt(va * vb) if va > 0 and vb > 0 else 0.0


def _label(c):
    if c.get("stat_team"):
        return f"game {'over' if c['side'] == 'over' else 'under'} {c['line']} pts"
    d = c.get("dir", "over")
    num = f"{math.ceil(c['line'])}+" if d == "over" else f"{math.floor(c['line'])} or fewer"
    return f"{num} {c['stat']}"


def _pick(a, b):
    """Which of two conflicting bets is better on its own: higher chance, then safest, then 'X+'."""
    ka = (a["p"], bool(a.get("safe")), a.get("dir", "over") == "over")
    kb = (b["p"], bool(b.get("safe")), b.get("dir", "over") == "over")
    return a if ka >= kb else b


def find(pred: dict, league: str, max_items: int = 8) -> list[dict]:
    calls = pred.get("player_calls") or []
    by_player = {}
    for c in calls:
        by_player.setdefault(c["pid"], []).append(c)
    pinfo = {p["id"]: p for side in ("home", "away") for p in (pred.get("players") or {}).get(side, [])}
    out = []
    for pid, cs in by_player.items():
        p = pinfo.get(pid)
        if not p:
            continue
        mu = {s: p["stats"][s]["mu"] for s in ("pts", "reb", "ast", "fg3m")}
        alpha = {s: p["stats"][s]["alpha"] for s in ("pts", "reb", "ast", "fg3m")}
        best = None
        for i in range(len(cs)):
            for j in range(i + 1, len(cs)):
                a, b = cs[i], cs[j]
                if a.get("dir", "over") == b.get("dir", "over"):
                    continue  # same direction on the same player: they go together, no conflict
                if a["stat"] == b["stat"]:
                    continue  # "11+" and "28 or fewer" of the same stat is just a range, not a conflict
                rho = -stat_corr(league, a["stat"], b["stat"], mu, alpha)
                tog = both(a["p"], b["p"], rho)
                drop = a["p"] * b["p"] - tog
                if drop >= MIN_DROP and (best is None or drop > best["drop"]):
                    best = {"kind": "same_player", "who": a["name"], "a": a, "b": b, "together": round(tog, 3),
                            "unrelated": round(a["p"] * b["p"], 3), "drop": round(drop, 3)}
        if best:
            out.append(best)
    # player points vs the game's total points call
    tc = (pred.get("stats") or {}).get("pts", {}).get("call")
    if tc:
        team_call = {"stat_team": True, "side": tc["side"], "line": tc["line"], "p": tc["p"], "dir": tc["side"]}
        for c in calls:
            if c["stat"] not in ("pts", "pra", "pr", "pa"):
                continue
            rho = RHO_GAME_PTS.get(league, 0.15) * (1 if c.get("dir", "over") == tc["side"] else -1)
            if rho >= 0:
                continue
            tog = both(c["p"], tc["p"], rho)
            drop = c["p"] * tc["p"] - tog
            if drop >= MIN_DROP:
                out.append({"kind": "player_vs_game", "who": c["name"], "a": c, "b": team_call, "together": round(tog, 3),
                            "unrelated": round(c["p"] * tc["p"], 3), "drop": round(drop, 3)})
    out.sort(key=lambda x: -x["drop"])
    for x in out:
        x["a_label"], x["b_label"] = _label(x["a"]), _label(x["b"])
        pick = _pick(x["a"], x["b"])
        x["pick"] = "a" if pick is x["a"] else "b"
        x["a"] = {k: x["a"].get(k) for k in ("name", "stat", "dir", "line", "p", "safe")}
        x["b"] = {k: x["b"].get(k) for k in ("name", "stat", "dir", "line", "p", "safe", "stat_team")}
    return out[:max_items]
