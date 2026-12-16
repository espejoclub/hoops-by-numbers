"""Player numbers: season and last-10 averages, and a simple projection for the next game."""
from __future__ import annotations

from collections import defaultdict

from pipeline.common import STATS


def team_logs(games: list[dict], team_id: str, season: str, before: str | None = None) -> list[dict]:
    """This season's finished games of a team, oldest first, each with that team's player rows."""
    out = []
    for g in sorted(games, key=lambda g: g.get("date") or ""):
        if g.get("status") != "final" or not g.get("players") or g.get("season") != season:
            continue
        if before and g["date"] >= before:
            continue
        for side in ("home", "away"):
            if g[side]["id"] == team_id:
                opp = "away" if side == "home" else "home"
                out.append({"game": g["id"], "date": g["date"], "rows": g["players"][side],
                            "team_pts": (g.get("box") or {}).get(side, {}).get("pts"),
                            "opp": g[opp]["short"], "home": side == "home"})
    return out


def _avg(rows, k):
    return sum(r[k] for r in rows) / len(rows) if rows else 0.0


def player_table(logs: list[dict], last_n: int = 10) -> list[dict]:
    """Per player: season and last-n averages, games, and how often he reached rounded lines."""
    by = defaultdict(list)
    names = {}
    for lg in logs:
        for r in lg["rows"]:
            by[r["id"]].append({**r, "date": lg["date"], "opp": lg["opp"]})
            names[r["id"]] = r["name"]
    recent_team = logs[-last_n:]
    recent_ids = {lg["game"] for lg in recent_team}
    out = []
    for pid, rows in by.items():
        last = [r for r in rows if any(r["date"] == lg["date"] for lg in recent_team)][-last_n:]
        # minutes over the team's last n games, counting the games he missed as 0
        min_recent = sum(r["min"] for r in last) / max(1, len(recent_team))
        rec = {"id": pid, "name": names[pid], "gp": len(rows), "gp_recent": len(last),
               "missed_recent": len(recent_ids) - len(last),
               "starts": sum(1 for r in rows if r.get("starter")),
               "min_recent": round(min_recent, 1),
               "season": {k: round(_avg(rows, k), 1) for k in STATS + ["min"]},
               "recent": {k: round(_avg(last, k), 1) for k in STATS + ["min"]} if last else None,
               "log": [{k: r[k] for k in ("date", "opp", "min", *STATS)} for r in last]}
        tot3a = sum(r.get("fg3a", 0) for r in rows)
        rec["fg3_pct"] = round(sum(r["fg3m"] for r in rows) / tot3a, 3) if tot3a else None
        out.append(rec)
    out.sort(key=lambda r: (-r["min_recent"], -r["season"]["min"]))
    return out


def project(table: list[dict], team_factor: dict[str, float], out_ids: set[str], n: int = 9) -> list[dict]:
    """Projection for the next game for the main rotation (players listed out are left off).

    projection = (60% last-10 + 40% season) × how the team's expected number for this game
    compares with its season average for that stat."""
    rows = []
    for p in table:
        if p["id"] in out_ids or not p["recent"] or p["gp_recent"] < 2:
            continue
        proj, lines = {}, {}
        for k in STATS:
            base = 0.6 * p["recent"][k] + 0.4 * p["season"][k]
            v = base * team_factor.get(k, 1.0)
            proj[k] = round(v, 1)
            line = int(v) + 0.5  # the .5 line nearest the projection, so it can't end level
            hits = sum(1 for g in p["log"] if g[k] > line)
            lines[k] = {"line": line, "hits": hits, "n": len(p["log"])}
        rows.append({**{k: p[k] for k in ("id", "name", "gp", "fg3_pct")},
                     "min": p["recent"]["min"], "season": p["season"], "recent": p["recent"],
                     "proj": proj, "lines": lines})
        if len(rows) >= n:
            break
    return rows
