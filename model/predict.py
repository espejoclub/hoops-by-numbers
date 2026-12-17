"""Estimate for one game: win chance, expected numbers per stat, lines, calls and the 'why'."""
from __future__ import annotations

import math
from datetime import datetime

from model.players import player_table, team_logs
from model.props import team_props
from model.ratings import LEAGUES, Fit
from pipeline.common import STAT_NAMES, STATS, iso, now_utc

MODEL_VERSION = "1.3"
LINE_STEP = {"pts": 5, "reb": 3, "ast": 3, "fg3m": 2}
CALL_MIN = 0.85  # a call is only shown when its chance is at least 85%
# rule of thumb for a missing player (part of his production is replaced by team-mates)
OUT_KEEP = {"pts": 0.35, "reb": 0.40, "ast": 0.40, "fg3m": 0.40}


def phi(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def p_over(line: float, mean: float, sd: float) -> float:
    return 1 - phi((line - mean) / sd) if sd > 0 else float(mean > line)


def show_lines(mean: float, sd: float, step: float) -> list[dict]:
    centre = math.floor(mean) + 0.5
    return [{"line": round(centre + k * step, 1), "over": round(p_over(centre + k * step, mean, sd), 3)}
            for k in (-2, -1, 0, 1, 2)]


def pick_call(mean: float, sd: float, league_avg: float, step: float) -> dict | None:
    """Over if the game is expected above a usual game, under otherwise; tightest line with >= CALL_MIN."""
    side = "over" if mean >= league_avg else "under"
    z = 1.0364  # P(Z > 1.0364) = 0.15, a starting point near the 85% line
    if side == "over":
        line = math.floor(mean - z * sd) - 0.5
        while p_over(line + 1, mean, sd) >= CALL_MIN:
            line += 1
        p = p_over(line, mean, sd)
    else:
        line = math.ceil(mean + z * sd) + 0.5
        while 1 - p_over(line - 1, mean, sd) >= CALL_MIN:
            line -= 1
        p = 1 - p_over(line, mean, sd)
    if p < CALL_MIN:
        return None
    return {"side": side, "line": line, "p": round(p, 3)}


def season_avgs(games: list[dict], season: str, before: str | None = None) -> dict:
    tot = {k: [] for k in STATS}
    for g in games:
        if g.get("status") == "final" and g.get("box") and g.get("season") == season and (not before or g["date"] < before):
            for k in STATS:
                h, a = g["box"]["home"].get(k), g["box"]["away"].get(k)
                if h is not None and a is not None:
                    tot[k].append(h + a)
    return {k: (sum(v) / len(v) if v else None) for k, v in tot.items()}


def team_season_avg(logs: list[dict], games_by_id: dict, team: str) -> dict:
    vals = {k: [] for k in STATS}
    for lg in logs:
        g = games_by_id[lg["game"]]
        side = "home" if g["home"]["id"] == team else "away"
        for k in STATS:
            v = (g.get("box") or {}).get(side, {}).get(k)
            if v is not None:
                vals[k].append(v)
    return {k: (sum(v) / len(v) if v else None) for k, v in vals.items()}


def form(games: list[dict], team: str, before: str, n: int = 5) -> dict:
    res = []
    for g in sorted(games, key=lambda g: g.get("date") or ""):
        if g.get("status") != "final" or not g.get("score") or g["date"] >= before:
            continue
        for side, opp in (("home", "away"), ("away", "home")):
            if g[side]["id"] == team:
                diff = g["score"][side] - g["score"][opp]
                res.append({"r": "W" if diff > 0 else "L", "diff": diff, "opp": g[opp]["short"],
                            "home": side == "home", "game": g["id"]})
    last = res[-n:]
    return {"str": "".join(r["r"] for r in last), "net": round(sum(r["diff"] for r in last) / len(last), 1) if last else None,
            "games": last}


def out_adjust(out_list: list[dict], table: list[dict]) -> tuple[dict, list[dict]]:
    """Effect on the team's numbers of players listed out. Players who already missed most of the last
    10 games count for half, because the ratings have partly seen the team without them."""
    by = {p["id"]: p for p in table}
    delta = {k: 0.0 for k in STATS}
    used = []
    for o in out_list:
        p = by.get(o["id"])
        if not p or p["season"]["min"] < 12 or o.get("status") != "Out":
            used.append({**o, "effect": None})
            continue
        w = 0.5 if p["missed_recent"] >= 5 else 1.0
        eff = {k: -OUT_KEEP[k] * p["season"][k] * w for k in STATS}
        for k in STATS:
            delta[k] += eff[k]
        used.append({**o, "effect": {k: round(v, 1) for k, v in eff.items()},
                     "season": p["season"], "half": w < 1})
    return delta, used


def why(stat: str, side_name: dict, exp: dict, avg_total: float | None, adj: dict, fit: Fit, call: dict | None) -> list[str]:
    nm = STAT_NAMES[stat].lower()
    out = []
    for side in ("home", "away"):
        p = exp[side]["parts"]
        att, dfn = p["attack"], p["opp_defence"]
        bits = []
        if abs(att) >= 0.1 * fit.sd_team:
            bits.append(f"their offence produces {abs(att):.1f} {'more' if att > 0 else 'fewer'} than average")
        if abs(dfn) >= 0.1 * fit.sd_team:
            bits.append(f"the opposing defence allows {abs(dfn):.1f} {'more' if dfn > 0 else 'fewer'} than average")
        if p["home"]:
            bits.append(f"home court adds {p['home']:+.1f}")
        if p["fatigue"]:
            bits.append(f"fatigue (back-to-back games) moves it {p['fatigue']:+.1f}")
        txt = f"{side_name[side]}: {exp[side]['value']:.1f} {nm} expected"
        if bits:
            txt += " (" + "; ".join(bits) + ")"
        out.append(txt + ".")
    for side in ("home", "away"):
        if abs(adj.get(side, 0)) >= 0.05:
            out.append(f"{side_name[side]} absences: {adj[side]:+.1f} {nm}.")
    tot = exp["home"]["value"] + exp["away"]["value"] + adj.get("home", 0) + adj.get("away", 0)
    if avg_total:
        diff = tot - avg_total
        out.append(f"In total, {tot:.1f}: {abs(diff):.1f} {'above' if diff >= 0 else 'below'} a typical game in this league ({avg_total:.1f}).")
    if call:
        out.append(f"Call: {'over' if call['side'] == 'over' else 'under'} {call['line']} ({call['p'] * 100:.0f}% chance).")
    else:
        out.append("No line reaches 85%, so there is no call for this stat.")
    return out


def predict_game(g: dict, games: list[dict], fits: dict, spreads: dict, rest: dict, current_season: str,
                 out: dict | None = None, ref: datetime | None = None, index=None) -> dict | None:
    lg = g["league"]
    if not fits.get("pts"):
        return None
    ref = ref or now_utc()
    games_by_id = {x["id"]: x for x in games}
    h, a = g["home"]["id"], g["away"]["id"]
    rb = rest if LEAGUES[lg]["b2b"] else {}
    b2b = {"home": bool(rb.get((g["id"], h))), "away": bool(rb.get((g["id"], a)))}
    names = {"home": g["home"]["short"], "away": g["away"]["short"]}
    avgs = season_avgs(games, current_season, before=g["date"])

    logs = {s: team_logs(games, g[s]["id"], current_season, before=g["date"]) for s in ("home", "away")}
    tables = {s: player_table(logs[s]) for s in ("home", "away")}
    team_avg = {s: team_season_avg(logs[s], games_by_id, g[s]["id"]) for s in ("home", "away")}
    out = out or {"home": [], "away": []}
    out_delta, out_used = {}, {}
    for s in ("home", "away"):
        out_delta[s], out_used[s] = out_adjust(out.get(s, []), tables[s])

    stats = {}
    for k in STATS:
        f: Fit | None = fits.get(k)
        if not f:
            continue
        exp = {
            "home": f.expect(h, a, True, b2b["home"], b2b["away"]),
            "away": f.expect(a, h, False, b2b["away"], b2b["home"]),
        }
        adj = {s: out_delta[s][k] for s in ("home", "away")}
        hv, av = exp["home"]["value"] + adj["home"], exp["away"]["value"] + adj["away"]
        sp = spreads.get(k) or {"margin": f.sd_team * 1.5, "total": f.sd_team * 1.5}
        total = hv + av
        league_total = avgs.get(k) or 2 * f.mu
        call = pick_call(total, sp["total"], league_total, LINE_STEP[k])
        stats[k] = {
            "home": round(hv, 1), "away": round(av, 1), "total": round(total, 1),
            "sd_total": round(sp["total"], 2), "sd_margin": round(sp["margin"], 2),
            "parts": {s: {kk: round(vv, 2) for kk, vv in exp[s]["parts"].items()} for s in ("home", "away")},
            "out": {s: round(adj[s], 2) for s in ("home", "away")},
            "league_total": round(league_total, 1),
            "season_avg": {s: (round(team_avg[s][k], 1) if team_avg[s][k] is not None else None) for s in ("home", "away")},
            "lines": show_lines(total, sp["total"], LINE_STEP[k]),
            "call": call,
            "why": why(k, names, exp, league_total, adj, f, call),
        }

    P = stats["pts"]
    M = fits.get("margin")
    if M:
        # who-wins model; the points split follows it so the score, margin and chance agree
        margin = M.expect(h, a, b2b["home"], b2b["away"]) + P["out"]["home"] - P["out"]["away"]
        sd_m = M.sd
        shift = (margin - (P["home"] - P["away"])) / 2
        P["home"], P["away"] = round(P["home"] + shift, 1), round(P["away"] - shift, 1)
        P["margin_adj"] = {"home": round(shift, 2), "away": round(-shift, 2)}
        P["sd_margin"] = round(sd_m, 2)
    else:
        margin = P["home"] - P["away"]
        sd_m = P["sd_margin"]
    p_home = phi(margin / sd_m) if sd_m else 0.5
    spread_line = math.floor(abs(margin)) + 0.5
    fav = "home" if margin >= 0 else "away"
    p_cover = p_over(spread_line, abs(margin), sd_m)

    out_ids = {sd: {o["id"] for o in out_used[sd]} for sd in ("home", "away")}
    players, player_calls = {"home": [], "away": []}, []
    if index is not None:
        for sd, op in (("home", "away"), ("away", "home")):
            players[sd] = team_props(index, lg, fits, g[sd]["id"], g[op]["id"], g["date"], current_season, out_ids[sd])
            for p in players[sd]:
                for k, st in p["stats"].items():
                    for d, c in (("over", st["call"]), ("under", st.get("under"))):
                        if c:
                            player_calls.append({"pid": p["id"], "name": p["name"], "side": sd, "stat": k, "dir": d,
                                                 "line": c["line"], "p": c["p"], "mu": st["mu"]})

    calls = []
    if max(p_home, 1 - p_home) >= CALL_MIN:  # the winner is a call only when the favourite reaches the same bar
        calls.append({"stat": "win", "pick": "home" if p_home >= 0.5 else "away", "p": round(max(p_home, 1 - p_home), 3)})
    for k in STATS:
        if k in stats and stats[k]["call"]:
            calls.append({"stat": k, **stats[k]["call"]})

    return {
        "id": g["id"], "league": lg, "date": g["date"], "made_at": iso(ref), "model": MODEL_VERSION,
        "home": g["home"]["id"], "away": g["away"]["id"],
        "win": {"home": round(p_home, 3), "away": round(1 - p_home, 3)},
        "margin": {"mean": round(margin, 1), "sd": round(sd_m, 2)},
        "spread": {"fav": fav, "line": spread_line, "p": round(p_cover, 3)},
        "score": {"home": round(P["home"]), "away": round(P["away"])},
        "stats": stats,
        "rest": b2b if LEAGUES[lg]["b2b"] else None,
        "out": out_used,
        "form": {s: form(games, g[s]["id"], g["date"]) for s in ("home", "away")},
        "fit": {"home_adv": round((M or fits["pts"]).home, 2), "b2b": round((M or fits["pts"]).rest, 2),
                "n_games": fits["pts"].n_games},
        "players": players,
        "player_calls": player_calls,
        "calls": calls,
    }
