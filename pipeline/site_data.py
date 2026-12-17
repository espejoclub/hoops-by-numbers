"""Write the JSON files the website reads (site/data/)."""
from __future__ import annotations

import shutil
from collections import defaultdict
from datetime import timedelta

from model.players import player_table, team_logs
from model.ratings import LEAGUES
from pipeline.common import (DATA, SITE_DATA, STATS, iso, now_utc, parse_iso, read_json, write_json)
from pipeline.engine import inplay_path, live_path, pred_path, summarize


def team_ref(t: dict) -> dict:
    return {k: t.get(k) for k in ("id", "name", "short", "abbr", "color", "logo")}


def card(g: dict, pred: dict | None, res: dict | None) -> dict:
    c = {"id": g["id"], "league": g["league"], "date": g["date"], "status": g["status"], "round": g.get("round"),
         "home": team_ref(g["home"]), "away": team_ref(g["away"]), "score": g.get("score")}
    if pred:
        c["win"] = pred["win"]
        c["exp"] = pred["score"]
        c["ncalls"] = len(pred.get("calls", []))
    if res:
        c["calls_hit"] = res["calls_hit"]
        c["ncalls"] = len(res["calls"])
    if pred and pred.get("live"):
        c["live"] = {k: pred["live"].get(k) for k in ("period", "clock", "share_played")}
    if g["league"] == "acb" and g["status"] == "scheduled" and not g.get("time_known"):
        c["time_tbc"] = True
    return c


def standings(games: list[dict], season: str) -> list[dict]:
    T = {}
    for g in sorted(games, key=lambda g: g["date"] or ""):
        if g.get("season") != season or g["status"] != "final" or not g.get("score"):
            continue
        for side, opp in (("home", "away"), ("away", "home")):
            t = T.setdefault(g[side]["id"], {"team": team_ref(g[side]), "w": 0, "l": 0, "pf": 0, "pa": 0,
                                             "hw": 0, "hl": 0, "aw": 0, "al": 0, "form": ""})
            pf, pa = g["score"][side], g["score"][opp]
            win = pf > pa
            t["w" if win else "l"] += 1
            t["pf"] += pf
            t["pa"] += pa
            t[("h" if side == "home" else "a") + ("w" if win else "l")] += 1
            t["form"] = (t["form"] + ("W" if win else "L"))[-5:]
    rows = []
    for t in T.values():
        gp = t["w"] + t["l"]
        rows.append({**t, "gp": gp, "pct": t["w"] / gp if gp else 0, "ppg": t["pf"] / gp, "oppg": t["pa"] / gp,
                     "net": (t["pf"] - t["pa"]) / gp})
    rows.sort(key=lambda r: (-r["pct"], -r["net"]))
    return rows


def team_avgs(games, season):
    acc = defaultdict(lambda: {"for": defaultdict(list), "against": defaultdict(list)})
    for g in games:
        if g.get("season") != season or g["status"] != "final" or not g.get("box"):
            continue
        for side, opp in (("home", "away"), ("away", "home")):
            for k in STATS:
                v, o = g["box"][side].get(k), g["box"][opp].get(k)
                if v is not None and o is not None:
                    acc[g[side]["id"]]["for"][k].append(v)
                    acc[g[side]["id"]]["against"][k].append(o)
    return {t: {w: {k: round(sum(v) / len(v), 1) for k, v in d[w].items() if v} for w in ("for", "against")}
            for t, d in acc.items()}


def leaders(games, season, n=10):
    by = defaultdict(lambda: {"gp": 0, "min": 0, **{k: 0 for k in STATS}})
    info = {}
    for g in games:
        if g.get("season") != season or g["status"] != "final" or not g.get("players"):
            continue
        for side in ("home", "away"):
            for p in g["players"][side]:
                b = by[p["id"]]
                b["gp"] += 1
                b["min"] += p["min"]
                for k in STATS:
                    b[k] += p.get(k, 0)
                info[p["id"]] = {"name": p["name"], "team": team_ref(g[side])}
    if not by:
        return {}
    max_gp = max(b["gp"] for b in by.values())
    qual = {pid: b for pid, b in by.items() if b["gp"] >= max(1, 0.5 * max_gp)}
    out = {}
    for k in STATS:
        top = sorted(qual.items(), key=lambda kv: -kv[1][k] / kv[1]["gp"])[:n]
        out[k] = [{**info[pid], "id": pid, "gp": b["gp"], "avg": round(b[k] / b["gp"], 1),
                   "min": round(b["min"] / b["gp"], 1)} for pid, b in top]
    return out


def build(stores: dict, league_state: dict, results: dict, backtests: dict) -> None:
    now = now_utc()
    out_dir = SITE_DATA
    for sub in ("match", "team"):
        shutil.rmtree(out_dir / sub, ignore_errors=True)
    home_up, home_res, search = [], [], {"teams": [], "matches": []}
    props = []
    meta = {"updated": iso(now), "leagues": {}}
    acc_all = {"leagues": {}, "overall": None, "backtest": {}}
    all_results = []

    for lg, store in stores.items():
        games = sorted((g for g in store.values() if g.get("date")), key=lambda g: g["date"])
        st = league_state.get(lg) or {}
        season = st.get("season")
        res_by = {r["id"]: r for r in results.get(lg, [])}
        all_results += results.get(lg, [])
        preds = {}
        for g in games:
            p = read_json(pred_path(lg, g["id"]))
            if p and not p.get("frozen"):
                p = read_json(live_path(lg, g["id"])) or p
            if g["status"] == "live":
                ip = read_json(inplay_path(lg, g["id"]))
                if ip:
                    p = ip
            if p:
                preds[g["id"]] = p
        table = standings(games, season)
        avgs = team_avgs(games, season)
        fits = st.get("fits") or {}
        ratings = []
        if fits.get("pts"):
            f = fits["pts"]
            for t in table:
                tid = t["team"]["id"]
                M = fits.get("margin")
                ratings.append({"team": t["team"], "att": round(f.att.get(tid, 0), 1), "def": round(f.dfn.get(tid, 0), 1),
                                "net": round(M.r.get(tid, 0), 1) if M else round(f.att.get(tid, 0) - f.dfn.get(tid, 0), 1)})
            ratings.sort(key=lambda r: -r["net"])
        upcoming = [g for g in games if (g["status"] == "live" and parse_iso(g["date"]) >= now - timedelta(hours=6))
                    or (g["status"] == "scheduled" and parse_iso(g["date"]) >= now - timedelta(hours=4)
                        and parse_iso(g["date"]) <= now + timedelta(days=14))]
        recent = [g for g in games if g["status"] == "final" and parse_iso(g["date"]) >= now - timedelta(days=30)]
        lname = LEAGUES[lg]["name"]
        meta["leagues"][lg] = {"name": lname, "season": season, "games": sum(1 for g in games if g["status"] == "final" and g.get("season") == season),
                               "teams": len(table), "home_adv": round((fits.get("margin") or fits["pts"]).home, 1) if fits.get("pts") else None,
                               "b2b": round((fits.get("margin") or fits["pts"]).rest, 1) if fits.get("pts") and LEAGUES[lg]["b2b"] else None,
                               "avg_total": None}
        tot = [g["box"]["home"]["pts"] + g["box"]["away"]["pts"] for g in games
               if g.get("season") == season and g["status"] == "final" and g.get("box") and g["box"]["home"].get("pts") is not None]
        if tot:
            meta["leagues"][lg]["avg_total"] = round(sum(tot) / len(tot), 1)
        write_json(out_dir / f"league-{lg}.json", {
            "league": lg, "name": lname, "season": season, "table": table, "ratings": ratings,
            "upcoming": [card(g, preds.get(g["id"]), None) for g in upcoming],
            "results": [card(g, preds.get(g["id"]), res_by.get(g["id"])) for g in reversed(recent)][:60],
            "leaders": leaders(games, season), "accuracy": summarize(results.get(lg, [])),
        }, compact=True)
        home_up += [card(g, preds.get(g["id"]), None) for g in upcoming if parse_iso(g["date"]) <= now + timedelta(days=3)]
        # in-play live info for cards
        for g in upcoming:
            p = preds.get(g["id"])
            if not p or g["status"] != "scheduled" or parse_iso(g["date"]) > now + timedelta(days=3):
                continue
            hits = {(pl["id"], k, d): st.get("call_hits" if d == "over" else "under_hits") for sd in ("home", "away")
                    for pl in p.get("players", {}).get(sd, []) for k, st in pl.get("stats", {}).items() for d in ("over", "under")}
            for c in p.get("player_calls", []):
                props.append({"game": g["id"], "date": g["date"], "league": lg, "time_tbc": lg == "acb" and not g.get("time_known"),
                              "home": g["home"]["short"], "away": g["away"]["short"], "team": g[c["side"]]["short"],
                              "player": c["name"], "stat": c["stat"], "dir": c.get("dir", "over"), "line": c["line"], "p": c["p"],
                              "mu": round(c["mu"], 1), "hits": hits.get((c["pid"], c["stat"], c.get("dir", "over"))),
                              "safe": bool(c.get("safe"))})
        home_res += [card(g, preds.get(g["id"]), res_by.get(g["id"])) for g in recent if parse_iso(g["date"]) >= now - timedelta(days=3)]

        # teams
        teams = {t["team"]["id"]: t for t in table}
        for g in games:
            for s in ("home", "away"):
                teams.setdefault(g[s]["id"], {"team": team_ref(g[s])})
        rank = {r["team"]["id"]: i + 1 for i, r in enumerate(ratings)}
        for tid, t in teams.items():
            logs = team_logs(games, tid, season)
            ptab = player_table(logs)
            tg = [g for g in games if tid in (g["home"]["id"], g["away"]["id"]) and g.get("season") == season]
            write_json(out_dir / "team" / f"{tid}.json", {
                "team": t["team"], "league": lg, "league_name": lname, "season": season,
                "record": {k: t.get(k) for k in ("w", "l", "gp", "pct", "ppg", "oppg", "net", "hw", "hl", "aw", "al", "form")} if "w" in t else None,
                "pos": next((i + 1 for i, r in enumerate(table) if r["team"]["id"] == tid), None),
                "rating": next((r for r in ratings if r["team"]["id"] == tid), None), "rank": rank.get(tid), "nteams": len(table),
                "avgs": avgs.get(tid), "league_avgs": {k: round((st.get("fits") or {}).get(k).mu, 1) for k in STATS if (st.get("fits") or {}).get(k)},
                "games": [card(g, preds.get(g["id"]), res_by.get(g["id"])) for g in tg],
                "players": [{k: p[k] for k in ("id", "name", "gp", "starts", "min_recent", "season", "recent", "fg3_pct")} for p in ptab],
            }, compact=True)
            search["teams"].append({"id": tid, "name": t["team"]["name"], "abbr": t["team"]["abbr"], "league": lg})

        # matches
        for g in games:
            if g.get("season") != season:
                continue
            pred = preds.get(g["id"])
            h2h = [card(x, None, None) for x in games if x["status"] == "final" and x.get("season") == season and x["id"] != g["id"]
                   and {x["home"]["id"], x["away"]["id"]} == {g["home"]["id"], g["away"]["id"]}]
            write_json(out_dir / "match" / f"{g['id']}.json", {
                "game": {k: g.get(k) for k in ("id", "league", "season", "date", "status", "round", "venue", "home", "away",
                                                "score", "box", "players", "time_known")},
                "league_name": lname, "prediction": pred, "result": res_by.get(g["id"]),
                "avgs": {"home": avgs.get(g["home"]["id"]), "away": avgs.get(g["away"]["id"])},
                "pos": {s: next((i + 1 for i, r in enumerate(table) if r["team"]["id"] == g[s]["id"]), None) for s in ("home", "away")},
                "records": {s: (lambda t: f"{t['w']}-{t['l']}" if t and "w" in t else None)(teams.get(g[s]["id"])) for s in ("home", "away")},
                "h2h": h2h,
            }, compact=True)
            if g in upcoming:
                search["matches"].append({"id": g["id"], "name": f"{g['home']['short']} - {g['away']['short']}",
                                          "date": g["date"], "league": lg})
        acc_all["leagues"][lg] = summarize(results.get(lg, []))
        bt = backtests.get(lg)
        if bt:
            acc_all["backtest"][lg] = {"season": bt["season"], **(summarize(bt["results"]) or {})}
    acc_all["overall"] = summarize(all_results)
    def slim(r):
        pcs = [c for c in r.get("player_calls", []) if c.get("ok") is not None]
        return {**{k: v for k, v in r.items() if k != "player_calls"}, "pc_hit": sum(c["ok"] for c in pcs), "pc_n": len(pcs)}
    acc_all["recent"] = [slim(r) for r in sorted(all_results, key=lambda r: r["date"], reverse=True)[:40]]
    home_up.sort(key=lambda c: c["date"])
    home_res.sort(key=lambda c: c["date"], reverse=True)
    write_json(out_dir / "home.json", {"upcoming": home_up, "results": home_res[:40]}, compact=True)
    props.sort(key=lambda c: (c["date"], c["game"], not c["safe"], -c["p"]))
    write_json(out_dir / "props.json", {"calls": props}, compact=True)
    write_json(out_dir / "search.json", search, compact=True)
    write_json(out_dir / "accuracy.json", acc_all, compact=True)
    write_json(out_dir / "meta.json", meta)
