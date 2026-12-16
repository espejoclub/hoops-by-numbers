"""The model recovers what the synthetic leagues were built with, and freezing works."""
from datetime import timedelta

from model.predict import pick_call, p_over
from pipeline import engine as E
from pipeline.common import now_utc
from tests.fake import make


def test_fit_and_backtest_beats_average():
    store = make("nba")
    bt = E.backtest("nba", store)
    s = E.summarize(bt)
    assert s["n"] > 800
    assert s["brier"] < s["base_brier"]
    assert all(v["mae"] < v["base_mae"] for v in s["stats"].values())
    assert abs(s["win_acc"] - s["win_p"]) < 0.06  # probabilities roughly honest
    fits, _, _ = E.fit_league(list(store.values()), "nba", now_utc(), "2026-27")
    assert fits["pts"].rest < 0  # back-to-back effect found


def test_call_rule():
    c = pick_call(230, 18, 225, 5)
    assert c["side"] == "over" and c["p"] >= 0.85 and p_over(c["line"] + 1, 230, 18) < 0.85
    c = pick_call(220, 18, 225, 5)
    assert c["side"] == "under" and c["p"] >= 0.85


def test_freeze(tmp_path, monkeypatch):
    monkeypatch.setattr(E, "DATA", tmp_path)
    store = make("euroliga")
    future = [g for g in store.values() if g["status"] == "scheduled"]
    E.predict_upcoming("euroliga", store, ref=now_utc())
    g = min(future, key=lambda g: g["date"])
    p = E.read_json(E.pred_path("euroliga", g["id"]))
    assert p and not p.get("frozen")
    later = E.parse_iso(g["date"]) + timedelta(minutes=5)
    E.predict_upcoming("euroliga", store, ref=later)
    p2 = E.read_json(E.pred_path("euroliga", g["id"]))
    assert p2["frozen"] and p2["made_at"] == p["made_at"]
