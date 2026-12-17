"""One full update: python -m pipeline.run [--offline] [--leagues nba,euroliga,acb]"""
from __future__ import annotations

import argparse
import sys

from model.predict import MODEL_VERSION
from pipeline import collect as C
from pipeline import engine as E
from pipeline import site_data
from pipeline.common import DATA, current_season_start, log, now_utc, read_json, season_label, write_json

ALL = ["nba", "euroliga", "acb"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="no downloads: use data/games as it is")
    ap.add_argument("--leagues", default=",".join(ALL))
    a = ap.parse_args(argv)
    leagues = [x for x in a.leagues.split(",") if x in ALL]
    stores, state, results, backtests = {}, {}, {}, {}
    failed = []
    for lg in leagues:
        try:
            store = C.load(lg) if a.offline else C.collect(lg)
        except Exception as e:  # one league failing must not stop the others
            log(lg, "download failed:", repr(e))
            failed.append(lg)
            store = C.load(lg)
        if not store:
            log(lg, "no data; skipped")
            continue
        stores[lg] = store
        # walk-forward test on last season, recomputed when the model version changes
        bt_path = DATA / "backtest" / f"{lg}.json"
        bt = read_json(bt_path)
        if not bt or bt.get("model") != MODEL_VERSION:
            try:
                r = E.backtest(lg, store)
                if r:
                    bt = {"model": MODEL_VERSION, "season": season_label(current_season_start(now_utc()) - 1), "results": r}
                    write_json(bt_path, bt, compact=True)
            except Exception as e:
                log(lg, "backtest failed:", repr(e))
        if bt:
            backtests[lg] = bt
            try:
                blend = E.measure_blend(lg, store, bt["results"])
                if blend:
                    write_json(DATA / "blend" / f"{lg}.json", blend)
            except Exception as e:
                log(lg, "blend failed:", repr(e))
        try:
            state[lg] = E.predict_upcoming(lg, store)
            results[lg] = E.score_all(lg, store)
        except Exception as e:
            log(lg, "model failed:", repr(e))
            failed.append(lg)
            state[lg] = {"season": season_label(current_season_start(now_utc()))}
    site_data.build(stores, state, results, backtests)
    log("site updated", ", ".join(stores), ("· failures: " + ", ".join(failed)) if failed else "")
    return 0 if stores else 1


if __name__ == "__main__":
    sys.exit(main())
