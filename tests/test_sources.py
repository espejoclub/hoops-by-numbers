"""Parsers against small samples shaped like the real feeds."""
from pipeline.sources import acb, espn_nba, euroleague

ESPN_SB = {"events": [{
    "id": "401937107", "date": "2026-12-11T00:00Z", "season": {"year": 2027, "type": 2},
    "status": {"type": {"state": "post", "completed": True, "name": "STATUS_FINAL"}},
    "competitions": [{"venue": {"fullName": "Spectrum Center"}, "competitors": [
        {"homeAway": "home", "score": "101", "team": {"id": "30", "abbreviation": "CHA", "displayName": "Charlotte Hornets", "shortDisplayName": "Hornets", "color": "008ca8"}},
        {"homeAway": "away", "score": "109", "team": {"id": "18", "abbreviation": "NY", "displayName": "New York Knicks", "shortDisplayName": "Knicks", "color": "1d428a"}}]}]},
    {"id": "1", "date": "2026-02-15T01:00Z", "season": {"year": 2026, "type": 2}, "status": {"type": {"state": "post", "completed": True}},
     "competitions": [{"competitors": [{"homeAway": "home", "score": "150", "team": {"id": "31"}}, {"homeAway": "away", "score": "140", "team": {"id": "32"}}]}]}]}

ESPN_SUM = {"boxscore": {
    "teams": [{"team": {"id": "30"}, "statistics": [
        {"name": "fieldGoalsMade-fieldGoalsAttempted", "displayValue": "38-85"},
        {"name": "threePointFieldGoalsMade-threePointFieldGoalsAttempted", "displayValue": "12-35"},
        {"name": "freeThrowsMade-freeThrowsAttempted", "displayValue": "13-17"},
        {"name": "totalRebounds", "displayValue": "44"}, {"name": "offensiveRebounds", "displayValue": "10"},
        {"name": "assists", "displayValue": "25"}, {"name": "turnovers", "displayValue": "13"}]},
              {"team": {"id": "18"}, "statistics": [
        {"name": "threePointFieldGoalsMade-threePointFieldGoalsAttempted", "displayValue": "15-40"},
        {"name": "totalRebounds", "displayValue": "47"}, {"name": "assists", "displayValue": "28"}]}],
    "players": [{"team": {"id": "30"}, "statistics": [{
        "labels": ["MIN", "PTS", "FG", "3PT", "FT", "REB", "AST", "TO"],
        "athletes": [{"athlete": {"id": "9", "displayName": "LaMelo Ball"}, "starter": True, "stats": ["36", "28", "10-22", "5-12", "3-3", "6", "9", "3"]},
                     {"athlete": {"id": "8", "displayName": "Bench Guy"}, "didNotPlay": True, "stats": []}]}]},
                {"team": {"id": "18"}, "statistics": [{
        "labels": ["MIN", "PTS", "FG", "3PT", "FT", "REB", "AST", "TO"],
        "athletes": [{"athlete": {"id": "7", "displayName": "Jalen Brunson"}, "starter": True, "stats": ["38", "33", "12-24", "4-9", "5-6", "3", "8", "2"]}]}]}]},
    "injuries": [{"team": {"id": "18"}, "injuries": [{"status": "Out", "athlete": {"id": "5", "displayName": "OG Anunoby"}},
                                                    {"status": "Day-To-Day", "athlete": {"id": "6", "displayName": "X"}}]}]}


def test_espn():
    gs = espn_nba.parse_scoreboard(ESPN_SB)
    assert len(gs) == 1  # All-Star teams dropped
    g = gs[0]
    assert g["season"] == "2026-27" and g["date"] == "2026-12-11T00:00:00Z" and g["status"] == "final"
    assert g["score"] == {"home": 101, "away": 109} and g["home"]["color"] == "#008ca8"
    espn_nba.parse_summary(ESPN_SUM, g)
    assert g["box"]["home"]["reb"] == 44 and g["box"]["home"]["fg3m"] == 12 and g["box"]["home"]["pts"] == 101
    assert g["box"]["away"]["ast"] == 28
    assert g["players"]["home"][0]["fg3m"] == 5 and len(g["players"]["home"]) == 1
    out = espn_nba.parse_injuries(ESPN_SUM, g)
    assert out["away"] == [{"id": "nba-p5", "name": "OG Anunoby", "status": "Out"}]


EL_GAMES = {"data": [{"gameCode": 100, "played": True, "utcDate": "2026-12-04T19:00:00Z", "round": 12, "roundName": "Round 12",
                      "phaseType": {"name": "Regular Season"}, "gameStatus": "Result",
                      "local": {"club": {"code": "OLY", "name": "Olympiacos Piraeus", "abbreviatedName": "Olympiacos", "tvCode": "OLY"}, "score": 57},
                      "road": {"club": {"code": "MAD", "name": "Real Madrid", "abbreviatedName": "Real Madrid", "tvCode": "RMB"}, "score": 70},
                      "venue": {"name": "Peace and Friendship Stadium"}}]}
EL_BOX = {"Stats": [
    {"Team": "OLYMPIACOS", "PlayersStats": [{"Player_ID": "P013380   ", "IsStarter": 1, "Player": "FOURNIER, EVAN", "Minutes": "27:09", "Points": 12,
                                             "FieldGoalsMade3": 2, "FieldGoalsAttempted3": 12, "TotalRebounds": 2, "Assistances": 3},
                                            {"Player_ID": "P1", "IsStarter": 0, "Player": "X, Y", "Minutes": "DNP", "Points": 0}],
     "totr": {"Points": 57, "FieldGoalsAttempted2": 35, "FieldGoalsMade3": 5, "FieldGoalsAttempted3": 36, "FreeThrowsAttempted": 15,
              "OffensiveRebounds": 18, "TotalRebounds": 36, "Assistances": 9, "Turnovers": 13}},
    {"Team": "REAL MADRID", "PlayersStats": [{"Player_ID": "P2", "IsStarter": 1, "Player": "HEZONJA, MARIO", "Minutes": "30:00", "Points": 20,
                                             "FieldGoalsMade3": 3, "FieldGoalsAttempted3": 6, "TotalRebounds": 5, "Assistances": 2}],
     "totr": {"Points": 70, "FieldGoalsMade3": 9, "FieldGoalsAttempted3": 25, "TotalRebounds": 40, "Assistances": 15}}]}


def test_euroleague():
    g = euroleague.parse_games(EL_GAMES, 2026)[0]
    assert g["id"] == "el-2026-100" and g["round"] == "Round 12" and g["score"] == {"home": 57, "away": 70}
    euroleague.parse_box(EL_BOX, g)
    assert g["box"]["home"]["reb"] == 36 and g["box"]["home"]["fga"] == 71 and g["box"]["away"]["fg3m"] == 9
    assert g["players"]["home"][0]["name"] == "Evan Fournier" and len(g["players"]["home"]) == 1


ACB_CAL = """<html><body><h2>Calendario temporada 2026-27</h2><h3>Jornada 11</h3><p>6 de diciembre de 2026</p>
<div><span>18:00</span><span>Leyma Coruña</span><span>COR</span><span>83</span><span>-</span><span>104</span><span>Real Madrid</span><span>RMB</span>
<a href="https://live.acb.com/partidos/leyma-coruna-vs-real-madrid-105467/resumen">Resumen</a>
<a href="https://live.acb.com/partidos/leyma-coruna-vs-real-madrid-105467/estadisticas">Estadísticas</a></div>
<h3>Jornada 12</h3><p>13 de diciembre de 2026</p>
<div><span>XX:XX</span><span>Surne Bilbao</span><span>SBB</span><span>-</span><span>Kids&amp;Us Manresa</span><span>K&amp;U</span>
<a href="https://live.acb.com/partidos/surne-bilbao-vs-kids-us-manresa-105480/previa">Previa</a></div></body></html>"""

ACB_BOX = """<table><tr><th>Jugador</th><th>Min</th><th>Pts</th><th>T2</th><th>T2%</th><th>T3</th><th>T3%</th><th>TL</th><th>TL%</th><th>RO</th><th>RD</th><th>RT</th><th>As</th><th>Pér</th></tr>
<tr><td>1 A. Verge</td><td>23:26</td><td>28</td><td>6/12</td><td>50%</td><td>4/4</td><td>100%</td><td>4/6</td><td>67%</td><td>2</td><td>3</td><td>5</td><td>7</td><td>7</td></tr>
<tr><td>9 B. Otro</td><td>00:00</td><td>0</td><td>0/0</td><td></td><td>0/0</td><td></td><td>0/0</td><td></td><td>0</td><td>0</td><td>0</td><td>0</td><td>0</td></tr>
<tr><td>Totales</td><td>83</td><td>24/49</td><td>49%</td><td>8/28</td><td>29%</td><td>11/20</td><td>55%</td><td>16</td><td>21</td><td>37</td><td>19</td><td>16</td></tr></table>
<table><tr><th>Jugador</th><th>Min</th><th>Pts</th><th>T2</th><th>T2%</th><th>T3</th><th>T3%</th><th>TL</th><th>TL%</th><th>RO</th><th>RD</th><th>RT</th><th>As</th><th>Pér</th></tr>
<tr><td>7 M. Hezonja</td><td>30:00</td><td>25</td><td>5/9</td><td>55%</td><td>4/7</td><td>57%</td><td>3/3</td><td>100%</td><td>1</td><td>6</td><td>7</td><td>3</td><td>2</td></tr>
<tr><td>Totales</td><td>104</td><td>30/55</td><td>55%</td><td>12/30</td><td>40%</td><td>8/10</td><td>80%</td><td>9</td><td>30</td><td>39</td><td>25</td><td>11</td></tr></table>"""


def test_acb_single_token_score():
    html = ACB_CAL.replace("<span>83</span><span>-</span><span>104</span>", "<span>83 - 104</span>")
    a = acb.parse_calendar(html, 2026)[0]
    assert a["score"] == {"home": 83, "away": 104} and a["home"]["name"] == "Leyma Coruña" and a["away"]["abbr"] == "RMB"


def test_acb():
    gs = acb.parse_calendar(ACB_CAL, 2026)
    assert len(gs) == 2
    a, b = gs
    assert a["id"] == "acb-105467" and a["score"] == {"home": 83, "away": 104} and a["home"]["abbr"] == "COR"
    assert a["home"]["name"] == "Leyma Coruña" and a["away"]["name"] == "Real Madrid" and a["away"]["abbr"] == "RMB"
    assert a["round"] == "Round 11" and a["date"] == "2026-12-06T17:00:00Z" and a["time_known"]
    assert b["status"] == "scheduled" and b["away"]["name"] == "Kids&Us Manresa" and not b["time_known"]
    acb.parse_box(ACB_BOX, a)
    assert a["box"]["home"]["reb"] == 37 and a["box"]["home"]["fg3m"] == 8 and a["box"]["away"]["ast"] == 25
    assert a["box"]["home"]["fga"] == 77 and len(a["players"]["home"]) == 1 and a["players"]["home"][0]["name"] == "A. Verge"


def test_espn_odds():
    o = {"provider": {"name": "ESPN BET"}, "details": "NY -5.5", "overUnder": 224.5, "spread": 5.5}
    assert espn_nba.parse_odds(o, "CHA", "NY") == {"margin": -5.5, "total": 224.5, "provider": "ESPN BET"}
    o2 = {"overUnder": "219", "spread": -3.0, "homeTeamOdds": {"favorite": True}}
    assert espn_nba.parse_odds([o2], "BOS", "MIA")["margin"] == 3.0
    sb = {"events": [{**ESPN_SB["events"][0], "competitions": [{**ESPN_SB["events"][0]["competitions"][0], "odds": [o]}]}]}
    assert espn_nba.parse_scoreboard(sb)[0]["odds"]["margin"] == -5.5
