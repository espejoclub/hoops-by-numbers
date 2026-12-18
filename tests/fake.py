"""Synthetic leagues for tests and offline previews (never real data)."""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from pipeline.common import iso, season_label

CFG = {
    "nba": {"teams": 30, "mu": {"pts": 114, "reb": 44, "ast": 26, "fg3m": 13}, "home": 2.5, "b2b": -2.0,
            "sd": {"pts": 11.5, "reb": 5.5, "ast": 4.5, "fg3m": 3.5}, "spread": {"pts": 5, "reb": 2.0, "ast": 2.0, "fg3m": 1.8},
            "start": (10, 21), "days": 175, "per_day": 7},
    "euroliga": {"teams": 20, "mu": {"pts": 82, "reb": 35, "ast": 18, "fg3m": 9.5}, "home": 3.0, "b2b": 0,
                 "sd": {"pts": 10, "reb": 5, "ast": 4, "fg3m": 3}, "spread": {"pts": 4, "reb": 1.8, "ast": 1.8, "fg3m": 1.4},
                 "start": (10, 2), "days": 190, "per_week_days": (1, 3)},
    "acb": {"teams": 18, "mu": {"pts": 83, "reb": 35, "ast": 17, "fg3m": 10}, "home": 3.0, "b2b": 0,
            "sd": {"pts": 10, "reb": 5, "ast": 4, "fg3m": 3}, "spread": {"pts": 4, "reb": 1.8, "ast": 1.8, "fg3m": 1.4},
            "start": (9, 27), "days": 230, "per_week_days": (5, 6)},
}
NAMES = ["Águilas", "Toros", "Halcones", "Lobos", "Tiburones", "Linces", "Pumas", "Osos", "Cóndores", "Panteras",
         "Delfines", "Jaguares", "Búhos", "Leones", "Zorros", "Bisontes", "Caimanes", "Gacelas", "Cuervos", "Ciervos",
         "Tigres", "Rayos", "Cometas", "Volcanes", "Mareas", "Truenos", "Glaciares", "Faros", "Robles", "Arces"]
FIRST = ["Leo", "Marc", "Dani", "Hugo", "Pau", "Iker", "Sergi", "Álex", "Nico", "Rubén", "Gabi", "Teo"]
LAST = ["Ruiz", "Mora", "Vidal", "Soler", "Prat", "Gil", "Navas", "Ortiz", "Cano", "Vega", "Rey", "Sanz", "Lara", "Font"]


def make(league: str, seasons=(2025, 2026), today: datetime | None = None, seed: int = 7) -> dict:
    rnd = random.Random(seed + sum(map(ord, league)))  # same data on every run (hash() changes per process)
    c = CFG[league]
    today = today or datetime.now(timezone.utc)
    nT = c["teams"]
    teams = [{"id": f"{league}-t{i}", "name": f"{NAMES[i]} de Prueba", "short": NAMES[i], "abbr": NAMES[i][:3].upper(),
              "color": None, "logo": None} for i in range(nT)]
    store = {}
    gid = 0
    for y in seasons:
        att = {t["id"]: {k: rnd.gauss(0, c["spread"][k]) for k in c["mu"]} for t in teams}
        dfn = {t["id"]: {k: rnd.gauss(0, c["spread"][k]) for k in c["mu"]} for t in teams}
        roster = {}
        for t in teams:
            ps = []
            for j in range(12):
                ps.append({"id": f"{t['id']}-p{y}-{j}", "name": f"{rnd.choice(FIRST)} {rnd.choice(LAST)}",
                           "w_min": max(0.2, 34 - 3 * j + rnd.gauss(0, 2)),
                           "w": {k: max(0.1, rnd.gauss(1, 0.45)) for k in c["mu"]}})
            roster[t["id"]] = ps
        start = datetime(y, *c["start"], 1, 0, tzinfo=timezone.utc)
        last_played = {}
        for d in range(c["days"]):
            day = start + timedelta(days=d)
            if "per_day" in c:
                n = c["per_day"] + rnd.randint(-3, 3)
            else:
                n = nT // 2 if day.weekday() in c["per_week_days"] else 0
            pool = teams[:]
            rnd.shuffle(pool)
            for i in range(0, min(2 * n, len(pool)) - 1, 2):
                h, a = pool[i], pool[i + 1]
                gid += 1
                date = day + timedelta(hours=rnd.choice([0, 1, 2]) if league == "nba" else 18)
                final = date < today - timedelta(hours=3)
                g = {"id": f"{league}-{gid}", "src_id": str(gid), "league": league, "season": season_label(y),
                     "date": iso(date), "status": "final" if final else "scheduled", "round": None, "venue": None,
                     "home": h, "away": a, "score": None, "time_known": True}
                if final:
                    box, players = {}, {}
                    for side, t, o in (("home", h, a), ("away", a, h)):
                        b2b = last_played.get(t["id"]) == d - 1
                        row = {}
                        for k, mu in c["mu"].items():
                            m = mu + att[t["id"]][k] + dfn[o["id"]][k] + (c["home"] * mu / c["mu"]["pts"] if side == "home" else 0)
                            if b2b and k == "pts":
                                m += c["b2b"]
                            row[k] = max(0, round(rnd.gauss(m, c["sd"][k])))
                        row["fg3a"] = round(row["fg3m"] / 0.36)
                        box[side] = row
                        act = [p for p in roster[t["id"]] if rnd.random() > 0.08]
                        wm = sum(p["w_min"] for p in act)
                        prow = []
                        for p in act:
                            mins = round(200 * p["w_min"] / wm * (48 / 40 if league == "nba" else 1), 1)
                            prow.append({"id": p["id"], "name": p["name"], "starter": p["w_min"] > 24, "min": mins,
                                         "pts": 0, "reb": 0, "ast": 0, "fg3m": 0, "fg3a": 0})
                        for k in c["mu"]:
                            weights = [p["w_min"] * p["w"][k] for p in act]
                            for _ in range(row[k] if k != "pts" else 0):
                                rnd.choices(prow, weights)[0][k] += 1
                        # points: distribute in 2s and the triples' 3s
                        for pr in prow:
                            pr["pts"] = 3 * pr["fg3m"]
                            pr["fg3a"] = round(pr["fg3m"] / 0.36)
                        rest = row["pts"] - sum(pr["pts"] for pr in prow)
                        weights = [p["w_min"] * p["w"]["pts"] for p in act]
                        while rest > 0:
                            pick = rnd.choices(prow, weights)[0]
                            add = 1 if rest == 1 else 2
                            pick["pts"] += add
                            rest -= add
                        if rest < 0:
                            row["pts"] = sum(pr["pts"] for pr in prow)
                        players[side] = prow
                    if box["home"]["pts"] == box["away"]["pts"]:
                        box["home"]["pts"] += 2
                        players["home"][0]["pts"] += 2
                    g["box"], g["players"] = box, players
                    g["score"] = {"home": box["home"]["pts"], "away": box["away"]["pts"]}
                last_played[h["id"]] = d
                last_played[a["id"]] = d
                store[g["id"]] = g
    return store
