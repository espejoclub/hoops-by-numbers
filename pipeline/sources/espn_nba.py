"""NBA from ESPN's public feed (scoreboard by date + game summary)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from pipeline.common import http_get, log, made_att, minutes, season_label, to_int

SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={d}&limit=50"
SUMMARY = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={id}"

LEAGUE = "nba"
NBA_TEAM_IDS = {str(i) for i in range(1, 31)}  # All-Star and exhibition teams fall outside


def _team(c: dict) -> dict:
    t = c.get("team") or {}
    color = t.get("color")
    return {
        "id": f"nba-{t.get('id')}",
        "name": t.get("displayName") or t.get("name") or "?",
        "short": t.get("displayName") or t.get("name") or "?",  # team names are shown exactly as the source gives them
        "abbr": t.get("abbreviation") or "?",
        "color": f"#{color}" if color and not str(color).startswith("#") else color,
        "logo": t.get("logo") or ((t.get("logos") or [{}])[0].get("href")),
    }


def _status(ev: dict) -> str:
    st = ((ev.get("status") or {}).get("type") or {})
    state = st.get("state")
    if st.get("completed") or state == "post":
        name = st.get("name", "")
        if "POSTPONED" in name or "CANCELED" in name:
            return "postponed"
        return "final"
    if state == "in":
        return "live"
    name = st.get("name", "")
    if "POSTPONED" in name or "CANCELED" in name:
        return "postponed"
    return "scheduled"


def parse_odds(o: dict | list | None, home_abbr: str, away_abbr: str) -> dict | None:
    """ESPN odds object (scoreboard 'odds' or summary 'pickcenter') -> {'margin': expected home margin, 'total'}."""
    if isinstance(o, list):
        for x in o:
            r = parse_odds(x, home_abbr, away_abbr)
            if r:
                return r
        return None
    if not isinstance(o, dict):
        return None
    total = o.get("overUnder")
    try:
        total = float(total) if total is not None else None
    except (TypeError, ValueError):
        total = None
    margin = None
    details = str(o.get("details") or "").strip()
    parts = details.split()
    if len(parts) == 2:
        try:
            x = abs(float(parts[1]))
            if parts[0].upper() == str(home_abbr).upper():
                margin = x
            elif parts[0].upper() == str(away_abbr).upper():
                margin = -x
        except ValueError:
            pass
    elif details.upper() in ("EVEN", "PK", "PICK"):
        margin = 0.0
    if margin is None and o.get("spread") is not None:
        try:
            x = abs(float(o["spread"]))
            hf = (o.get("homeTeamOdds") or {}).get("favorite")
            af = (o.get("awayTeamOdds") or {}).get("favorite")
            if hf is True or af is False:
                margin = x
            elif af is True or hf is False:
                margin = -x
            else:
                margin = -float(o["spread"])  # ESPN quotes the home team's spread
        except (TypeError, ValueError):
            pass
    if margin is None and total is None:
        return None
    return {"margin": margin, "total": total, "provider": (o.get("provider") or {}).get("name")}


def parse_scoreboard(js: dict) -> list[dict]:
    out = []
    for ev in js.get("events", []):
        season = ev.get("season") or {}
        if season.get("type") == 1:  # preseason
            continue
        comp = (ev.get("competitions") or [{}])[0]
        cs = comp.get("competitors") or []
        home = next((c for c in cs if c.get("homeAway") == "home"), None)
        away = next((c for c in cs if c.get("homeAway") == "away"), None)
        if not home or not away:
            continue
        if str((home.get("team") or {}).get("id")) not in NBA_TEAM_IDS or str((away.get("team") or {}).get("id")) not in NBA_TEAM_IDS:
            continue
        status = _status(ev)
        year = season.get("year")  # ESPN labels 2026-27 as 2027
        g = {
            "id": f"nba-{ev['id']}",
            "src_id": str(ev["id"]),
            "league": LEAGUE,
            "season": season_label(int(year) - 1) if year else None,
            "date": ev.get("date", "").replace(":00Z", ":00Z"),
            "status": status,
            "round": "Playoffs" if season.get("type") == 3 else ("Play-In" if season.get("type") == 5 else None),
            "venue": (comp.get("venue") or {}).get("fullName"),
            "home": _team(home),
            "away": _team(away),
            "score": None,
        }
        if g["date"] and len(g["date"]) == 17:  # 2026-12-11T00:30Z
            g["date"] = g["date"][:-1] + ":00Z"
        if status in ("final", "live"):
            g["score"] = {"home": to_int(home.get("score"), 0), "away": to_int(away.get("score"), 0)}
        if status == "live":
            st = ev.get("status") or {}
            g["live_clock"] = {"period": to_int(st.get("period")), "clock": st.get("displayClock")}
        odds = parse_odds(comp.get("odds"), g["home"]["abbr"], g["away"]["abbr"])
        if odds:
            g["odds"] = odds
        out.append(g)
    return out


_LABEL = {"MIN": "min", "PTS": "pts", "REB": "reb", "AST": "ast", "3PT": "fg3", "FG": "fg", "FT": "ft",
          "OREB": "oreb", "TO": "tov"}
_KEY = {"minutes": "min", "points": "pts", "rebounds": "reb", "totalRebounds": "reb", "assists": "ast",
        "threePointFieldGoalsMade-threePointFieldGoalsAttempted": "fg3",
        "fieldGoalsMade-fieldGoalsAttempted": "fg", "freeThrowsMade-freeThrowsAttempted": "ft",
        "offensiveRebounds": "oreb", "turnovers": "tov"}


def _player_rows(block: dict) -> list[dict]:
    rows = []
    for st in block.get("statistics") or []:
        names = st.get("labels") or []
        mapping = [_LABEL.get(n) for n in names]
        if not any(mapping):
            keys = st.get("keys") or st.get("names") or []
            mapping = [_KEY.get(k) for k in keys]
        for a in st.get("athletes") or []:
            ath = a.get("athlete") or {}
            vals = a.get("stats") or []
            rec = {"id": f"nba-p{ath.get('id')}", "name": ath.get("displayName") or ath.get("shortName") or "?",
                   "starter": bool(a.get("starter")), "min": 0.0, "pts": 0, "reb": 0, "ast": 0, "fg3m": 0,
                   "fg3a": 0}
            if a.get("didNotPlay") or not vals:
                continue
            for k, v in zip(mapping, vals):
                if k == "min":
                    rec["min"] = round(minutes(v), 1)
                elif k == "fg3":
                    m, at = made_att(v)
                    rec["fg3m"], rec["fg3a"] = m or 0, at or 0
                elif k in ("pts", "reb", "ast"):
                    rec[k] = to_int(v, 0)
            if rec["min"] <= 0:
                continue
            rows.append(rec)
        if rows:
            break
    return rows


def _team_box(stats: list[dict]) -> dict:
    by = {}
    for s in stats or []:
        by[s.get("name")] = s.get("displayValue")
        if s.get("label"):
            by.setdefault(s.get("label"), s.get("displayValue"))
    out = {}
    fg3 = by.get("threePointFieldGoalsMade-threePointFieldGoalsAttempted") or by.get("3PT")
    fg = by.get("fieldGoalsMade-fieldGoalsAttempted") or by.get("FG")
    ft = by.get("freeThrowsMade-freeThrowsAttempted") or by.get("FT")
    out["fg3m"], out["fg3a"] = made_att(fg3)
    _, out["fga"] = made_att(fg)
    _, out["fta"] = made_att(ft)
    out["reb"] = to_int(by.get("totalRebounds") or by.get("Rebounds") or by.get("REB"))
    out["oreb"] = to_int(by.get("offensiveRebounds") or by.get("Offensive Rebounds") or by.get("OR"))
    out["ast"] = to_int(by.get("assists") or by.get("Assists") or by.get("AST"))
    out["tov"] = to_int(by.get("turnovers") or by.get("totalTurnovers") or by.get("Turnovers") or by.get("TO"))
    return out


def parse_summary(js: dict, g: dict) -> dict:
    """Fill box/players from a summary response. Team totals fall back to the sum of players."""
    box = js.get("boxscore") or {}
    hid, aid = g["home"]["id"].split("-", 1)[1], g["away"]["id"].split("-", 1)[1]
    side_of = lambda tid: "home" if str(tid) == hid else ("away" if str(tid) == aid else None)  # noqa: E731
    players = {"home": [], "away": []}
    for blk in box.get("players") or []:
        side = side_of((blk.get("team") or {}).get("id"))
        if side:
            players[side] = _player_rows(blk)
    teams = {"home": {}, "away": {}}
    for blk in box.get("teams") or []:
        side = side_of((blk.get("team") or {}).get("id"))
        if side:
            teams[side] = _team_box(blk.get("statistics"))
    for side in ("home", "away"):
        t = teams[side]
        ps = players[side]
        t["pts"] = (g.get("score") or {}).get(side)
        for k in ("reb", "ast", "fg3m", "fg3a"):
            if t.get(k) is None and ps:
                t[k] = sum(p.get(k, 0) for p in ps)
    odds = parse_odds(js.get("pickcenter") or js.get("odds"), g["home"]["abbr"], g["away"]["abbr"])
    if odds:
        g["odds"] = odds
    g["odds_checked"] = True
    g["box"] = teams if all(teams[s].get("reb") is not None for s in teams) else None
    g["players"] = players if players["home"] and players["away"] else None
    return g


def parse_injuries(js: dict, g: dict) -> dict:
    hid, aid = g["home"]["id"].split("-", 1)[1], g["away"]["id"].split("-", 1)[1]
    out = {"home": [], "away": []}
    for blk in js.get("injuries") or []:
        tid = str((blk.get("team") or {}).get("id"))
        side = "home" if tid == hid else ("away" if tid == aid else None)
        if not side:
            continue
        for inj in blk.get("injuries") or []:
            status = (inj.get("status") or "").strip()
            if status.lower() not in ("out", "doubtful"):
                continue
            ath = inj.get("athlete") or {}
            out[side].append({"id": f"nba-p{ath.get('id')}", "name": ath.get("displayName") or "?",
                              "status": "Out" if status.lower() == "out" else "Doubtful"})
    return out


def fetch_dates(start: datetime, end: datetime) -> list[dict]:
    games, d = [], start
    while d <= end:
        try:
            games += parse_scoreboard(http_get(SCOREBOARD.format(d=d.strftime("%Y%m%d"))))
        except Exception as e:  # one bad day must not stop the run
            log("nba scoreboard", d.date(), "failed:", e)
        d += timedelta(days=1)
    # the same event can appear on two consecutive ET days
    seen, uniq = set(), []
    for g in games:
        if g["id"] not in seen:
            seen.add(g["id"])
            uniq.append(g)
    return uniq


def fetch_box(g: dict) -> dict:
    return parse_summary(http_get(SUMMARY.format(id=g["src_id"])), g)


def fetch_out(g: dict) -> dict:
    try:
        return parse_injuries(http_get(SUMMARY.format(id=g["src_id"])), g)
    except Exception as e:
        log("nba injuries", g["id"], "failed:", e)
        return {"home": [], "away": []}


def season_window(start_year: int) -> tuple[datetime, datetime]:
    return (datetime(start_year, 10, 1, tzinfo=timezone.utc), datetime(start_year + 1, 6, 30, tzinfo=timezone.utc))


def fetch_out_and_odds(g: dict) -> tuple[dict, dict | None]:
    try:
        js = http_get(SUMMARY.format(id=g["src_id"]))
        return parse_injuries(js, g), parse_odds(js.get("pickcenter") or js.get("odds"), g["home"]["abbr"], g["away"]["abbr"])
    except Exception as e:
        log("nba injuries", g["id"], "failed:", e)
        return {"home": [], "away": []}, None


def fetch_live(g: dict) -> dict | None:
    """Box score so far for a game in progress (kept apart from final stats)."""
    tmp = {k: g[k] for k in ("home", "away", "score")}
    try:
        parse_summary(http_get(SUMMARY.format(id=g["src_id"])), tmp)
    except Exception as e:
        log("nba live", g["id"], "failed:", e)
        return None
    return {"box": tmp.get("box"), "players": tmp.get("players"), **(g.get("live_clock") or {})}
