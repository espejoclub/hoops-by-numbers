"""Download new games and box scores into data/games/<league>/<YYYY-MM>.json (an id -> game store)."""
from __future__ import annotations

from datetime import timedelta

from pipeline.common import DATA, current_season_start, log, now_utc, parse_iso, read_json, season_label, write_json
from pipeline.sources import acb, espn_nba, euroleague

AHEAD_DAYS = 14
MAX_BOX_PER_RUN = 2500


def store_path(league):
    """Legacy single-file store (read once, then split by month)."""
    return DATA / "games" / f"{league}.json"


def month_dir(league):
    return DATA / "games" / league


def load(league) -> dict:
    store = {}
    d = month_dir(league)
    if d.exists():
        for f in sorted(d.glob("*.json")):
            store.update(read_json(f, {}) or {})
    legacy = read_json(store_path(league), None)
    if legacy:
        for k, g in legacy.items():
            store.setdefault(k, g)
    return store


def save(league, store: dict) -> None:
    """One file per month, rewritten only when its content changed, so each update stores only what's new."""
    import json
    by = {}
    for k, g in store.items():
        by.setdefault((g.get("date") or "nodate")[:7], {})[k] = g
    d = month_dir(league)
    d.mkdir(parents=True, exist_ok=True)
    for month, games in by.items():
        games = {k: {kk: vv for kk, vv in g.items() if kk not in ("live", "live_clock")} for k, g in games.items()}
        f = d / f"{month}.json"
        txt = json.dumps(dict(sorted(games.items())), ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        if not f.exists() or f.read_text(encoding="utf-8") != txt:
            f.write_text(txt, encoding="utf-8")
    for f in d.glob("*.json"):
        if f.stem not in by:
            f.unlink()
    if store_path(league).exists():
        store_path(league).unlink()


def merge(store: dict, fresh: list[dict]) -> int:
    n = 0
    for g in fresh:
        old = store.get(g["id"])
        if old:
            for k in ("box", "players", "out"):
                if old.get(k) and not g.get(k):
                    g[k] = old[k]
            if old.get("status") == "final" and g["status"] != "final":
                continue  # never step back from a final result
            if old.get("score") != g.get("score") and g["status"] == "final":
                g["box"], g["players"] = None, None  # score corrected: fetch the box again
        else:
            n += 1
        store[g["id"]] = {**(old or {}), **g}
    return n


def collect(league: str, *, bootstrap_seasons: int = 2) -> dict:
    store = load(league)
    today = now_utc()
    cur = current_season_start(today)
    first_run = not store
    fresh: list[dict] = []
    if league == "nba":
        if first_run:
            start, _ = espn_nba.season_window(cur - (bootstrap_seasons - 1))
        else:
            start = today - timedelta(days=3)
            pending = [parse_iso(g["date"]) for g in store.values()
                       if g["status"] in ("scheduled", "live") and g.get("date") and parse_iso(g["date"]) < today]
            if pending:
                start = min(start, min(pending) - timedelta(days=1))
        fresh = espn_nba.fetch_dates(start.replace(hour=0, minute=0, second=0, microsecond=0), today + timedelta(days=AHEAD_DAYS))
    elif league == "euroliga":
        years = range(cur - (bootstrap_seasons - 1), cur + 1) if first_run else [cur]
        for y in years:
            fresh += euroleague.fetch_season(y)
    elif league == "acb":
        have = {g.get("season") for g in store.values() if g.get("status") == "final"}
        for y in range(cur - (bootstrap_seasons - 1), cur):
            if season_label(y) not in have:  # earlier seasons until they are in (one page each)
                fresh += acb.fetch_season(y, current=False)
        fresh += acb.fetch_season(cur, current=True)
    added = merge(store, fresh)
    log(league, f"{len(fresh)} games read, {added} new")

    fetch_box = {"nba": espn_nba.fetch_box, "euroliga": euroleague.fetch_box, "acb": acb.fetch_box}[league]
    todo = [g for g in store.values() if g["status"] == "final" and not g.get("box") and not g.get("no_box")]
    todo.sort(key=lambda g: g.get("date") or "", reverse=True)
    done = fail = 0
    for g in todo[:MAX_BOX_PER_RUN]:
        try:
            fetch_box(g)
            if g.get("box"):
                done += 1
            else:
                g["box_tries"] = g.get("box_tries", 0) + 1
                if g["box_tries"] >= 3:
                    g["no_box"] = True
        except Exception as e:
            fail += 1
            g["box_tries"] = g.get("box_tries", 0) + 1
            if g["box_tries"] >= 3:
                g["no_box"] = True
            if fail <= 3:
                log(league, "box score", g["id"], "failed:", e)
    if todo:
        log(league, f"box scores: {done} new, {fail} failed, {max(0, len(todo) - MAX_BOX_PER_RUN)} pending")

    # games in progress: box score so far (kept only for this run, never saved)
    fetch_live = {"nba": espn_nba.fetch_live, "euroliga": euroleague.fetch_live, "acb": acb.fetch_live}[league]
    for g in store.values():
        if g["status"] == "final" or not g.get("date"):
            continue
        start = parse_iso(g["date"])
        in_window = start <= today <= start + timedelta(hours=3)
        if g["status"] == "live" or (league == "acb" and in_window):
            lv = fetch_live(g)
            if lv and lv.get("box"):
                g["live"] = lv
                g["status"] = "live"
                if lv.get("score"):
                    g["score"] = lv["score"]
    if league == "nba":  # betting lines (closing line) for finished games that have none yet, for measuring the blend
        back = [g for g in store.values() if g["status"] == "final" and g.get("box") and not g.get("odds_checked")]
        back.sort(key=lambda g: g.get("date") or "", reverse=True)
        n_odds = 0
        for g in back[:MAX_BOX_PER_RUN]:
            try:
                espn_nba.fetch_box(g)
                n_odds += bool(g.get("odds"))
            except Exception:
                g["odds_checked"] = True
        if back:
            log(league, f"betting lines: {n_odds} found in {min(len(back), MAX_BOX_PER_RUN)} games checked")
    if league == "nba":  # injury report for games in the next 2 days
        soon = [g for g in store.values() if g["status"] == "scheduled" and g.get("date")
                and today <= parse_iso(g["date"]) <= today + timedelta(days=2)]
        for g in soon:
            g["out"], odds = espn_nba.fetch_out_and_odds(g)
            if odds:
                g["odds"] = odds
    save(league, store)
    return store
