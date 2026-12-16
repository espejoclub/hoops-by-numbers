"""Shared helpers: HTTP, storage and the normalized game schema.

Every source turns its feed into the same game dict:

{
  "id": "nba-401584793", "league": "nba", "season": "2026-27",
  "date": "2026-12-11T00:30:00Z", "status": "scheduled" | "live" | "final",
  "round": "Jornada 12" | None, "venue": "Madison Square Garden" | None,
  "home": {"id": "nba-18", "name": "New York Knicks", "short": "Knicks", "abbr": "NY",
           "color": "#006bb6", "logo": "https://..."},
  "away": {...},
  "score": {"home": 112, "away": 105} | None,
  "box": {"home": {"pts":..,"reb":..,"ast":..,"fg3m":..,"fg3a":..,"fga":..,"fta":..,"oreb":..,"tov":..},
          "away": {...}} | None,
  "players": {"home": [{"id","name","starter","min","pts","reb","ast","fg3m"}], "away": [...]} | None,
  "out": {"home": [{"id","name","status"}], "away": [...]}   # only for upcoming NBA games
}
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# overridable so tests and previews never touch the real data
DATA = Path(os.environ.get("BN_DATA", ROOT / "data"))
SITE_DATA = Path(os.environ.get("BN_SITE_DATA", ROOT / "site" / "data"))

STATS = ["pts", "reb", "ast", "fg3m"]
STAT_NAMES = {"pts": "Points", "reb": "Rebounds", "ast": "Assists", "fg3m": "Threes"}

UA = "Mozilla/5.0 (compatible; canasta-en-numeros/1.0; +https://github.com)"


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s: str) -> datetime:
    s = s.replace("Z", "+00:00")
    if len(s) == 16:  # 2026-12-11T00:30
        s += ":00+00:00"
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def http_get(url: str, *, as_json: bool = True, tries: int = 3, pause: float = 0.25):
    """GET with retries. Returns parsed JSON (or text) or raises the last error."""
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json, text/html;q=0.9"})
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read().decode("utf-8", errors="replace")
            time.sleep(pause)
            return json.loads(body) if as_json else body
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ConnectionError) as e:
            last = e
            if isinstance(e, urllib.error.HTTPError) and e.code in (400, 401, 403, 404):
                break
            time.sleep(1.5 * (i + 1))
    raise last  # type: ignore[misc]


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def write_json(path: Path, obj, *, compact: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    if compact:
        txt = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    else:
        txt = json.dumps(obj, ensure_ascii=False, indent=1)
    tmp.write_text(txt, encoding="utf-8")
    os.replace(tmp, path)


def to_int(x, default=None):
    try:
        if x is None or x == "" or x == "-":
            return default
        return int(round(float(str(x).replace(",", "."))))
    except (TypeError, ValueError):
        return default


def minutes(x) -> float:
    """'27:09' -> 27.15; '34' -> 34.0; 'DNP' / None -> 0."""
    if x is None:
        return 0.0
    s = str(x).strip()
    if not s or not any(c.isdigit() for c in s):
        return 0.0
    if ":" in s:
        m, _, sec = s.partition(":")
        try:
            return int(m) + int(sec or 0) / 60
        except ValueError:
            return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def made_att(s) -> tuple[int | None, int | None]:
    """'12-30' or '12/30' -> (12, 30)."""
    if s is None:
        return None, None
    t = str(s).replace("/", "-").split("-")
    if len(t) != 2:
        return None, None
    return to_int(t[0]), to_int(t[1])


def season_label(start_year: int) -> str:
    return f"{start_year}-{str(start_year + 1)[-2:]}"


def current_season_start(today: datetime | None = None) -> int:
    """Basketball seasons start in autumn: Sep-Dec belong to this year's season."""
    d = today or now_utc()
    return d.year if d.month >= 8 else d.year - 1


def slug(s: str) -> str:
    import re
    import unicodedata
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def log(*a):
    print(f"[{datetime.now().strftime('%H:%M:%S')}]", *a, flush=True)
