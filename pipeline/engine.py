"""Fit, predict upcoming games, freeze estimates at tip-off and score them after the game."""
from __future__ import annotations

import math
from datetime import datetime, timedelta

from model.predict import predict_game
from model.live import apply_live
from model.props import ALL as PROP_STATS, Index, value as prop_value
from model.ratings import LEAGUES, fit_margin, fit_stat, game_spread, rest_flags
from pipeline.common import DATA, STATS, iso, log, now_utc, parse_iso, read_json, season_label, current_season_start, write_json

PREDICT_DAYS = 14


def pred_path(league, gid):
    """Committed estimate (team numbers and calls): the record that proves it existed before the game."""
    return DATA / "predictions" / league / f"{gid}.json"


def live_path(league, gid):
    """Full estimate with every player's table: rebuilt on each update for the site, not committed."""
    return DATA / "live" / league / f"{gid}.json"


def inplay_path(league, gid):
    """In-game estimate for a game in progress: shown on the site, never committed or scored."""
    return DATA / "live" / league / f"{gid}.inplay.json"


def slim(pred: dict) -> dict:
    return {k: v for k, v in pred.items() if k != "players"}


def write_pred(league: str, pred: dict) -> bool:
    """Write the committed version only when something other than the time stamp changed."""
    import json
    write_json(live_path(league, pred["id"]), pred, compact=True)
    new = slim(pred)
    old = read_json(pred_path(league, pred["id"]))
    if old and not old.get("frozen"):
        a = {k: v for k, v in old.items() if k != "made_at"}
        b = {k: v for k, v in new.items() if k != "made_at"}
        if json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True):
            return False
    write_json(pred_path(league, pred["id"]), new, compact=True)
    return True


def fit_league(games: list[dict], league: str, ref: datetime, season: str):
    rest = rest_flags(games)
    fits = {k: fit_stat(games, k, league, ref, season, rest) for k in STATS}
    spreads = game_spread(games, fits, ref, season, rest, league)
    fits["margin"] = fit_margin(games, league, ref, season, rest)
    return fits, spreads, rest


def predict_upcoming(league: str, store: dict, ref: datetime | None = None) -> dict:
    """Write/refresh estimates for games in the next PREDICT_DAYS; freeze the ones that have started."""
    ref = ref or now_utc()
    games = list(store.values())
    season = season_label(current_season_start(ref))
    fits, spreads, rest = fit_league(games, league, ref, season)
    fits["blend"] = read_json(DATA / "blend" / f"{league}.json")
    index = Index(games)
    made = frozen = 0
    for g in games:
        if not g.get("date"):
            continue
        p = pred_path(league, g["id"])
        old = read_json(p)
        start = parse_iso(g["date"])
        if old and "players" in old:  # older, larger format: keep only what the record needs
            old = slim(old)
            write_json(p, old, compact=True)
        if old and not old.get("frozen") and (start <= ref or g["status"] != "scheduled"):
            old["frozen"] = True
            old["frozen_at"] = iso(ref)
            write_json(p, old, compact=True)
            frozen += 1
        if g["status"] == "live" and g.get("live"):
            # rebuild the pre-game picture from data before tip-off, then add what has happened
            try:
                base = predict_game(g, games, fits, spreads, rest, season, out=g.get("out"),
                                    ref=start, index=index)
                if base:
                    write_json(inplay_path(league, g["id"]), apply_live(base, g, ref), compact=True)
            except Exception as e:
                log(league, "in-game update", g["id"], "failed:", repr(e))
            continue
        if old and old.get("frozen"):
            continue
        if g["status"] != "scheduled" or not (ref < start <= ref + timedelta(days=PREDICT_DAYS)):
            continue
        if league == "acb" and not g.get("time_known"):
            pass  # still estimated; the page notes that the tip-off time is not confirmed
        pred = predict_game(g, games, fits, spreads, rest, season, out=g.get("out"), ref=ref, index=index)
        if pred:
            made += write_pred(league, pred)
    log(league, f"estimates: {made} changed, {frozen} frozen")
    return {"fits": fits, "spreads": spreads, "rest": rest, "season": season}


def score(pred: dict, g: dict, baseline: dict) -> dict | None:
    """Compare a frozen estimate with the result."""
    if not g.get("score") or not g.get("box"):
        return None
    sh, sa = g["score"]["home"], g["score"]["away"]
    if sh == sa:
        return None
    y = 1.0 if sh > sa else 0.0
    ph = pred["win"]["home"]
    out = {"id": g["id"], "date": g["date"], "league": g["league"],
           "home": g["home"]["short"], "away": g["away"]["short"], "score": [sh, sa],
           "win_ok": (ph >= 0.5) == (y == 1.0), "p_pick": max(ph, 1 - ph),
           "exp_margin": pred["margin"]["mean"], "sd_margin": pred["margin"]["sd"],
           "exp_total": pred["stats"]["pts"]["total"] if "pts" in pred["stats"] else None,
           "brier": round((ph - y) ** 2, 4), "base_brier": round((baseline["home_win"] - y) ** 2, 4),
           "stats": {}}
    for k in STATS:
        s = pred["stats"].get(k)
        bh, ba = g["box"]["home"].get(k), g["box"]["away"].get(k)
        if not s or bh is None or ba is None:
            continue
        actual = bh + ba
        out["stats"][k] = {"actual": actual, "exp": s["total"], "err": round(actual - s["total"], 1),
                           "base_err": round(actual - (baseline["totals"].get(k) or s["league_total"]), 1)}
    fav, line = pred["spread"]["fav"], pred["spread"]["line"]
    fav_margin = (sh - sa) if fav == "home" else (sa - sh)
    out["spread_ok"] = fav_margin > line
    calls = []
    for c in pred.get("calls", []):
        if c["stat"] == "win":
            ok = (c["pick"] == "home") == (y == 1.0)
        else:
            st = out["stats"].get(c["stat"])
            if not st:
                continue
            ok = st["actual"] > c["line"] if c["side"] == "over" else st["actual"] < c["line"]
        calls.append({**c, "ok": ok})
    out["calls"] = calls
    out["calls_hit"] = sum(1 for c in calls if c["ok"])
    pcs = []
    for c in pred.get("player_calls", []):
        row = next((p for p in (g.get("players") or {}).get(c["side"], []) if p["id"] == c["pid"]), None)
        if row is None or row.get("min", 0) <= 0:
            pcs.append({**c, "ok": None})  # did not play: void, as bookmakers do
            continue
        v = prop_value(row, c["stat"])
        pcs.append({**c, "actual": v, "ok": v < c["line"] if c.get("dir") == "under" else v > c["line"]})
    out["player_calls"] = pcs
    rows = {p["id"]: p for sd in ("home", "away") for p in (g.get("players") or {}).get(sd, [])}
    pls = []
    for combo in pred.get("parlays") or []:
        res = []
        for leg in combo["legs"]:
            r = rows.get(leg["pid"])
            if r is None or r.get("min", 0) <= 0:
                continue  # leg void: player didn't play
            res.append((prop_value(r, leg["stat"]) > leg["line"], leg["p"]))
        if res:
            pp = 1.0
            for _, q in res:
                pp *= q
            pls.append({"n": combo["n"], "ok": all(x for x, _ in res), "p": round(pp, 3), "legs_live": len(res)})
    out["parlays"] = pls
    return out


def baseline_at(games: list[dict], when: str, season: str) -> dict:
    """What a plain average would have said before this game: home win rate and average totals."""
    prev = [g for g in games if g.get("status") == "final" and g.get("box") and g.get("season") == season
            and g["date"] < when and g.get("score")]
    if len(prev) < 10:
        prev = [g for g in games if g.get("status") == "final" and g.get("box") and g["date"] < when and g.get("score")][-300:]
    hw = sum(1 for g in prev if g["score"]["home"] > g["score"]["away"]) / len(prev) if prev else 0.6
    totals = {}
    for k in STATS:
        v = [g["box"]["home"][k] + g["box"]["away"][k] for g in prev
             if g["box"]["home"].get(k) is not None and g["box"]["away"].get(k) is not None]
        totals[k] = sum(v) / len(v) if v else None
    return {"home_win": hw, "totals": totals}


def score_all(league: str, store: dict) -> list[dict]:
    games = list(store.values())
    results = []
    folder = DATA / "predictions" / league
    if not folder.exists():
        return results
    for p in sorted(folder.glob("*.json")):
        pred = read_json(p)
        if not pred or not pred.get("frozen"):
            continue
        g = store.get(pred["id"])
        if not g or g.get("status") != "final":
            continue
        r = score(pred, g, baseline_at(games, g["date"], g.get("season")))
        if r:
            results.append(r)
    write_json(DATA / "results" / f"{league}.json", results)
    return results


def summarize(results: list[dict]) -> dict | None:
    if not results:
        return None
    n = len(results)
    s = {"n": n,
         "win_acc": sum(r["win_ok"] for r in results) / n,
         "win_p": sum(r["p_pick"] for r in results) / n,
         "brier": sum(r["brier"] for r in results) / n,
         "base_brier": sum(r["base_brier"] for r in results) / n,
         "spread_acc": sum(r["spread_ok"] for r in results) / n,
         "stats": {}}
    for k in STATS:
        rr = [r["stats"][k] for r in results if k in r["stats"]]
        if rr:
            s["stats"][k] = {"n": len(rr), "mae": sum(abs(x["err"]) for x in rr) / len(rr),
                             "base_mae": sum(abs(x["base_err"]) for x in rr) / len(rr),
                             "bias": sum(x["err"] for x in rr) / len(rr)}
    calls = [c for r in results for c in r.get("calls", [])]
    if calls:
        s["calls"] = {"n": len(calls), "hit": sum(c["ok"] for c in calls) / len(calls),
                      "p": sum(c["p"] for c in calls) / len(calls), "by": {}}
        for st in ["win"] + STATS:
            cc = [c for c in calls if c["stat"] == st]
            if cc:
                s["calls"]["by"][st] = {"n": len(cc), "hit": sum(c["ok"] for c in cc) / len(cc),
                                        "p": sum(c["p"] for c in cc) / len(cc)}
    bins = []
    for lo in (0.5, 0.6, 0.7, 0.8, 0.9):
        rr = [r for r in results if lo <= r["p_pick"] < lo + 0.1 + (1e-9 if lo == 0.9 else 0)]
        if rr:
            bins.append({"lo": lo, "n": len(rr), "p": sum(r["p_pick"] for r in rr) / len(rr),
                         "hit": sum(r["win_ok"] for r in rr) / len(rr)})
    s["calib"] = bins
    for n in (4, 5):
        pl = [x for r in results for x in r.get("parlays", []) if x["n"] == n]
        if pl:
            s.setdefault("parlays", {})[str(n)] = {"n": len(pl), "hit": sum(x["ok"] for x in pl) / len(pl),
                                                  "p": sum(x["p"] for x in pl) / len(pl)}
    pcs = [c for r in results for c in r.get("player_calls", []) if c.get("ok") is not None]
    # compact form used by the season test: per game, {stat|dir|safe: [calls, void, hits, sum of chances]}
    for r in results:
        for key, (n, void, hits, sp) in (r.get("pc_agg") or {}).items():
            st, d, sf = key.split("|")
            for i in range(n):
                pcs.append({"stat": st, "dir": d, "safe": sf == "1", "ok": i < hits, "p": sp / n})
    if pcs:
        s["player_calls"] = {"n": len(pcs), "hit": sum(c["ok"] for c in pcs) / len(pcs),
                             "p": sum(c["p"] for c in pcs) / len(pcs),
                             "void": sum(1 for r in results for c in r.get("player_calls", []) if c.get("ok") is None)
                             + sum(v[1] for r in results for v in (r.get("pc_agg") or {}).values()),
                             "by": {}}
        safe = [c for c in pcs if c.get("safe")]
        if safe:
            s["player_calls"]["safe"] = {"n": len(safe), "hit": sum(c["ok"] for c in safe) / len(safe),
                                         "p": sum(c["p"] for c in safe) / len(safe)}
        for st in PROP_STATS:
            for d in ("over", "under"):
                cc = [c for c in pcs if c["stat"] == st and c.get("dir", "over") == d]
                if cc:
                    s["player_calls"]["by"][f"{st}|{d}"] = {"n": len(cc), "hit": sum(c["ok"] for c in cc) / len(cc),
                                                           "p": sum(c["p"] for c in cc) / len(cc)}
    return s


def backtest(league: str, store: dict, step_days: int = 7) -> list[dict] | None:
    """Walk-forward test on the last complete season: refit every week, estimate that week's games,
    score them. Same code as the live estimates; nothing from the future is used."""
    games = sorted((g for g in store.values() if g.get("date")), key=lambda g: g["date"])
    cur = current_season_start(now_utc())
    season = season_label(cur - 1)
    sg = [g for g in games if g.get("season") == season and g.get("status") == "final" and g.get("box")]
    if len(sg) < 100:
        return None
    start = parse_iso(sg[0]["date"]) + timedelta(days=21)
    end = parse_iso(sg[-1]["date"])
    index = Index(games)
    out, t = [], start
    while t <= end:
        fits, spreads, rest = fit_league(games, league, t, season)
        if fits.get("pts"):
            week = [g for g in sg if t <= parse_iso(g["date"]) < t + timedelta(days=step_days)]
            for g in week:
                pred = predict_game(g, games, fits, spreads, rest, season, ref=t, index=index)
                if pred:
                    r = score(pred, g, baseline_at(games, g["date"], season))
                    if r:
                        agg = {}
                        for c in r.pop("player_calls", []):
                            key = f'{c["stat"]}|{c.get("dir", "over")}|{int(bool(c.get("safe")))}'
                            a = agg.setdefault(key, [0, 0, 0, 0.0])  # calls, void, hits, sum of chances
                            if c["ok"] is None:
                                a[1] += 1
                            else:
                                a[0] += 1
                                a[2] += int(c["ok"])
                                a[3] = round(a[3] + c["p"], 3)
                        r["pc_agg"] = agg

                        out.append(r)
        t += timedelta(days=step_days)
    log(league, f"backtest on {season}: {len(out)} games")
    return out


def measure_blend(league: str, store: dict, bt_results: list[dict]) -> dict | None:
    """How much to trust the model vs the betting line, measured on last season's walk-forward estimates
    against the lines ESPN shows for the same games. Needs at least 200 games with a line."""
    rows = []
    for r in bt_results:
        g = store.get(r["id"]) or {}
        o = g.get("odds") or {}
        if o.get("margin") is None or o.get("total") is None or r.get("exp_total") is None:
            continue
        y = 1.0 if r["score"][0] > r["score"][1] else 0.0
        rows.append((r["exp_margin"], r.get("sd_margin") or 12.0, r["exp_total"], o["margin"], o["total"], y, r["score"][0] + r["score"][1]))
    if len(rows) < 200:
        return None
    import math
    phi = lambda x: 0.5 * (1 + math.erf(x / math.sqrt(2)))  # noqa: E731
    best_m = None
    for w in [i / 10 for i in range(11)]:
        for k in (0.7, 0.75, 0.8, 0.85, 0.9, 0.95, 1.0, 1.05):
            b = sum((phi((w * m + (1 - w) * mk) / (sd * k)) - y) ** 2 for m, sd, _, mk, _, y, _ in rows) / len(rows)
            if best_m is None or b < best_m[0]:
                best_m = (b, w, k)
    best_t = min(((sum(abs(w * t + (1 - w) * tk - a) for _, _, t, _, tk, _, a in rows) / len(rows), w)
                  for w in [i / 10 for i in range(11)]))
    model_only = sum((phi(m / sd) - y) ** 2 for m, sd, _, _, _, y, _ in rows) / len(rows)
    market_only = min(sum((phi(mk / (sd * k)) - y) ** 2 for _, sd, _, mk, _, y, _ in rows) / len(rows)
                      for k in (0.7, 0.75, 0.8, 0.85, 0.9, 0.95, 1.0, 1.05))
    out = {"n": len(rows), "w_margin": best_m[1], "sd_k": best_m[2], "w_total": best_t[1],
           "brier_model": round(model_only, 4), "brier_market": round(market_only, 4), "brier_blend": round(best_m[0], 4),
           "mae_total_model": round(sum(abs(t - a) for _, _, t, _, _, _, a in rows) / len(rows), 2),
           "mae_total_market": round(sum(abs(tk - a) for _, _, _, _, tk, _, a in rows) / len(rows), 2),
           "mae_total_blend": round(best_t[0], 2)}
    log(league, "blend with betting lines:", out)
    return out
