"""Build a complete preview with synthetic leagues (never real data):
BN_DATA=/tmp/bn/data BN_SITE_DATA=/tmp/bn/site/data python -m tests.preview
"""
from datetime import timedelta

from pipeline import engine as E
from pipeline import site_data
from pipeline.common import DATA, now_utc, write_json
from tests.fake import make


def main():
    stores, state, results, bts = {}, {}, {}, {}
    now = now_utc()
    for lg in ("nba", "euroliga", "acb"):
        store = make(lg)
        write_json(DATA / "games" / f"{lg}.json", store, compact=True)
        # as the store looked 6 days ago: the last 6 days' games not played yet
        past = now - timedelta(days=6)
        then = {k: ({**g, "status": "scheduled", "score": None, "box": None, "players": None}
                    if g["date"] >= E.iso(past) else g) for k, g in store.items()}
        E.predict_upcoming(lg, then, ref=past)
        state[lg] = E.predict_upcoming(lg, store, ref=now)          # freezes them, estimates the next ones
        results[lg] = E.score_all(lg, store)
        bt = E.backtest(lg, store)
        bts[lg] = {"season": "2025-26", "results": bt}
        stores[lg] = store
    site_data.build(stores, state, results, bts)


if __name__ == "__main__":
    main()
