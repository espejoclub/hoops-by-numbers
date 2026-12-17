"""Liga Endesa (ACB) from acb.com's public pages (calendar + box score tables).

ACB has no open feed, so this reads the HTML. It is the most fragile source:
if the pages change, the run logs the error and the other leagues carry on.
"""
from __future__ import annotations

import re
from datetime import datetime
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

from pipeline.common import http_get, iso, log, minutes, season_label, to_int, made_att

CALENDAR = "https://www.acb.com/calendario/index/temporada_id/{y}"
CALENDAR_NOW = "https://www.acb.com/calendario"
STATS = "https://live.acb.com/es/partidos/{slug}-{id}/estadisticas"

LEAGUE = "acb"
MADRID = ZoneInfo("Europe/Madrid")
MONTHS = {m: i + 1 for i, m in enumerate(
    ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"])}
DATE_RE = re.compile(r"(\d{1,2}) de (" + "|".join(MONTHS) + r") de (\d{4})", re.I)
TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
LINK_RE = re.compile(r"/partidos/([a-z0-9-]+?)-(\d{5,7})(?:/([a-z]+))?")
SCORE_RE = re.compile(r"^(\d{2,3})\s*-\s*(\d{2,3})$")


class _Tokens(HTMLParser):
    """Flattens a page into a stream of ('text', s) / ('link', href) / ('cell'|'row'|'table', ...) tokens."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.toks: list[tuple[str, str]] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style", "noscript"):
            self._skip += 1
        elif tag == "a" and a.get("href"):
            self.toks.append(("link", a["href"]))
        elif tag == "table":
            self.toks.append(("table", ""))
        elif tag == "tr":
            self.toks.append(("row", ""))
        elif tag in ("td", "th"):
            self.toks.append(("cell", ""))
        elif tag == "time" and a.get("datetime"):
            self.toks.append(("datetime", a["datetime"]))
        for k in ("data-fecha", "data-date", "data-hora", "data-time"):
            if a.get(k):
                self.toks.append(("text", a[k]))

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if self._skip:
            return
        s = " ".join(data.split())
        if s:
            self.toks.append(("text", s))


def _tokens(html: str):
    p = _Tokens()
    p.feed(html)
    return p.toks


def parse_calendar(html: str, start_year: int) -> list[dict]:
    """One game per ACB match id, carrying the last jornada/date/time/teams/score seen before its links."""
    toks = _tokens(html)
    games: dict[str, dict] = {}
    jornada, day, hhmm = None, None, None
    recent_text: list[str] = []
    for kind, val in toks:
        if kind == "text":
            m = re.match(r"^Jornada (\d+)$", val, re.I)
            if m:
                jornada = int(m.group(1))
                continue
            d = DATE_RE.search(val)
            if d:
                day = (int(d.group(3)), MONTHS[d.group(2).lower()], int(d.group(1)))
                continue
            if TIME_RE.match(val):
                hhmm = val
            recent_text.append(val)
            recent_text = recent_text[-12:]
        elif kind == "link":
            m = LINK_RE.search(val)
            if not m:
                continue
            slug, mid = m.group(1), m.group(2)
            if mid in games:
                continue
            # recent_text, played:    [time] Home HOM 107 - 92 Away AWY
            #              scheduled: [time] Home HOM - Away AWY      (or a single '83 - 104' token)
            home_name = away_name = home_abbr = away_abbr = None
            score = None
            txt = [t for t in recent_text if t not in ("Resumen", "Estadísticas", "Previa", "Compra entradas")]
            isnum = lambda t: t.isdigit() and 1 <= len(t) <= 3  # noqa: E731
            at = lambda j: txt[j] if 0 <= j < len(txt) else None  # noqa: E731
            for i, t in enumerate(txt):
                sm = SCORE_RE.match(t)
                if t == "-" and isnum(at(i - 1) or "") and isnum(at(i + 1) or ""):
                    home_name, home_abbr, away_name, away_abbr = at(i - 3), at(i - 2), at(i + 2), at(i + 3)
                    score = {"home": int(txt[i - 1]), "away": int(txt[i + 1])}
                elif sm:
                    home_name, home_abbr, away_name, away_abbr = at(i - 2), at(i - 1), at(i + 1), at(i + 2)
                    score = {"home": int(sm.group(1)), "away": int(sm.group(2))}
                elif t == "-":
                    home_name, home_abbr, away_name, away_abbr = at(i - 2), at(i - 1), at(i + 1), at(i + 2)
                else:
                    continue
                break
            if home_name and (isnum(home_name) or TIME_RE.match(home_name)):
                home_name = None
            if away_name and isnum(away_name):
                away_name = None
            if not home_name or not away_name:
                continue  # team names must come from the page as written, never rebuilt from the URL
            date = None
            if day:
                h, mi = (int(x) for x in (hhmm or "19:00").split(":"))
                date = iso(datetime(day[0], day[1], day[2], h, mi, tzinfo=MADRID))
            hs, as_ = slug.split("-vs-") if "-vs-" in slug else (home_name, away_name)
            games[mid] = {
                "id": f"acb-{mid}", "src_id": mid, "slug": slug, "league": LEAGUE,
                "season": season_label(start_year), "date": date, "time_known": bool(hhmm),
                "status": "final" if score else "scheduled",
                "round": f"Round {jornada}" if jornada else None, "venue": None,
                "home": {"id": f"acb-{hs}", "name": home_name, "short": home_name, "abbr": home_abbr or home_name[:3].upper(), "color": None, "logo": None},
                "away": {"id": f"acb-{as_}", "name": away_name, "short": away_name, "abbr": away_abbr or away_name[:3].upper(), "color": None, "logo": None},
                "score": score,
            }
            hhmm = None
            recent_text = []
    return list(games.values())


def _tables(html: str) -> list[list[list[str]]]:
    tables, cur, row, cell = [], None, None, None
    for kind, val in _tokens(html):
        if kind == "table":
            cur = []
            tables.append(cur)
            row = cell = None
        elif kind == "row" and cur is not None:
            row = []
            cur.append(row)
            cell = None
        elif kind == "cell" and row is not None:
            row.append("")
            cell = len(row) - 1
        elif kind == "text" and row is not None and cell is not None:
            row[cell] = (row[cell] + " " + val).strip()
    return tables


def parse_box(html: str, g: dict) -> dict:
    found = []
    for t in _tables(html):
        if not t:
            continue
        header = next((r for r in t if r and r[0].strip().lower() in ("jugador", "jugadores")), None)
        if not header:
            header = next((r for r in t if "Pts" in r and "Min" in r), None)
        if not header:
            continue
        col = {h.strip(): i for i, h in enumerate(header)}
        need = ("Min", "Pts", "T3", "RT", "As")
        if not all(k in col for k in need):
            continue
        players, total = [], None
        for r in t:
            if r is header or len(r) < 5:
                continue
            first = r[0].strip()
            if first.lower().startswith("total"):
                vals = r[1:]
                # the totals row has no minutes column: align it to the header from the right
                shift = len(header) - 1 - len(vals)
                get = lambda k: vals[col[k] - 1 - shift] if 0 <= col[k] - 1 - shift < len(vals) else None  # noqa: E731
                fg3m, fg3a = made_att(get("T3"))
                fg2m, fg2a = made_att(get("T2")) if "T2" in col else (0, 0)
                _, fta = made_att(get("TL")) if "TL" in col else (0, 0)
                total = {"pts": to_int(get("Pts")), "reb": to_int(get("RT")), "ast": to_int(get("As")),
                         "fg3m": fg3m, "fg3a": fg3a, "fga": (fg2a or 0) + (fg3a or 0), "fta": fta,
                         "oreb": to_int(get("RO")) if "RO" in col else None,
                         "tov": to_int(get("Pér")) if "Pér" in col else None}
                continue
            if len(r) < len(header) - 1:
                continue
            mins = minutes(r[col["Min"]])
            if mins <= 0:
                continue
            name = re.sub(r"^\d+\s+", "", first).strip() or first
            fg3m, fg3a = made_att(r[col["T3"]])
            players.append({"name": name, "starter": False, "min": round(mins, 1), "pts": to_int(r[col["Pts"]], 0),
                            "reb": to_int(r[col["RT"]], 0), "ast": to_int(r[col["As"]], 0),
                            "fg3m": fg3m or 0, "fg3a": fg3a or 0})
        if players or total:
            found.append((players, total))
        if len(found) == 2:
            break
    if len(found) != 2:
        g["box"], g["players"] = None, None
        return g
    sides = ["home", "away"]
    sc = g.get("score") or {}
    t0 = found[0][1] or {}
    if sc and t0.get("pts") == sc.get("away") and sc.get("home") != sc.get("away"):
        sides = ["away", "home"]
    box, players = {}, {}
    for side, (ps, tot) in zip(sides, found):
        # top-5 by minutes stand in for the starting five (the table does not mark it)
        for p in ps:
            p["id"] = f"acb-p{re.sub(r'[^a-z0-9]', '', p['name'].lower())}-{g[side]['id']}"
        for p in sorted(ps, key=lambda p: -p["min"])[:5]:
            p["starter"] = True
        tot = tot or {}
        box[side] = {k: (tot.get(k) if tot.get(k) is not None else sum(p.get(k, 0) for p in ps))
                     for k in ("pts", "reb", "ast", "fg3m", "fg3a")}
        for k in ("fga", "fta", "oreb", "tov"):
            box[side][k] = tot.get(k)
        players[side] = ps
    if sc:
        box["home"]["pts"], box["away"]["pts"] = sc["home"], sc["away"]
    g["box"], g["players"] = box, players
    return g


def fetch_season(start_year: int, current: bool) -> list[dict]:
    urls = [CALENDAR_NOW] if current else [CALENDAR.format(y=start_year)]
    for url in urls:
        try:
            games = parse_calendar(http_get(url, as_json=False), start_year)
            if games:
                return games
        except Exception as e:
            log("acb schedule", start_year, "failed:", e)
    return []


def fetch_box(g: dict) -> dict:
    return parse_box(http_get(STATS.format(slug=g["slug"], id=g["src_id"]), as_json=False), g)


def fetch_live(g: dict) -> dict | None:
    tmp = {k: g[k] for k in ("home", "away")}
    tmp["score"] = None
    try:
        parse_box(http_get(STATS.format(slug=g["slug"], id=g["src_id"]), as_json=False), tmp)
    except Exception as e:
        log("acb live", g["id"], "failed:", e)
        return None
    if not tmp.get("box"):
        return None
    return {"box": tmp["box"], "players": tmp.get("players"),
            "score": {"home": tmp["box"]["home"].get("pts"), "away": tmp["box"]["away"].get("pts")}}
