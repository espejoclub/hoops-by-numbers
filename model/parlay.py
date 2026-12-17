"""A suggested 4- and 5-leg combination per game.

Legs are "X or more" player milestones that bookmakers usually offer (points 10+, rebounds 4+, assists 4+,
threes 2+, combined 15+, rebounds+assists 6+), with at least an 85% chance, one per player. Team-mates'
results are nearly unrelated once our expectations are taken out (measured -0.00 NBA, -0.05 EuroLeague),
so the chance of the whole combination is the product of the legs. Preference: ⭐ safest (chance 90%+,
25+ expected minutes, met it in all of his last 10), then higher chance; at most 3 legs per team.
"""
from __future__ import annotations

from model.props import value

MIN_X = {"nba": {"pts": 10, "reb": 4, "ast": 4, "fg3m": 2, "pra": 15, "pr": 15, "pa": 15, "ra": 6},
         # European games have fewer points and players share minutes more: one milestone lower
         "euroliga": {"pts": 5, "reb": 2, "ast": 2, "fg3m": 1, "pra": 10, "pr": 10, "pa": 10, "ra": 4}}
MIN_X["acb"] = MIN_X["euroliga"]
CALL_MIN = 0.85


def _best_leg(p: dict, side: str, league: str):
    """For each stat, the highest usual milestone he reaches with 85%+; then the most reliable of those."""
    best = None
    mins = MIN_X.get(league, MIN_X["nba"])
    last = p.get("last10") or []
    for k, st in (p.get("stats") or {}).items():
        top = None
        for m in st.get("ms") or []:
            if m["x"] >= mins.get(k, 1) and CALL_MIN <= m["p"] < 0.999:
                top = m  # milestones go up, so the last one that qualifies is the highest
        if not top:
            continue
        safe = (top["p"] >= 0.90 and p.get("min", 0) >= 25 and len(last) == 10
                and all(value(g, k) >= top["x"] for g in last))
        key = (safe, top["p"])
        if best is None or key > best[0]:
            best = (key, {"pid": p["id"], "name": p["name"], "side": side, "stat": k, "line": top["x"] - 0.5,
                          "p": top["p"], "safe": safe})
    return best[1] if best else None


def build(pred: dict, sizes=(4, 5)) -> list[dict]:
    cands = []
    for side in ("home", "away"):
        for p in (pred.get("players") or {}).get(side, []):
            leg = _best_leg(p, side, pred.get("league", "nba"))
            if leg:
                cands.append(leg)
    cands.sort(key=lambda c: (not c["safe"], -c["p"]))
    legs, per_team = [], {"home": 0, "away": 0}
    for c in cands:
        if per_team[c["side"]] >= 3:
            continue
        legs.append(c)
        per_team[c["side"]] += 1
        if len(legs) == max(sizes):
            break
    out = []
    for n in sizes:
        if len(legs) >= n:
            pr = 1.0
            for c in legs[:n]:
                pr *= c["p"]
            out.append({"n": n, "p": round(pr, 3), "fair_odds": round(1 / pr, 2), "legs": legs[:n]})
    return out
