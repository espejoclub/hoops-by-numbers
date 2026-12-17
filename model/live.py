"""In-game update: start from the pre-game estimate and add what has already happened.

final = what has happened so far + the pre-game expectation for the time that is left
spread = pre-game spread × √(share of the game left)

Only for showing while a game is on. The track record always scores the estimate frozen at tip-off.
"""
from __future__ import annotations

import copy
import math
from datetime import datetime

from model.predict import CALL_MIN, LINE_STEP, phi, pick_call, show_lines
from model.props import ALL, p_over, value


def _over_left(mu_left: float, a: float):
    """Highest number of extra units he gets with at least CALL_MIN chance (k means k+0.5 more)."""
    best = None
    for k in range(0, 200):
        p = p_over(k + 0.5, mu_left, a)
        if p < CALL_MIN:
            break
        best = (k, p)
    return best


def _under_left(mu_left: float, a: float):
    """Fewest extra units he stays at or below with at least CALL_MIN chance."""
    for k in range(0, 300):
        p = 1 - p_over(k + 0.5, mu_left, a)
        if p >= CALL_MIN:
            return (k, p)
    return None
from pipeline.common import STATS, parse_iso

GAME_MIN = {"nba": 48.0, "euroliga": 40.0, "acb": 40.0}
REAL_MIN = {"nba": 140.0, "euroliga": 115.0, "acb": 115.0}  # typical length of a game in real minutes


def _clock_min(c) -> float | None:
    if c is None:
        return None
    s = str(c).strip()
    try:
        if ":" in s:
            m, sec = s.split(":", 1)
            return int(m) + float(sec) / 60
        return float(s)
    except ValueError:
        return None


def elapsed_share(league: str, live: dict, start: str, now: datetime) -> float:
    """Share of the game already played (0-1), from quarter and clock, or from the time since tip-off."""
    q = GAME_MIN[league] / 4
    period, left = live.get("period"), _clock_min(live.get("clock"))
    if period and left is not None:
        if period <= 4:
            done = (period - 1) * q + (q - left)
        else:  # overtime: almost all of it is played
            done = GAME_MIN[league] - 0.5
        return max(0.0, min(0.995, done / GAME_MIN[league]))
    real = (now - parse_iso(start)).total_seconds() / 60
    return max(0.0, min(0.97, real / REAL_MIN[league]))


def apply_live(pre: dict, g: dict, now: datetime) -> dict:
    lv = g.get("live") or {}
    box, players = lv.get("box") or {}, lv.get("players") or {}
    f = elapsed_share(g["league"], lv, g["date"], now)
    r = 1.0 - f
    out = copy.deepcopy(pre)
    sc = g.get("score") or {"home": (box.get("home") or {}).get("pts", 0), "away": (box.get("away") or {}).get("pts", 0)}
    out["live"] = {"share_played": round(f, 3), "period": lv.get("period"), "clock": lv.get("clock"),
                   "score": sc, "at": now.strftime("%Y-%m-%dT%H:%M:%SZ")}
    # team numbers
    for k in STATS:
        s = out["stats"].get(k)
        if not s:
            continue
        cur = {side: ((box.get(side) or {}).get(k) or 0) for side in ("home", "away")}
        if k == "pts":
            cur = {"home": sc.get("home") or 0, "away": sc.get("away") or 0}
        s["home"] = round(cur["home"] + pre["stats"][k]["home"] * r, 1)
        s["away"] = round(cur["away"] + pre["stats"][k]["away"] * r, 1)
        s["total"] = round(s["home"] + s["away"], 1)
        s["sd_total"] = round(max(0.5, pre["stats"][k]["sd_total"] * math.sqrt(r)), 2)
        s["lines"] = show_lines(s["total"], s["sd_total"], LINE_STEP[k])
        s["call"] = pick_call(s["total"], s["sd_total"], s["league_total"], LINE_STEP[k])
        s["now"] = cur
        s["why"] = [f"Live: {cur['home']} - {cur['away']} so far with {r * 100:.0f}% of the game left; "
                    f"the rest is the pre-game expectation for the time that is left."]
    margin_now = (sc.get("home") or 0) - (sc.get("away") or 0)
    margin = margin_now + pre["margin"]["mean"] * r
    sd = max(0.3, pre["margin"]["sd"] * math.sqrt(r))
    ph = phi(margin / sd)
    out["win"] = {"home": round(ph, 3), "away": round(1 - ph, 3)}
    out["margin"] = {"mean": round(margin, 1), "sd": round(sd, 2)}
    out["score"] = {"home": round(out["stats"]["pts"]["home"]), "away": round(out["stats"]["pts"]["away"])}
    line = math.floor(abs(margin)) + 0.5
    fav = "home" if margin >= 0 else "away"
    out["spread"] = {"fav": fav, "line": line, "p": round(1 - phi((line - abs(margin)) / sd), 3)}
    calls = []
    if max(ph, 1 - ph) >= CALL_MIN:
        calls.append({"stat": "win", "pick": "home" if ph >= 0.5 else "away", "p": round(max(ph, 1 - ph), 3)})
    for k in STATS:
        if out["stats"].get(k, {}).get("call"):
            calls.append({"stat": k, **out["stats"][k]["call"]})
    out["calls"] = calls
    # players: what he has + his pre-game expectation for the time left
    pcs = []
    for side in ("home", "away"):
        now_rows = {p["id"]: p for p in players.get(side) or []}
        for p in out.get("players", {}).get(side, []):
            row = now_rows.get(p["id"], {})
            p["now"] = {k: value(row, k) for k in ALL} if row else {k: 0 for k in ALL}
            p["now"]["min"] = row.get("min", 0)
            for k in ALL:
                st = p["stats"][k]
                have = p["now"][k]
                mu_left = st["mu"] * r
                a = st["alpha"]
                st["mu"] = round(have + mu_left, 2)
                st["ms"] = [{"x": m["x"], "p": 1.0 if have >= m["x"] else round(p_over(m["x"] - 0.5 - have, mu_left, a), 3)}
                            for m in st["ms"]]
                c = _over_left(mu_left, a) if mu_left > 0 else None
                st["call"] = {"line": have + c[0] + 0.5, "p": round(c[1], 3)} if c else None
                u = _under_left(mu_left, a) if mu_left > 0 else None
                st["under"] = {"line": have + u[0] + 0.5, "p": round(u[1], 3)} if u else None
                st["call_hits"] = st["under_hits"] = None
                for d, cc in (("over", st["call"]), ("under", st["under"])):
                    if cc:
                        pcs.append({"pid": p["id"], "name": p["name"], "side": side, "stat": k, "dir": d,
                                    "line": cc["line"], "p": cc["p"], "mu": st["mu"], "safe": False})
    out["player_calls"] = pcs
    try:
        from model.conflicts import find
        out["conflicts"] = find(out, g["league"])
        from model.parlay import build
        out["parlays"] = build(out)
    except Exception:
        out["conflicts"] = []
    out["frozen"] = False
    return out
