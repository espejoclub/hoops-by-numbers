# Hoops by Numbers

Game stats and estimates for the **NBA**, the **EuroLeague** and **Liga ACB**: win probability, expected points, rebounds, assists and threes with the reasoning behind them, over/under lines, player estimates and a track record. It updates itself every 3 hours with GitHub Actions and is published for free on GitHub Pages.

Team names are always shown exactly as each source publishes them, never translated or shortened.

## Setting it up (once, about 10 minutes)

1. Create a [github.com](https://github.com) account if you don't have one.
2. Create a new **public** repository (for example `hoops-by-numbers`) and upload everything in this folder (*Add file → Upload files*, dragging the folders in). The `.github` folder must be uploaded too: if your browser hides it, upload it separately or use GitHub Desktop.
3. In the repository: **Settings → Pages → Build and deployment → Source: GitHub Actions**.
4. In **Settings → Actions → General → Workflow permissions** choose *Read and write permissions* and save.
5. Go to **Actions → Update data and site → Run workflow**. The first run downloads two full seasons and takes about 30–45 minutes. After that, every 3 hours, it takes a few minutes.
6. The site will be at `https://YOUR-USERNAME.github.io/hoops-by-numbers/`.

## How it is built

```
pipeline/sources/      data readers: espn_nba.py, euroleague.py, acb.py
pipeline/collect.py    downloads what's new into data/games/<league>.json
pipeline/engine.py     fits the model, estimates the next 14 days, freezes at tip-off, scores afterwards
pipeline/site_data.py  writes the JSON the site reads (site/data/)
model/ratings.py       team rating per stat (date-weighted ridge regression)
model/predict.py       probabilities, lines, calls and the "why"
model/players.py       player averages (team pages, absences)
model/props.py         player estimates with probabilities and 85% player calls
site/                  the website (index.html, app.js, styles.css)
tests/                 python -m pytest -q   (plus synthetic test leagues)
```

- **Sources:** NBA from ESPN's public feed (with its injury report), EuroLeague from its official API (`api-live.euroleague.net`, `live.euroleague.net`), ACB by reading the pages of `acb.com` / `live.acb.com`. ACB has no open feed: if its site changes, `pipeline/sources/acb.py` may need adjusting. If one league fails, the others keep updating.
- **Model:** for each stat, a team's number = league average + its offence + the opposing defence + home court (+ back-to-back in the NBA). Home court and fatigue are measured from the data. Games lose half their weight every 60 days (NBA) or 90 (Europe); last season counts 35%. Probabilities use a normal distribution whose spread is measured on this season (+8% for caution).
- **Calls:** the tightest line with at least an **85%** chance, on the side where the game differs from a typical one. The winner is a call when the favourite reaches 85%. Up to 5 per game. The bar is `CALL_MIN` in `model/predict.py`.
- **Player calls:** expected = per-minute rate × expected minutes × how much the rival allows; chances from a negative binomial whose spread (`ALPHA` in `model/props.py`) was measured on real games so that stated chances match hit rates (NBA 2025-26: 31,906 calls, 88.5% said, 89.2% hit). A player who doesn't play makes the call void.
- **Honesty:** estimates are frozen at tip-off (`data/predictions/`, never rewritten) and scored afterwards (`data/results/`). Git history proves they existed beforehand. `data/backtest/` also keeps a week-by-week test on last season, kept apart from the live record.

## Trying it on your computer

```bash
pip install -r requirements.txt
python -m pytest -q
BN_DATA=/tmp/bn/data BN_SITE_DATA=site/data python -m tests.preview   # site with invented leagues
cd site && python -m http.server 8000                                     # open http://localhost:8000
python -m pipeline.run                                                    # real data
```

Statistical estimates, not betting advice.
