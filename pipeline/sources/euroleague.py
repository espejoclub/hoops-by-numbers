"""EuroLeague from its official public API (game list + box score)."""
from __future__ import annotations

from pipeline.common import http_get, log, minutes, parse_iso, iso, season_label, to_int

GAMES = "https://api-live.euroleague.net/v2/competitions/E/seasons/E{y}/games"
BOX = "https://live.euroleague.net/api/Boxscore?gamecode={code}&seasoncode=E{y}"
HEADER = "https://live.euroleague.net/api/Header?gamecode={code}&seasoncode=E{y}"

LEAGUE = "euroliga"


def _club(side: dict) -> dict:
    c = side.get("club") or {}
    imgs = c.get("images") or {}
    return {
        "id": f"el-{c.get('code')}",
        "code": c.get("code"),
        "name": c.get("name") or c.get("editorialName") or c.get("code") or "?",
        "short": c.get("name") or c.get("editorialName") or c.get("code") or "?",  # names exactly as the source gives them
        "abbr": c.get("tvCode") or c.get("code") or "?",
        "color": None,
        "logo": imgs.get("crest"),
    }


def parse_games(js: dict, start_year: int) -> list[dict]:
    out = []
    for gm in js.get("data") or []:
        local, road = gm.get("local") or {}, gm.get("road") or {}
        if (local.get("club") or {}).get("isVirtual") or (road.get("club") or {}).get("isVirtual"):
            continue  # playoff placeholders ("Winner of ...")
        played = bool(gm.get("played"))
        status_txt = str(gm.get("gameStatus") or "").lower()
        status = "final" if played else ("live" if any(w in status_txt for w in ("live", "progress", "playing", "inplay")) else "scheduled")
        if "postpon" in status_txt or "cancel" in status_txt:
            status = "postponed"
        when = gm.get("utcDate") or gm.get("date")
        try:
            date = iso(parse_iso(when)) if when else None
        except ValueError:
            date = None
        phase = (gm.get("phaseType") or {}).get("name")
        rnd = gm.get("roundName") or (f"Round {gm.get('round')}" if gm.get("round") else None)
        if phase and "regular" not in phase.lower():
            rnd = phase
        g = {
            "id": f"el-{start_year}-{gm.get('gameCode')}",
            "src_id": str(gm.get("gameCode")),
            "league": LEAGUE,
            "season": season_label(start_year),
            "season_year": start_year,
            "date": date,
            "status": status,
            "round": rnd,
            "venue": (gm.get("venue") or {}).get("name"),
            "home": _club(local),
            "away": _club(road),
            "score": {"home": to_int(local.get("score"), 0), "away": to_int(road.get("score"), 0)} if status in ("final", "live") else None,
        }
        out.append(g)
    return out


def _row(p: dict) -> dict:
    return {
        "pts": to_int(p.get("Points"), 0), "reb": to_int(p.get("TotalRebounds"), 0),
        "ast": to_int(p.get("Assistances"), 0), "fg3m": to_int(p.get("FieldGoalsMade3"), 0),
        "fg3a": to_int(p.get("FieldGoalsAttempted3"), 0),
        "fga": (to_int(p.get("FieldGoalsAttempted2"), 0) or 0) + (to_int(p.get("FieldGoalsAttempted3"), 0) or 0),
        "fta": to_int(p.get("FreeThrowsAttempted"), 0), "oreb": to_int(p.get("OffensiveRebounds"), 0),
        "tov": to_int(p.get("Turnovers"), 0),
    }


def _name(raw: str) -> str:
    raw = (raw or "").strip()
    if "," in raw:
        last, first = [x.strip() for x in raw.split(",", 1)]
        return f"{first.title()} {last.title()}".strip()
    return raw.title()


def parse_box(js: dict, g: dict) -> dict:
    stats = js.get("Stats") or []
    if len(stats) != 2:
        g["box"], g["players"] = None, None
        return g
    totals = [_row(s.get("totr") or {}) for s in stats]
    # Stats[0] is normally the home side; confirm with the final score when possible
    order = ["home", "away"]
    sc = g.get("score") or {}
    if sc and totals[0]["pts"] == sc.get("away") and totals[1]["pts"] == sc.get("home") and sc.get("home") != sc.get("away"):
        order = ["away", "home"]
    box, players = {}, {}
    for side, s, t in zip(order, stats, totals):
        box[side] = t
        rows = []
        for p in s.get("PlayersStats") or []:
            m = minutes(p.get("Minutes"))
            if m <= 0:
                continue
            r = _row(p)
            rows.append({"id": f"el-p{str(p.get('Player_ID') or '').strip()}", "name": _name(p.get("Player")),
                         "starter": bool(p.get("IsStarter")), "min": round(m, 1),
                         "pts": r["pts"], "reb": r["reb"], "ast": r["ast"], "fg3m": r["fg3m"], "fg3a": r["fg3a"]})
        players[side] = rows
    g["box"] = box
    g["players"] = players if players.get("home") and players.get("away") else None
    return g


def fetch_season(start_year: int) -> list[dict]:
    try:
        return parse_games(http_get(GAMES.format(y=start_year)), start_year)
    except Exception as e:
        log("euroleague schedule", start_year, "failed:", e)
        return []


def fetch_box(g: dict) -> dict:
    return parse_box(http_get(BOX.format(code=g["src_id"], y=g["season_year"])), g)


def fetch_live(g: dict) -> dict | None:
    tmp = {k: g[k] for k in ("home", "away")}
    tmp["score"] = g.get("score") or {}
    try:
        parse_box(http_get(BOX.format(code=g["src_id"], y=g["season_year"])), tmp)
    except Exception as e:
        log("euroleague live", g["id"], "failed:", e)
        return None
    out = {"box": tmp.get("box"), "players": tmp.get("players")}
    try:
        h = http_get(HEADER.format(code=g["src_id"], y=g["season_year"]))
        out["period"] = to_int(h.get("Quarter"))
        out["clock"] = h.get("RemainingPartialTime")
        if h.get("ScoreA") is not None:
            out["score"] = {"home": to_int(h.get("ScoreA"), 0), "away": to_int(h.get("ScoreB"), 0)}
    except Exception:
        pass
    return out
