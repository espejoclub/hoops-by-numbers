/* Hoops by Numbers — static single-page site that reads site/data/*.json */
"use strict";

const LEAGUES = { nba: "NBA", euroliga: "EuroLeague", acb: "Liga ACB" };
const STATS = ["pts", "reb", "ast", "fg3m"];
const SN = { pts: "Points", reb: "Rebounds", ast: "Assists", fg3m: "Threes", win: "Winner",
  pra: "Pts+Reb+Ast", pr: "Pts+Reb", pa: "Pts+Ast", ra: "Reb+Ast" };
const SN1 = { pts: "pts", reb: "reb", ast: "ast", fg3m: "threes", pra: "pts+reb+ast", pr: "pts+reb", pa: "pts+ast", ra: "reb+ast" };
const PSTATS = ["pts", "reb", "ast", "fg3m", "pra", "pr", "pa", "ra"];
const app = document.getElementById("app");
const cache = new Map();
let META = null;

function get(path) {
  if (window.__DATA && path in window.__DATA) return Promise.resolve(window.__DATA[path]);
  if (!cache.has(path)) {
    cache.set(path, fetch(`data/${path}`, { cache: "no-cache" }).then(r => {
      if (!r.ok) throw new Error(`${r.status} ${path}`);
      return r.json();
    }).catch(e => { cache.delete(path); throw e; }));
  }
  return cache.get(path);
}

const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fx = (x, d = 1) => (x == null || isNaN(x) ? "–" : Number(x).toLocaleString("en-GB", { minimumFractionDigits: d, maximumFractionDigits: d }));
const sgn = (x, d = 1) => (x == null ? "–" : `${x > 0 ? "+" : x < 0 ? "−" : ""}${fx(Math.abs(x), d)}`);
const pct = (x, d = 0) => (x == null ? "–" : `${fx(x * 100, d)}%`);
const dFmt = new Intl.DateTimeFormat("en-GB", { weekday: "long", day: "numeric", month: "long" });
const tFmt = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit" });
const sFmt = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" });
const dayKey = iso => new Date(iso).toLocaleDateString("en-GB", { year: "numeric", month: "2-digit", day: "2-digit" });

function ago(iso) {
  const m = Math.round((Date.now() - new Date(iso)) / 60000);
  if (m < 1) return "just now";
  if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60);
  return h < 48 ? `${h} h ago` : `${Math.round(h / 24)} days ago`;
}

/* team colours: feed colour when there is one, otherwise a stable colour from the name */
const PALETTE = ["#1d428a", "#c8102e", "#007a33", "#5a2d81", "#e56020", "#006bb6", "#860038", "#00788c", "#ce1141", "#0c2340", "#b4975a", "#2f6f4f"];
function hash(s) { let h = 0; for (const c of s) h = (h * 31 + c.charCodeAt(0)) >>> 0; return h; }
function colorOf(t) {
  const c = t && t.color;
  if (c && /^#[0-9a-f]{6}$/i.test(c) && c.toLowerCase() !== "#ffffff" && c.toLowerCase() !== "#000000") return c;
  return PALETTE[hash((t && (t.name || t.id)) || "x") % PALETTE.length];
}
function lum(hex) { const n = parseInt(hex.slice(1), 16); return (0.299 * (n >> 16) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255)) / 255; }
function cdist(x, y) { const p = parseInt(x.slice(1), 16), q = parseInt(y.slice(1), 16); return Math.hypot((p >> 16) - (q >> 16), ((p >> 8) & 255) - ((q >> 8) & 255), (p & 255) - (q & 255)); }
function pairColors(h, a) {
  const ch = colorOf(h);
  let ca = colorOf(a);
  if (cdist(ch, ca) < 90) ca = PALETTE.find(c => cdist(c, ch) >= 120) || "#8a8f99";
  return [ch, ca];
}
function disc(t, size = "") {
  const c = colorOf(t);
  if (t && t.logo) return `<span class="disc ${size}" style="background:#fff"><img src="${esc(t.logo)}" alt="" loading="lazy" onerror="this.parentNode.style.background='${c}';this.remove()"></span>`;
  return `<span class="disc ${size}" style="background:${c};color:${lum(c) > 0.6 ? "#111" : "#fff"}">${esc((t && t.abbr || "?").slice(0, 3))}</span>`;
}
const lgPill = lg => `<span class="pill lg-${lg}">${LEAGUES[lg] || lg}</span>${lg === "acb" ? ' <span class="pill beta" title="ACB data is read from its website and may break if the site changes">beta</span>' : ""}`;
const teamLink = t => `<a href="#/equipo/${encodeURIComponent(t.id)}">${esc(t.short || t.name)}</a>`;

function strip(h, a, win, big = false) {
  const [ch, ca] = pairColors(h, a);
  return `<div class="strip ${big ? "big" : ""}" role="img" aria-label="${esc(h.short)} ${pct(win.home)}, ${esc(a.short)} ${pct(win.away)}">
    <i style="width:${win.home * 100}%;background:${ch}"></i><i style="width:${win.away * 100}%;background:${ca}"></i></div>
    <div class="strip-lab"><span>${pct(win.home)}</span><span>${pct(win.away)}</span></div>`;
}
const ord = n => { const v = n % 100, x = ["th", "st", "nd", "rd"]; return n + (x[(v - 20) % 10] || x[v] || x[0]); };
const callScore = (hits, n) => `<span class="cscore ${hits === n ? "all" : n - hits >= 2 ? "low" : ""}" title="${hits} of ${n} calls came true">${hits}/${n}</span>`;

function setNav(key) { document.querySelectorAll(".nav a").forEach(a => a.toggleAttribute("aria-current", a.dataset.nav === key)); }
function title(t) { document.title = t ? `${t} — Hoops by Numbers` : "Hoops by Numbers"; }

/* ---------- fixture cards ---------- */
function fixtureCard(c, showLg = true) {
  const fin = c.status === "final" && c.score;
  const when = fin ? sFmt.format(new Date(c.date)) : (c.time_tbc ? "time TBC" : tFmt.format(new Date(c.date)));
  const lq = c.live && c.live.period ? ` · Q${c.live.period > 4 ? "OT" : c.live.period}${c.live.clock ? " " + esc(c.live.clock) : ""}` : "";
  const live = c.status === "live" ? `<span class="pill" style="background:var(--bad);color:#fff">live${lq}</span>` : "";
  const row = side => {
    const t = c[side];
    let v = "";
    if (fin) { const w = c.score[side] > c.score[side === "home" ? "away" : "home"]; v = `<span class="fx-val ${w ? "win" : "lose"}">${c.score[side]}</span>`; }
    else if (c.status === "live" && c.score) v = `<span class="fx-val win">${c.score[side]}</span>`;
    else if (c.exp) v = `<span class="fx-val lose" title="Expected points">${c.exp[side]}</span>`;
    return `<div class="fx-row"><span class="fx-team">${disc(t)}<span class="n">${esc(t.short || t.name)}</span></span>${v}</div>`;
  };
  let foot = "";
  if (fin && c.calls_hit != null) foot = `<span class="sub small">Calls</span>${callScore(c.calls_hit, c.ncalls)}`;
  else if (!fin && c.win) foot = `<div style="flex:1">${strip(c.home, c.away, c.win)}</div>`;
  else if (!fin) foot = `<span class="sub small">No estimate yet</span>`;
  return `<a class="card fx" href="#/partido/${encodeURIComponent(c.id)}">
    <div class="fx-top"><span>${showLg ? lgPill(c.league) : ""} ${c.round ? `<span class="sub small">${esc(c.round)}</span>` : ""}</span><span class="sub small">${live || when}</span></div>
    ${row("home")}${row("away")}
    ${foot ? `<div class="fx-foot">${foot}</div>` : ""}</a>`;
}
function byDay(list, showLg = true) {
  if (!list.length) return `<p class="empty">No games.</p>`;
  const groups = new Map();
  for (const c of list) { const k = dayKey(c.date); if (!groups.has(k)) groups.set(k, []); groups.get(k).push(c); }
  const keys = [...groups.keys()];
  return keys.map(k => `<p class="day">${dFmt.format(new Date(groups.get(k)[0].date))}</p><div class="grid">${groups.get(k).map(c => fixtureCard(c, showLg)).join("")}</div>`).join("");
}

/* ---------- home ---------- */
async function renderHome(flt) {
  setNav("home"); title("");
  const [H0, A] = await Promise.all([get("home.json"), get("accuracy.json").catch(() => null)]);
  const lg = LEAGUES[flt] ? flt : "all";
  const H = { upcoming: H0.upcoming.filter(c => lg === "all" || c.league === lg), results: H0.results.filter(c => lg === "all" || c.league === lg) };
  const filt = `<div class="chips" role="group" aria-label="League">${[["all", "All leagues"], ...Object.entries(LEAGUES)].map(([k, v]) => `<a href="#/${k === "all" ? "" : "home/" + k}" ${k === lg ? 'aria-current="page"' : ""}>${v}</a>`).join("")}</div>`;
  const ov = A && (A.overall || null);
  const bt = A && A.backtest ? Object.entries(A.backtest) : [];
  let record = "";
  if (ov && ov.n >= 10) {
    record = `<div class="kpis">
      <div class="kpi"><div class="v">${pct(ov.win_acc)}</div><div class="l">winner picked right in ${ov.n} games (average chance given: ${pct(ov.win_p)})</div></div>
      ${ov.calls ? `<div class="kpi"><div class="v">${pct(ov.calls.hit)}</div><div class="l">of ${ov.calls.n} calls came true (average chance: ${pct(ov.calls.p)})</div></div>` : ""}
      <div class="kpi"><div class="v">${fx(ov.stats.pts ? ov.stats.pts.mae : null)}</div><div class="l">points average error on the game total</div></div></div>`;
  } else if (bt.length) {
    record = `<p class="note">The live track record counts games played from now on. Meanwhile, the <a href="#/historial">test on last season</a> shows how the same method would have done.</p>`;
  }
  app.innerHTML = `<div class="wrap">
    <section class="hero"><h1>Basketball, by the numbers</h1>
      <p>Game stats for the NBA, the EuroLeague and Liga ACB, and estimates for upcoming games: who is more likely to win, how many points, rebounds, assists and threes to expect, and why. Every estimate is frozen at tip-off and scored afterwards; games in progress stay on the page with chances updated to the live score.</p>
      ${filt}</section>
    ${record ? `<section class="section">${record}</section>` : ""}
    <section class="section"><h2>Upcoming games</h2>${byDay(H.upcoming)}</section>
    <section class="section"><h2>Recent results</h2>${byDay(H.results)}</section></div>`;
}

/* ---------- league ---------- */
function leadersBlock(L) {
  if (!L || !L.pts) return "";
  return `<div class="grid">${STATS.map(k => `<div class="card"><h3>${SN[k]} per game</h3><ol class="lead-list">${(L[k] || []).slice(0, 8).map((p, i) =>
    `<li><span class="r">${i + 1}</span><span>${esc(p.name)} <span class="sub small">· ${teamLink(p.team)}</span></span><span class="num">${fx(p.avg)}</span></li>`).join("")}</ol></div>`).join("")}</div>`;
}
async function renderLeague(lg) {
  setNav("liga");
  if (!LEAGUES[lg]) lg = "nba";
  title(LEAGUES[lg]);
  const L = await get(`league-${lg}.json`).catch(() => null);
  const chips = `<div class="chips">${Object.entries(LEAGUES).map(([k, v]) => `<a href="#/liga/${k}" ${k === lg ? 'aria-current="page"' : ""}>${v}</a>`).join("")}</div>`;
  if (!L) { app.innerHTML = `<div class="wrap"><section class="hero"><h1>${LEAGUES[lg]}</h1>${chips}</section><p class="empty">No data for this league yet.</p></div>`; return; }
  const m = META && META.leagues && META.leagues[lg];
  const tbl = `<div class="tbl-wrap"><table class="t"><thead><tr><th>#</th><th class="l">Team</th><th>GP</th><th>W</th><th>L</th><th>%</th><th>Pts</th><th>Opp</th><th>Diff</th><th>Home</th><th>Away</th><th class="l">Last 5</th></tr></thead><tbody>
    ${L.table.map((r, i) => `<tr><td>${i + 1}</td><td class="l team">${disc(r.team)}${teamLink(r.team)}</td><td>${r.gp}</td><td>${r.w}</td><td>${r.l}</td><td>${fx(r.pct * 100, 0)}</td><td>${fx(r.ppg)}</td><td>${fx(r.oppg)}</td>
      <td class="${r.net > 0 ? "pos" : r.net < 0 ? "neg" : ""}">${sgn(r.net)}</td><td>${r.hw}-${r.hl}</td><td>${r.aw}-${r.al}</td><td class="l"><span class="form">${[...r.form].map(x => `<i class="${x}">${x}</i>`).join("")}</span></td></tr>`).join("")}
    </tbody></table></div>`;
  const rat = L.ratings && L.ratings.length ? `<div class="tbl-wrap"><table class="t"><thead><tr><th>#</th><th class="l">Team</th><th title="Points scored above (or below) an average team">Offence</th><th title="Points allowed above (+) or below (−) an average team">Defence</th><th>Net</th></tr></thead><tbody>
    ${L.ratings.map((r, i) => `<tr><td>${i + 1}</td><td class="l team">${disc(r.team)}${teamLink(r.team)}</td><td class="${r.att > 0 ? "pos" : "neg"}">${sgn(r.att)}</td><td class="${r.def < 0 ? "pos" : "neg"}">${sgn(r.def)}</td><td class="num">${sgn(r.net)}</td></tr>`).join("")}
    </tbody></table></div><p class="sub small">The model's rating, in points per game against an average team in the league, weighting recent games more and with home court already taken out.</p>` : "";
  app.innerHTML = `<div class="wrap">
    <section class="hero"><h1>${LEAGUES[lg]} ${lg === "acb" ? '<span class="pill beta">beta</span>' : ""}</h1>
      <p>Season ${esc(L.season)}${m ? ` · ${m.games} games played · ${fx(m.avg_total)} points per game on average${m.home_adv != null ? ` · home court is worth ${sgn(m.home_adv)} points` : ""}${m.b2b != null ? ` · second night of a back-to-back, ${sgn(m.b2b)}` : ""}` : ""}</p>${chips}</section>
    <section class="section"><h2>Upcoming games</h2>${byDay(L.upcoming.slice(0, 30), false)}</section>
    <section class="section"><h2>Standings</h2>${tbl}</section>
    ${rat ? `<section class="section"><h2>Team ratings</h2>${rat}</section>` : ""}
    <section class="section"><h2>Leaders</h2>${leadersBlock(L.leaders)}<p class="sub small">Players with at least half as many games as the player with the most.</p></section>
    <section class="section"><h2>Results</h2>${byDay(L.results.slice(0, 30), false)}</section></div>`;
}

/* ---------- teams ---------- */
async function renderTeams() {
  setNav("equipos"); title("Teams");
  const S = await get("search.json");
  app.innerHTML = `<div class="wrap"><section class="hero"><h1>Teams</h1></section>
    ${Object.entries(LEAGUES).map(([lg, name]) => {
      const ts = S.teams.filter(t => t.league === lg).sort((a, b) => a.name.localeCompare(b.name, "es"));
      return ts.length ? `<section class="section"><h2>${name}</h2><div class="grid">${ts.map(t => `<a class="card fx" href="#/equipo/${encodeURIComponent(t.id)}"><span class="fx-team">${disc({ ...t, short: t.name })}<span class="n">${esc(t.name)}</span></span></a>`).join("")}</div></section>` : "";
    }).join("")}</div>`;
}

async function renderTeam(id) {
  setNav("equipos");
  const T = await get(`team/${encodeURIComponent(id)}.json`);
  const t = T.team; title(t.name);
  const r = T.record;
  const played = T.games.filter(g => g.status === "final");
  const next = T.games.filter(g => g.status !== "final" && g.status !== "postponed").slice(0, 6);
  const avg = T.avgs || { for: {}, against: {} };
  const statRows = STATS.map(k => `<tr><td class="l">${SN[k]}</td><td>${fx(avg.for[k])}</td><td>${fx(avg.against[k])}</td><td class="sub">${fx(T.league_avgs[k])}</td></tr>`).join("");
  const players = `<div class="tbl-wrap"><table class="t"><thead><tr><th class="l">Player</th><th>GP</th><th>GS</th><th>Min</th><th>Pts</th><th>Reb</th><th>Ast</th><th>3PM</th><th>3P%</th><th title="Team last 10 games">Pts (last 10)</th><th>Min (last 10)</th></tr></thead><tbody>
    ${T.players.filter(p => p.gp > 0).map(p => `<tr><td class="l">${esc(p.name)}</td><td>${p.gp}</td><td>${p.starts}</td><td>${fx(p.season.min)}</td><td class="num">${fx(p.season.pts)}</td><td>${fx(p.season.reb)}</td><td>${fx(p.season.ast)}</td><td>${fx(p.season.fg3m)}</td><td>${p.fg3_pct != null ? pct(p.fg3_pct) : "–"}</td><td>${p.recent ? fx(p.recent.pts) : "–"}</td><td>${fx(p.min_recent)}</td></tr>`).join("")}
    </tbody></table></div>`;
  const c = colorOf(t);
  app.innerHTML = `<div class="court mhero" style="background-color:${c}"><div class="wrap">
      <div class="crumbs">${lgPill(T.league)} <a href="#/liga/${T.league}">${esc(T.league_name)}</a> · Season ${esc(T.season)}</div>
      <div style="display:flex;gap:18px;align-items:center;flex-wrap:wrap">${disc(t, "lg")}<div><h1>${esc(t.name)}</h1>
      ${r ? `<p style="color:rgba(255,255,255,.85);margin:6px 0 0">${r.w}-${r.l} · ${ord(T.pos)} of ${T.nteams} · ${fx(r.ppg)} scored and ${fx(r.oppg)} allowed per game${T.rank ? ` · ${ord(T.rank)} in the model rating` : ""}</p>` : ""}</div></div></div></div>
    <div class="wrap">
    ${r ? `<section class="section kpis">
      <div class="kpi"><div class="v">${r.w}-${r.l}</div><div class="l">record (${r.hw}-${r.hl} at home, ${r.aw}-${r.al} away)</div></div>
      <div class="kpi"><div class="v ${r.net > 0 ? "pos" : "neg"}">${sgn(r.net)}</div><div class="l">point differential per game</div></div>
      ${T.rating ? `<div class="kpi"><div class="v">${sgn(T.rating.att)} / ${sgn(-T.rating.def)}</div><div class="l">offence / defence vs an average team (positive = better)</div></div>` : ""}
      <div class="kpi"><div class="v"><span class="form">${[...(r.form || "")].map(x => `<i class="${x}">${x}</i>`).join("")}</span></div><div class="l">last 5</div></div></section>` : ""}
    ${next.length ? `<section class="section"><h2>Upcoming games</h2><div class="grid">${next.map(g => fixtureCard(g, false)).join("")}</div></section>` : ""}
    <section class="section"><h2>Stats per game</h2><div class="tbl-wrap"><table class="t"><thead><tr><th class="l"></th><th>For</th><th>Against</th><th>League avg</th></tr></thead><tbody>${statRows}</tbody></table></div></section>
    <section class="section"><h2>Players</h2>${players}</section>
    <section class="section"><h2>Results</h2><div class="grid">${played.slice().reverse().map(g => fixtureCard(g, false)).join("") || '<p class="empty">No games played yet.</p>'}</div></section></div>`;
}

/* ---------- match ---------- */
function linesTable(k, s, actual) {
  const call = s.call;
  const rows = s.lines.slice();
  if (call && !rows.some(l => l.line === call.line)) {
    rows.push({ line: call.line, over: call.side === "over" ? call.p : 1 - call.p, extra: true });
    rows.sort((a, b) => a.line - b.line);
  }
  return `<table class="lines"><thead><tr><th>Line</th><th>Over</th><th>Under</th>${actual != null ? "<th>Result</th>" : ""}</tr></thead><tbody>
    ${rows.map(l => {
      const isCall = call && call.line === l.line;
      const res = actual != null ? `<td>${actual > l.line ? "over" : "under"}</td>` : "";
      return `<tr class="${isCall ? "call" : ""}"><td>${fx(l.line)}${l.extra ? ' <span class="sub small">(call)</span>' : ""}</td>
        <td>${pct(l.over)}<span class="pbar"><i style="width:${l.over * 100}%"></i></span></td><td>${pct(1 - l.over)}</td>${res}</tr>`;
    }).join("")}</tbody></table>`;
}
function partsTable(s, g) {
  const lab = { average: "League average", home: "Home court", attack: "Their offence", opp_defence: "Opposing defence", fatigue: "Back-to-back" };
  const keys = Object.keys(lab);
  return `<table class="parts"><thead><tr><th></th><th>${esc(g.home.short)}</th><th>${esc(g.away.short)}</th></tr></thead><tbody>
    ${keys.map(k => `<tr><td>${lab[k]}</td><td>${k === "average" ? fx(s.parts.home[k]) : sgn(s.parts.home[k])}</td><td>${k === "average" ? fx(s.parts.away[k]) : sgn(s.parts.away[k])}</td></tr>`).join("")}
    ${(s.out.home || s.out.away) ? `<tr><td>Absences</td><td>${sgn(s.out.home)}</td><td>${sgn(s.out.away)}</td></tr>` : ""}
    ${s.margin_adj && (Math.abs(s.margin_adj.home) >= 0.05) ? `<tr><td title="The winner model (and, in the NBA, the betting line) sets the gap between the teams and the total; the points split follows it">Winner model / betting line</td><td>${sgn(s.margin_adj.home)}</td><td>${sgn(s.margin_adj.away)}</td></tr>` : ""}
    <tr class="tot"><td>Expected</td><td>${fx(s.home)}</td><td>${fx(s.away)}</td></tr>
    <tr><td class="sub">Their season average</td><td class="sub">${fx(s.season_avg.home)}</td><td class="sub">${fx(s.season_avg.away)}</td></tr></tbody></table>`;
}
function statPanel(k, P, g, R) {
  const s = P.stats[k];
  if (!s) return `<p class="empty">No estimate for this stat.</p>`;
  const actual = R && R.stats[k] ? R.stats[k].actual : null;
  const call = s.call;
  const callOk = R && R.calls.find(c => c.stat === k);
  const callBox = call ? `<div class="callbox"><span class="sub small">Call</span><br><b>${call.side === "over" ? "Over" : "Under"} ${fx(call.line)} ${SN1[k]}</b> · ${pct(call.p)} chance
      ${callOk ? `<br><span class="${callOk.ok ? "pos" : "neg"}"><b>${callOk.ok ? "✓ Hit" : "✗ Miss"}</b> (actual: ${actual})</span>` : ""}</div>`
    : `<div class="callbox none">No line reaches an 85% chance: no call.</div>`;
  const [ch, ca] = pairColors(g.home, g.away);
  return `<div class="card statcard">
      <div class="expect"><div><div class="v" style="color:${ch}">${fx(s.home)}</div><div class="sub small">${esc(g.home.short)}</div></div>
        <div><div class="t">${fx(s.total)}</div><div class="sub small">expected total</div></div>
        <div><div class="v" style="color:${ca}">${fx(s.away)}</div><div class="sub small">${esc(g.away.short)}</div></div></div>
      ${actual != null ? `<p class="sub" style="text-align:center;margin:0 auto 6px">Actual: <b>${R.stats[k].actual}</b> (error ${sgn(R.stats[k].err)})</p>` : ""}
      <p class="sub small" style="text-align:center;margin:0 auto 10px">League average ${fx(s.league_total)} · typical error ±${fx(s.sd_total)}</p>
      ${callBox}
      <form class="mini" data-tcalc="${k}" onsubmit="return false"><label for="tl-${k}">Your line</label><input id="tl-${k}" type="text" inputmode="decimal" placeholder="${fx(Math.floor(s.total) + 0.5)}"><span data-tco class="sub"></span></form>
      ${linesTable(k, s, actual)}
    </div>
    <details class="box"><summary>Why</summary><ul class="why">${s.why.map(w => `<li>${esc(w)}</li>`).join("")}</ul>${partsTable(s, g)}</details>`;
}
/* negative binomial (mean mu, variance mu + alpha·mu²): P(Y > line) for a .5 line */
function nbOver(line, mu, alpha) {
  const k = Math.floor(line);
  if (k < 0) return 1;
  if (mu <= 0) return 0;
  let s, term;
  if (alpha < 1e-6) { term = Math.exp(-mu); s = term; for (let y = 1; y <= k; y++) { term *= mu / y; s += term; } }
  else { const r = 1 / alpha, p = r / (r + mu); term = Math.exp(r * Math.log(p)); s = term; for (let y = 1; y <= k; y++) { term *= (y - 1 + r) / y * (1 - p); s += term; } }
  return Math.max(0, Math.min(1, 1 - s));
}
function normOver(line, mean, sd) { const z = (line - mean) / sd; return 1 - 0.5 * (1 + erf(z / Math.SQRT2)); }
function erf(x) { const t = 1 / (1 + 0.3275911 * Math.abs(x)); const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x); return x >= 0 ? y : -y; }
function lineAnswer(pOver, line) {
  if (pOver == null || isNaN(pOver)) return "";
  const best = pOver >= 0.5 ? ["Over", pOver] : ["Under", 1 - pOver];
  return `<b>Over ${fx(line)}: ${pct(pOver)}</b> · <b>Under ${fx(line)}: ${pct(1 - pOver)}</b>${best[1] >= 0.85 ? ` <span class="pill" style="background:var(--good);color:#fff">${best[0]} reaches 85%</span>` : ""}`;
}
function cleanLine(v) { const x = parseFloat(String(v).replace(",", ".")); if (isNaN(x)) return null; return Number.isInteger(x) ? x - 0.5 : x; }

function playersSection(P, g, R) {
  const sides = ["home", "away"].filter(s => P.players && P.players[s] && P.players[s].length && P.players[s][0].stats);
  if (!sides.length) return "";
  const cell = (p, leg) => { const cls = p >= 0.85 ? "hi85" : p >= 0.7 ? "hi70" : p < 0.15 ? "lo" : "";
    return `<td class="ms ${cls}"${leg && !R && g.status !== "final" ? ` ${addAttr(leg)} title="Tap to add to my bet" style="cursor:pointer"` : ""}>${p >= 0.995 ? "99%" : p < 0.01 ? "<1%" : pct(p)}</td>`; };
  const tab = (s, k) => { const ps = P.players[s].filter(p => p.stats[k] && p.stats[k].ms); if (!ps.length) return "";
    const xs = ps[0].stats[k].ms.map(m => m.x);
    return `<div class="tbl-wrap"><table class="t mst"><thead><tr><th class="l">${esc(g[s].short)}</th><th>Exp.</th>${xs.map(x => `<th>${x}+</th>`).join("")}</tr></thead><tbody>
    ${ps.map(p => `<tr><td class="l">${esc(p.name)}<span class="sub small"> · ${p.now ? `now ${p.now[k]} in ${fx(p.now.min, 0)} min` : `${fx(p.min, 0)} min`}</span></td><td class="num">${fx(p.stats[k].mu)}</td>${p.stats[k].ms.map(m => cell(m.p, { game: g.id, league: g.league, type: "player", side: s, pid: p.id, stat: k, dir: "over", line: m.x - 0.5 })).join("")}</tr>`).join("")}</tbody></table></div>`; };
  const opts = sides.flatMap(s => P.players[s].map((p, i) => `<option value="${s}|${i}">${esc(p.name)} (${esc(g[s].short)})</option>`)).join("");
  return `<section class="section"><h2>Player chances</h2>
    <p class="sub">Chance of each player reaching each figure: e.g. "20+" under Points = 20 or more points. Green = 85% or more. Tap a percentage to add it to My bet.</p>
    <div class="tabs" role="tablist" data-ptabs>${PSTATS.map((k, i) => `<button role="tab" aria-selected="${i === 0}" data-k="${k}">${SN[k]}</button>`).join("")}</div>
    <div data-pbody>${PSTATS.map((k, i) => `<div data-k="${k}" ${i ? "hidden" : ""} class="stack">${sides.map(s => tab(s, k)).join("")}</div>`).join("")}</div>
    <div class="card" style="margin-top:14px"><h3>Check any other line</h3>
      <form class="calc" data-calc onsubmit="return false">
        <select data-cp aria-label="Player">${opts}</select>
        <select data-cs aria-label="Stat">${PSTATS.map(k => `<option value="${k}">${SN[k]}</option>`).join("")}</select>
        <input data-cl type="text" inputmode="decimal" placeholder="Line, e.g. 22.5" aria-label="Line">
      </form><p data-co class="calc-out sub">Pick a player and a stat, then type the line.</p></div>
    <p class="sub small">Expected = his per-minute rate (recent games weigh more) × his expected minutes × how much this rival allows, with measured adjustments for team-mates' absences and expected blowouts. The chances come from a distribution measured on real games for each league and stat (combined stats included), checked so that stated chances match how often they happened. Players listed out in the NBA injury report are left off; in Europe there is no injury report, so check the line-ups before betting.</p></section>`;
}
function playerStatsSection(P, g) {
  const sides = ["home", "away"].filter(s => P.players && P.players[s] && P.players[s].length && P.players[s][0].stats);
  if (!sides.length) return "";
  const avg = (rows, k) => rows.length ? rows.reduce((a, x) => a + (PSTATS.indexOf(k) > 3 ? ({ pra: x.pts + x.reb + x.ast, pr: x.pts + x.reb, pa: x.pts + x.ast, ra: x.reb + x.ast })[k] : x[k]), 0) / rows.length : null;
  const seasonOf = (p, k) => PSTATS.indexOf(k) > 3 ? ({ pra: ["pts", "reb", "ast"], pr: ["pts", "reb"], pa: ["pts", "ast"], ra: ["reb", "ast"] })[k].reduce((a, x) => a + (p.season[x] || 0), 0) : p.season[k];
  const tab = (s, k) => `<details class="card fold"><summary><b>${esc(g[s].short)}</b><span class="sub small">${P.players[s].length} players</span></summary><div class="tbl-wrap"><table class="t"><thead><tr><th class="l">Player</th>${P.live ? "<th>Now</th>" : ""}<th>Exp.</th><th>Season</th><th>Last 10</th><th>Min</th><th>GP</th></tr></thead><tbody>
    ${P.players[s].map(p => `<tr><td class="l">${esc(p.name)}</td>${P.live ? `<td class="num">${p.now ? p.now[k] : 0}</td>` : ""}<td class="num">${fx(p.stats[k].mu)}</td><td>${fx(seasonOf(p, k))}</td><td>${fx(avg(p.last10 || [], k))}</td><td>${fx(p.min)}</td><td>${p.gp}</td></tr>`).join("")}</tbody></table></div></details>`;
  return `<section class="section"><h2>Player stats</h2>
    <div class="tabs" role="tablist" data-qtabs>${PSTATS.map((k, i) => `<button role="tab" aria-selected="${i === 0}" data-k="${k}">${SN[k]}</button>`).join("")}</div>
    <div data-qbody>${PSTATS.map((k, i) => `<div data-k="${k}" ${i ? "hidden" : ""} class="stack">${sides.map(s => tab(s, k)).join("")}</div>`).join("")}</div>
    <p class="sub small">Exp. = expected in this game · Season and Last 10 = his averages per game · Min = expected minutes · GP = games played this season.</p></section>`;
}
function conflictsBox(P, g) {
  const cs = P.conflicts || [];
  if (!cs.length) return "";
  const nice = c => c.stat_team ? `game total ${c.dir === "over" ? "over" : "under"} ${fx(c.line)} pts` : `${(c.dir || "over") === "under" ? `${Math.floor(c.line)} or fewer` : `${Math.ceil(c.line)}+`} ${SN1[c.stat]}`;
  const item = x => { const pick = x[x.pick];
    const left = x.kind === "same_player" ? `<b>${esc(x.who)}</b>: ${nice(x.a)} + ${nice(x.b)}` : `<b>${esc(x.who)}</b> ${nice(x.a)} + ${nice(x.b)}`;
    return `<li>${left}<br><span class="sub">together ${pct(x.together)} (${pct(x.unrelated)} if unrelated)</span> → <span class="pos">bet ${pick.stat_team ? nice(pick) : nice(pick)}${pick.safe ? " ⭐" : ""} (${pct(pick.p)})</span></li>`; };
  return `<details class="card fold conflict"><summary><b>⚠️ Bets that work against each other</b><span class="sub small">${cs.length}</span></summary>
    <ul class="cl">${cs.map(item).join("")}</ul>
    <p class="sub small">Pairs that pull in opposite directions: the same player's numbers rise and fall together (points–threes +0.66, points–rebounds +0.30), and a player's points go with the game total (+0.15), as measured on last season's games. Betting both wins less often than it seems; the green one is the better bet on its own. Team-mates barely affect each other, so they aren't listed.</p></details>`;
}
function parlaySection(P, g, R) {
  const ps = P.parlays || [];
  if (!ps.length) return "";
  const res = R && R.parlays ? Object.fromEntries(R.parlays.map(x => [x.n, x])) : {};
  const one = x => { const r = res[x.n];
    return `<details class="card fold parlay" ${x.n === 4 ? "open" : ""}><summary><b>${x.n}-leg combo</b><span class="num" style="font-size:1.1rem">${pct(x.p)}${r ? ` <span class="${r.ok ? "pos" : "neg"}">${r.ok ? "✓" : "✗"}</span>` : ""}</span></summary>
      <ol class="legs">${x.legs.map(l => `<li><b>${esc(l.name)}</b> <span class="sub">(${esc(g[l.side].short)})</span> · ${Math.ceil(l.line)}+ ${SN1[l.stat]} · ${pct(l.p)}${l.safe ? " ⭐" : ""}</li>`).join("")}</ol>
      <p class="sub small">Whole combo comes in ${pct(x.p)} of the time. Only worth it if your bookmaker pays more than <b>${fx(x.fair_odds, 2)}</b> for it.</p>
      ${R ? "" : addBtn(x.legs.map(l => ({ game: g.id, league: g.league, type: "player", side: l.side, pid: l.pid, stat: l.stat, dir: "over", line: l.line })), `+ Add these ${x.n} to my bet`)}</details>`; };
  return `<section class="section"><h2>Suggested combo</h2>
    <div class="stack">${ps.map(one).join("")}</div>
    <p class="sub small">Usual bookmaker milestones (NBA: points 10+, rebounds 4+, assists 4+, threes 2+, combined 15+; one lower in Europe) with an 85%+ chance, one per player, ⭐ first, at most 3 per team, so no two legs work against each other. On last season's games these combos came in at least as often as stated: NBA 84% (4 legs) and 79% (5 legs), EuroLeague 80% and 77%. A leg whose player doesn't play is usually void at bookmakers.</p></section>`;
}
const addAttr = leg => `data-addleg="${esc(JSON.stringify(leg))}"`;
const addBtn = (leg, label = "+") => `<button class="addb" type="button" ${addAttr(leg)} aria-label="Add to my bet">${label}</button>`;
function toast(msg) {
  let t = document.getElementById("toast");
  if (!t) { t = document.createElement("div"); t.id = "toast"; t.setAttribute("role", "status"); document.body.appendChild(t); }
  t.innerHTML = msg; t.classList.add("on"); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove("on"), 3500);
}
function bindAddLegs(root) {
  root.querySelectorAll("[data-addleg]").forEach(b => b.addEventListener("click", e => {
    e.preventDefault(); e.stopPropagation();
    let legs = JSON.parse(b.dataset.addleg); if (!Array.isArray(legs)) legs = [legs];
    let added = 0;
    for (const leg of legs) {
      const same = BET.some(x => JSON.stringify(x) === JSON.stringify(leg));
      if (!same) { BET.push(leg); added++; }
    }
    saveBet();
    toast(added ? `Added to <a href="#/bet">My bet</a> · ${BET.length} leg${BET.length === 1 ? "" : "s"}` : `Already in <a href="#/bet">My bet</a>`);
  }));
}
function playerCallsSection(P, g, R) {
  const list = P.player_calls || [];
  if (!list.length) return "";
  const res = R && R.player_calls ? Object.fromEntries(R.player_calls.map(c => [`${c.pid}|${c.stat}|${c.dir || "over"}`, c])) : {};
  const hitsOf = c => { const pl = ((P.players || {})[c.side] || []).find(p => p.id === c.pid); const st = pl && pl.stats[c.stat];
    return st ? ((c.dir || "over") === "under" ? st.under_hits : st.call_hits) : null; };
  const order = PSTATS;
  const team = side => {
    const by = new Map();
    for (const c of list.filter(c => c.side === side)) { if (!by.has(c.pid)) by.set(c.pid, []); by.get(c.pid).push(c); }
    if (!by.size) return "";
    const rows = [...by.values()].map(cs => {
      cs.sort((a, b) => (b.safe ? 1 : 0) - (a.safe ? 1 : 0) || order.indexOf(a.stat) - order.indexOf(b.stat) || (a.dir === "under") - (b.dir === "under"));
      return `<div class="pc-row"><b>${esc(cs[0].name)}</b><div>${cs.map(c => {
        const r = res[`${c.pid}|${c.stat}|${c.dir || "over"}`], h = hitsOf(c);
        const mark = r ? (r.ok == null ? ' <span class="sub">void</span>' : ` <span class="${r.ok ? "pos" : "neg"}">${r.ok ? "✓" : "✗"}&nbsp;${r.actual}</span>`) : "";
        const leg = { game: g.id, league: g.league, type: "player", side: c.side, pid: c.pid, stat: c.stat, dir: c.dir || "over", line: c.line };
        return `<span class="pc ${(c.dir || "over")}${c.safe ? " safe" : ""}">${c.safe ? "⭐ " : ""}${(c.dir || "over") === "under" ? `${Math.floor(c.line)} or fewer` : `${Math.ceil(c.line)}+`} ${SN1[c.stat]} · <b>${pct(c.p)}</b>${h != null ? ` <span class="sub">(${h}/10)</span>` : ""}${mark}${R ? "" : addBtn(leg)}</span>`;
      }).join("")}</div></div>`;
    }).join("");
    const mine = list.filter(c => c.side === side), nsafe = mine.filter(c => c.safe).length;
    return `<details class="card pct-t fold"><summary><b>${esc(g[side].short)}</b><span class="sub small">${mine.length} lines${nsafe ? ` · ⭐ ${nsafe}` : ""}</span></summary>${rows}</details>`;
  };
  const hit = R && R.player_calls ? R.player_calls.filter(c => c.ok != null) : [];
  return `<section class="section"><h2>Player calls ${hit.length ? callScore(hit.filter(c => c.ok).length, hit.length) : ""}</h2>
    <p class="legend"><span class="pc safe">⭐ 20+ pts</span> safest (≈93% hit) <span class="pc over">20+ pts</span> he reaches it <span class="pc under">30 or fewer</span> he stays at or below</p>
    <div class="stack">${team("home")}${team("away")}${conflictsBox(P, g)}</div>
    <p class="sub small">Everything each player reaches with at least an 85% chance: "20+ pts" is the highest figure he should reach, "30 or fewer" the lowest he should stay at or below. In brackets, how many of his last 10 games met it. ⭐ Safest: chance 90%+, 25+ expected minutes and met it in all of his last 10 games — on last season's real games these hit 92.7% in the NBA and 93.8% in the EuroLeague. If he doesn't play, it's void. Check line-ups first, especially in Europe, where there is no injury report.</p></section>`;
}
function bindCalc(P) {
  const f = app.querySelector("[data-calc]"); if (!f) return;
  const out = app.querySelector("[data-co]");
  const upd = () => {
    const [s, i] = f.querySelector("[data-cp]").value.split("|"), k = f.querySelector("[data-cs]").value;
    const p = P.players[s][+i], st = p.stats[k], line = cleanLine(f.querySelector("[data-cl]").value);
    if (!st) { out.textContent = ""; return; }
    if (line == null) { out.innerHTML = `Expected ${SN1[k]} for ${esc(p.name)}: <b>${fx(st.mu)}</b>. Type the bookmaker's line to see the chances.`; return; }
    out.innerHTML = `${esc(p.name)} · ${SN[k]} (expected ${fx(st.mu)}): ${lineAnswer(nbOver(line, st.mu, st.alpha), line)}`;
  };
  f.addEventListener("input", upd); f.addEventListener("change", upd); upd();
}
function bindTotalCalc(P) {
  app.querySelectorAll("[data-tcalc]").forEach(f => {
    const s = P.stats[f.dataset.tcalc], out = f.querySelector("[data-tco]"), inp = f.querySelector("input");
    const upd = () => { const line = cleanLine(inp.value);
      if (line == null) { out.textContent = ""; return; }
      const po = normOver(line, s.total, s.sd_total), best = Math.max(po, 1 - po);
      out.innerHTML = `Over ${pct(po)} · Under ${pct(1 - po)}${best >= 0.85 ? ' <b class="pos">85%+</b>' : ""}`; };
    inp.addEventListener("input", upd);
  });
}
function compareSection(M) {
  const g = M.game, A = M.avgs;
  if (!A.home || !A.away) return "";
  const [ch, ca] = pairColors(g.home, g.away);
  const row = (lab, a, b) => { const mx = Math.max(a || 0, b || 0) || 1; return `<div class="a"><span class="v">${fx(a)}</span><span class="bar"><i style="width:${(a || 0) / mx * 100}%;background:${ch}"></i></span></div><div class="lab">${lab}</div><div class="b"><span class="bar"><i style="width:${(b || 0) / mx * 100}%;background:${ca}"></i></span><span class="v">${fx(b)}</span></div>`; };
  return `<section class="section"><h2>This season compared</h2><div class="card"><div class="cmp">
    <div class="a"><b>${esc(g.home.short)}</b></div><div class="lab"></div><div class="b"><b>${esc(g.away.short)}</b></div>
    ${STATS.map(k => row(`${SN[k]} for`, A.home.for[k], A.away.for[k]) + row(`${SN[k]} against`, A.home.against[k], A.away.against[k])).join("")}</div></div></section>`;
}
function boxSection(g) {
  if (!g.players) return "";
  const tab = s => `<div class="tbl-wrap"><table class="t"><thead><tr><th class="l">${esc(g[s].short)}</th><th>Min</th><th>Pts</th><th>Reb</th><th>Ast</th><th>3PM</th></tr></thead><tbody>
    ${g.players[s].slice().sort((a, b) => b.min - a.min).map(p => `<tr><td class="l">${esc(p.name)}${p.starter ? "" : ' <span class="sub small">· bench</span>'}</td><td>${fx(p.min, 0)}</td><td class="num">${p.pts}</td><td>${p.reb}</td><td>${p.ast}</td><td>${p.fg3m}/${p.fg3a ?? "–"}</td></tr>`).join("")}
    ${g.box ? `<tr class="hi"><td class="l"><b>Team</b></td><td></td><td class="num">${g.box[s].pts}</td><td>${g.box[s].reb ?? "–"}</td><td>${g.box[s].ast ?? "–"}</td><td>${g.box[s].fg3m ?? "–"}/${g.box[s].fg3a ?? "–"}</td></tr>` : ""}</tbody></table></div>`;
  return `<section class="section"><h2>Box score</h2><div class="grid2">${tab("home")}${tab("away")}</div></section>`;
}
function outSection(P, g) {
  if (!P.out || (!P.out.home.length && !P.out.away.length)) return "";
  const li = o => `<li>${esc(o.name)} <span class="pill">${esc(o.status)}</span>${o.effect ? ` <span class="sub small">· ${sgn(o.margin)} to the expected margin</span>` : ` <span class="sub small">· ${o.long ? "already out for a while: the rating has adjusted" : "no effect on the estimate"}</span>`}</li>`;
  return `<section class="section"><h2>Absences</h2><div class="grid2">${["home", "away"].map(s => `<div class="card"><h3>${esc(g[s].short)}</h3>${P.out[s].length ? `<ul>${P.out[s].map(li).join("")}</ul>` : '<p class="sub">None on the report.</p>'}</div>`).join("")}</div>
    <p class="sub small">ESPN injury report (NBA only). Effects measured on real NBA games: per point a missing rotation player averages, his team's expected margin drops about 0.13 (team-mates absorb most of his scoring, and they get more minutes and shots in the player estimates). Doubtful players are not taken off.</p></section>`;
}
async function renderMatch(id) {
  setNav("liga");
  const M = await get(`match/${encodeURIComponent(id)}.json`);
  const g = M.game, P = M.prediction, R = M.result;
  title(`${g.home.short} - ${g.away.short}`);
  const fin = g.status === "final" && g.score;
  const [ch, ca] = pairColors(g.home, g.away);
  const when = new Date(g.date);
  const side = s => `<div class="side">${disc(g[s], "lg")}${teamLink(g[s])}<span class="rec">${M.records[s] ? `${M.records[s]}${M.pos[s] ? ` · ${ord(M.pos[s])}` : ""}` : ""}${P && P.rest && P.rest[s] ? " · back-to-back" : ""}</span></div>`;
  let mid;
  if (P && P.live && g.status === "live") mid = `<div class="lab">Live${P.live.period ? ` · ${P.live.period > 4 ? "OT" : "Q" + P.live.period}${P.live.clock ? " " + esc(P.live.clock) : ""}` : ""}</div><div class="big">${P.live.score.home}<span style="opacity:.5"> - </span>${P.live.score.away}</div><div class="lab">projected final ${P.score.home}-${P.score.away}</div>`;
  else if (fin) mid = `<div class="lab">Final</div><div class="big">${g.score.home}<span style="opacity:.5"> - </span>${g.score.away}</div>${P ? `<div class="lab">expected ${P.score.home}-${P.score.away}</div>` : ""}`;
  else if (P) mid = `<div class="lab">Expected score</div><div class="big exp">${P.score.home}<span style="opacity:.5"> - </span>${P.score.away}</div>`;
  else mid = `<div class="big exp">vs</div>`;
  const heroBg = `linear-gradient(100deg, ${ch} 0%, var(--court) 42%, var(--court) 58%, ${ca} 100%)`;
  let calls = "";
  if (P && P.calls && P.calls.length) {
    const resC = R ? Object.fromEntries(R.calls.map(c => [c.stat, c])) : {};
    calls = `<section class="section"><h2>Calls ${R ? callScore(R.calls_hit, R.calls.length) : ""}</h2><div class="grid">${P.calls.map(c => {
      const r = resC[c.stat];
      const txt = c.stat === "win" ? `${esc(g[c.pick].short)} win` : `${c.side === "over" ? "Over" : "Under"} ${fx(c.line)} ${SN1[c.stat]}`;
      const tleg = c.stat === "win" ? { game: g.id, league: g.league, type: "winner", side: c.pick }
        : c.stat === "pts" ? { game: g.id, league: g.league, type: "total", dir: c.side, line: c.line } : null;
      return `<div class="card"><span class="sub small">${SN[c.stat]}</span><div class="num" style="font-size:1.35rem">${txt}${tleg && !R && g.status !== "final" ? addBtn(tleg) : ""}</div><span class="sub">${pct(c.p)} chance</span>${r ? `<div class="${r.ok ? "pos" : "neg"}" style="font-weight:700;margin-top:4px">${r.ok ? "✓ Hit" : "✗ Miss"}</div>` : ""}</div>`;
    }).join("")}</div><p class="sub small">A call is the tightest line with at least an 85% chance, on the side where this game differs from a typical game in the league. Calls are frozen at tip-off.</p></section>`;
  }
  const form = P && P.form ? `<section class="section"><h2>Form</h2><div class="grid2">${["home", "away"].map(s => `<div class="card"><h3>${esc(g[s].short)}</h3><span class="form">${[...P.form[s].str].map(x => `<i class="${x}">${x}</i>`).join("")}</span>
    <p class="sub small" style="margin-top:6px">${P.form[s].games.map(x => `${x.r === "W" ? "Won" : "Lost"} ${sgn(x.diff, 0)} ${x.home ? "vs" : "at"} ${esc(x.opp)}`).join(" · ") || "No games"}</p></div>`).join("")}</div>
    <p class="sub small">For information only: the rating already weights recent games more, so form is not added on top.</p></section>` : "";
  const tile = (label, value) => `<div class="tile"><span>${label}</span><b>${value}</b></div>`;
  const by = (m, side) => `${esc(g[m >= 0 ? "home" : "away"].short)} by ${fx(Math.abs(m))}`;
  let info = "";
  if (P) {
    const tiles = [tile("Expected margin", by(P.margin.mean)),
      tile(`${esc(g[P.spread.fav].short)} wins by ${Math.ceil(P.spread.line)}+`, `${pct(P.spread.p)}${R ? (R.spread_ok ? " · ✓ it did" : " · ✗ it didn't") : ""}`)];
    if (P.market && !P.live) {
      if (P.market.margin != null) tiles.push(tile(`Betting line${P.market.provider ? ` · ${esc(P.market.provider)}` : ""}`, `${by(P.market.margin)}${P.market.total != null ? ` · total ${fx(P.market.total)}` : ""}`));
      tiles.push(tile("Our model alone", `${by(P.market.model_margin)} · total ${fx(P.market.model_total)}`));
      tiles.push(tile("Weight of our model", `${fx(P.market.w_margin * 100, 0)}% margin · ${fx(P.market.w_total * 100, 0)}% total`));
    }
    info = `<div class="tiles">${tiles.join("")}</div>`;
  }
  app.innerHTML = `<div class="mhero" style="background:${heroBg}"><div class="wrap">
      <div class="crumbs">${lgPill(g.league)} <a href="#/liga/${g.league}">${esc(M.league_name)}</a>${g.round ? ` · ${esc(g.round)}` : ""} · ${dFmt.format(when)}${g.league === "acb" && !g.time_known && !fin ? " · time TBC" : ` · ${tFmt.format(when)}`}${g.venue ? ` · ${esc(g.venue)}` : ""}</div>
      <div class="vs">${side("home")}<div class="mid">${mid}</div>${side("away")}</div>
      ${P ? `<div style="max-width:900px;margin:0 auto">${strip(g.home, g.away, P.win, true)}<p style="text-align:center;margin:4px auto 0;font-size:.85rem;color:rgba(233,237,246,.8)">Win probability</p></div>${info}` : ""}
    </div></div>
    <div class="wrap">
    ${P && P.live ? `<p class="note" style="margin-top:14px"><b>Live update</b> (${ago(P.live.at)}, ${fx(P.live.share_played * 100, 0)}% of the game played): chances below add what has already happened to the pre-game expectation for the time left. The track record will judge the estimate frozen before tip-off, not this one. Updates arrive once an hour, so check the live score before betting.</p>` : ""}
    ${P && P.live ? "" : P ? `<p class="sub small" style="margin-top:14px">${P.frozen ? `Estimate frozen at tip-off (made ${ago(P.made_at)})` : `Estimate updated ${ago(P.made_at)}; it is redone on every update until tip-off`}.</p>` : `<p class="note" style="margin-top:20px">${fin ? "There was no estimate before this game." : "Estimates are made for games in the next 14 days."}</p>`}
    ${calls}
    ${P ? playerCallsSection(P, g, R) : ""}
    ${P ? parlaySection(P, g, R) : ""}
    ${P ? `<section class="section"><h2>Expected stats</h2><div class="tabs" role="tablist" data-stabs>${STATS.map((k, i) => `<button role="tab" aria-selected="${i === 0}" data-k="${k}">${SN[k]}</button>`).join("")}</div>
      <div data-sbody>${STATS.map((k, i) => `<div data-k="${k}" ${i ? "hidden" : ""}>${statPanel(k, P, g, R)}</div>`).join("")}</div></section>` : ""}
    ${P ? playersSection(P, g, R) : ""}
    ${P ? playerStatsSection(P, g) : ""}
    ${P ? outSection(P, g) : ""}
    ${boxSection(g)}
    ${form}
    ${compareSection(M)}
    ${M.h2h && M.h2h.length ? `<section class="section"><h2>Head to head this season</h2><div class="grid">${M.h2h.map(c => fixtureCard(c, false)).join("")}</div></section>` : ""}
    </div>`;
  for (const [tabsSel, bodySel] of [["[data-stabs]", "[data-sbody]"], ["[data-ptabs]", "[data-pbody]"], ["[data-qtabs]", "[data-qbody]"]]) {
    const tabs = app.querySelector(tabsSel), body = app.querySelector(bodySel);
    if (!tabs) continue;
    tabs.addEventListener("click", e => {
      const b = e.target.closest("button"); if (!b) return;
      tabs.querySelectorAll("button").forEach(x => x.setAttribute("aria-selected", x === b));
      body.querySelectorAll(":scope > [data-k]").forEach(x => x.hidden = x.dataset.k !== b.dataset.k);
    });
  }
  if (P) { bindCalc(P); bindTotalCalc(P); bindAddLegs(app); }
}

/* ---------- my bet: build a bet, get its chance and what to remove ---------- */
const BET_KEY = "hbn-bet-v1";
const COMBO_PARTS = { pra: ["pts", "reb", "ast"], pr: ["pts", "reb"], pa: ["pts", "ast"], ra: ["reb", "ast"] };
// measured on 2025-26 games (see "How it works"): same player's stats move together; player points with game total
const RHO_P = { nba: { "pts|reb": 0.30, "pts|ast": 0.21, "reb|ast": 0.22, "pts|fg3m": 0.66, "reb|fg3m": 0.12, "ast|fg3m": 0.11 },
  euroliga: { "pts|reb": 0.30, "pts|ast": 0.17, "reb|ast": 0.18, "pts|fg3m": 0.65, "reb|fg3m": 0.12, "ast|fg3m": 0.12 } };
RHO_P.acb = RHO_P.euroliga;
const RHO_TOTAL = { pts: 0.15, pra: 0.12, pr: 0.12, pa: 0.12, fg3m: 0.10, reb: 0.03, ast: 0.03, ra: 0.03 };
let BET = [];
try { BET = JSON.parse(localStorage.getItem(BET_KEY) || "[]"); } catch (e) { BET = []; }
function saveBet() { try { localStorage.setItem(BET_KEY, JSON.stringify(BET)); } catch (e) { /* storage unavailable */ } }

function statCorr(lg, k1, k2, st) {
  const R = RHO_P[lg] || RHO_P.nba, base = ["pts", "reb", "ast", "fg3m"];
  const v = Object.fromEntries(base.map(b => [b, st[b].mu + st[b].alpha * st[b].mu * st[b].mu]));
  const cov = (a, b) => a === b ? v[a] : (R[`${a}|${b}`] ?? R[`${b}|${a}`] ?? 0) * Math.sqrt(v[a] * v[b]);
  const A = COMBO_PARTS[k1] || [k1], B = COMBO_PARTS[k2] || [k2];
  let c = 0, va = 0, vb = 0;
  for (const a of A) for (const b of B) c += cov(a, b);
  for (const a of A) for (const b of A) va += cov(a, b);
  for (const a of B) for (const b of B) vb += cov(a, b);
  return va > 0 && vb > 0 ? c / Math.sqrt(va * vb) : 0;
}
function legInfo(leg, M) {
  const P = M.prediction, g = M.game;
  if (!P) return null;
  const line = leg.line;
  if (leg.type === "player") {
    const pl = ((P.players || {})[leg.side] || []).find(p => p.id === leg.pid);
    if (!pl) return null;
    const st = pl.stats[leg.stat];
    const po = nbOver(line, st.mu, st.alpha);
    return { p: leg.dir === "over" ? po : 1 - po, label: `${pl.name} · ${leg.dir === "over" ? `${Math.ceil(line)}+` : `${Math.floor(line)} or fewer`} ${SN1[leg.stat]}`, exp: st.mu, st: pl.stats };
  }
  if (leg.type === "total") { const s = P.stats.pts, po = normOver(line, s.total, s.sd_total);
    return { p: leg.dir === "over" ? po : 1 - po, label: `Game total ${leg.dir} ${fx(line)} pts`, exp: s.total }; }
  if (leg.type === "winner") return { p: P.win[leg.side], label: `${g[leg.side].short} to win` };
  if (leg.type === "spread") { const m = leg.side === "home" ? P.margin.mean : -P.margin.mean, po = normOver(line, m, P.margin.sd);
    return { p: po, label: `${g[leg.side].short} to win by more than ${fx(line)}` }; }
  return null;
}
function legRho(a, b, ia, ib) {
  if (a.game !== b.game) return 0;
  const lg = a.league;
  const sa = a.dir === "under" ? -1 : 1, sb = b.dir === "under" ? -1 : 1;
  if (a.type === "player" && b.type === "player" && a.pid === b.pid) return sa * sb * statCorr(lg, a.stat, b.stat, ia.st);
  const tp = a.type === "total" && b.type === "player" ? [a, b] : b.type === "total" && a.type === "player" ? [b, a] : null;
  if (tp) return (tp[0].dir === "under" ? -1 : 1) * (tp[1].dir === "under" ? -1 : 1) * (RHO_TOTAL[tp[1].stat] || 0);
  return 0;
}
function invPhi(p) { p = Math.min(Math.max(p, 1e-9), 1 - 1e-9); let lo = -9, hi = 9; for (let i = 0; i < 60; i++) { const m = (lo + hi) / 2; if (0.5 * (1 + erf(m / Math.SQRT2)) < p) lo = m; else hi = m; } return (lo + hi) / 2; }
function jointChance(legs, infos, skip = -1) {
  const idx = legs.map((_, i) => i).filter(i => i !== skip);
  const n = idx.length;
  if (!n) return 1;
  // Gaussian copula: correlated normals, each leg wins when its normal is below its threshold
  const R = idx.map(i => idx.map(j => i === j ? 1 : legRho(legs[i], legs[j], infos[i], infos[j])));
  const L = R.map(r => r.map(() => 0));
  for (let i = 0; i < n; i++) for (let j = 0; j <= i; j++) {
    let s = R[i][j]; for (let k = 0; k < j; k++) s -= L[i][k] * L[j][k];
    L[i][j] = i === j ? Math.sqrt(Math.max(s, 1e-6)) : s / L[j][j];
  }
  const thr = idx.map(i => invPhi(infos[i].p));
  let seed = 12345; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
  const gauss = () => { let u = 0; while (u === 0) u = rnd(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * rnd()); };
  const N = 20000; let win = 0;
  for (let t = 0; t < N; t++) {
    const z = idx.map(gauss); let ok = true;
    for (let i = 0; i < n && ok; i++) { let x = 0; for (let k = 0; k <= i; k++) x += L[i][k] * z[k]; if (x > thr[i]) ok = false; }
    if (ok) win++;
  }
  return win / N;
}

async function renderBet() {
  setNav("bet"); title("My bet");
  const H = await get("home.json");
  const games = H.upcoming.filter(c => c.status !== "final");
  const ms = {};
  await Promise.all([...new Set(BET.map(l => l.game))].map(async id => { try { ms[id] = await get(`match/${encodeURIComponent(id)}.json`); } catch (e) { /* gone */ } }));
  BET = BET.filter(l => ms[l.game] && ms[l.game].prediction && ms[l.game].game.status !== "final");
  saveBet();
  const infos = BET.map(l => legInfo(l, ms[l.game]));
  const ok = infos.every(Boolean);
  const total = BET.length && ok ? jointChance(BET, infos) : null;
  const naive = BET.length && ok ? infos.reduce((a, x) => a * x.p, 1) : null;
  // removal advice
  let advice = "";
  if (BET.length >= 2 && ok) {
    const opts = BET.map((_, i) => ({ i, p: jointChance(BET, infos, i) })).sort((a, b) => b.p - a.p);
    const best = opts[0];
    const weak = infos.map((x, i) => ({ i, p: x.p })).filter(x => x.p < 0.7);
    const conf = [];
    for (let i = 0; i < BET.length; i++) for (let j = i + 1; j < BET.length; j++) {
      const r = legRho(BET[i], BET[j], infos[i], infos[j]);
      if (r < -0.05) conf.push([i, j]);
    }
    advice = `<div class="card" style="margin-top:12px"><h3>Recommendation</h3><ul class="cl">
      <li>Remove <b>${esc(infos[best.i].label)}</b> (${pct(infos[best.i].p)} on its own): your bet goes from <b>${pct(total)}</b> to <b>${pct(best.p)}</b>.</li>
      ${weak.length ? `<li>Weak legs (under 70%): ${weak.map(w => `<b>${esc(infos[w.i].label)}</b> ${pct(w.p)}`).join(", ")}. These are the ones most likely to sink the bet.</li>` : ""}
      ${conf.length ? `<li>⚠️ These work against each other: ${conf.map(([i, j]) => `<b>${esc(infos[i].label)}</b> + <b>${esc(infos[j].label)}</b>`).join("; ")}. Keep only one.</li>` : ""}
      ${opts.length > 2 ? `<li>If you remove two: <b>${esc(infos[opts[0].i].label)}</b> and <b>${esc(infos[opts[1].i].label)}</b> → ${pct(jointChance(BET.filter((_, k) => k !== opts[0].i && k !== opts[1].i), infos.filter((_, k) => k !== opts[0].i && k !== opts[1].i)))}.</li>` : ""}
    </ul></div>`;
  }
  const oddsIn = (() => { try { return sessionStorage.getItem("hbn-odds") || ""; } catch (e) { return ""; } })();
  app.innerHTML = `<div class="wrap"><section class="hero"><h1>My bet</h1>
    <p>Build your bet leg by leg, from one or several games. You'll see the chance of each leg, of the whole bet (taking into account legs that work against each other), and what to remove to make it safer.</p></section>
    <section class="section"><h2>Add a leg</h2><div class="card"><form class="calc betform" onsubmit="return false">
      <select data-bg aria-label="Game"><option value="">Choose a game…</option>${games.map(c => `<option value="${esc(c.id)}">${esc(LEAGUES[c.league])} · ${esc(c.home.short)} – ${esc(c.away.short)} · ${sFmt.format(new Date(c.date))}</option>`).join("")}</select>
      <div data-bf class="calc" style="margin:0"></div>
    </form><p data-bmsg class="sub small"></p></div></section>
    <section class="section"><h2>Your bet ${BET.length ? `<span class="sub small">${BET.length} legs</span>` : ""}</h2>
    ${BET.length ? `<div class="card"><ol class="legs">${BET.map((l, i) => { const x = infos[i];
        return `<li>${x ? `${esc(x.label)} <span class="sub">· ${esc(ms[l.game].game.home.short)} – ${esc(ms[l.game].game.away.short)}</span> · <b class="${x.p >= 0.85 ? "pos" : x.p < 0.7 ? "neg" : ""}">${pct(x.p)}</b>${x.exp != null ? ` <span class="sub small">(expected ${fx(x.exp)})</span>` : ""}` : "leg no longer available"} <button class="lnk edit" data-ed="${i}">edit</button> <button class="lnk" data-rm="${i}">remove</button>
          <div class="calc legedit" data-edbox="${i}" hidden></div></li>`; }).join("")}</ol>
      <div class="kpis" style="margin-top:10px"><div class="kpi"><div class="v">${total != null ? pct(total) : "–"}</div><div class="l">chance the whole bet comes in${naive != null && Math.abs(naive - total) >= 0.01 ? ` (${pct(naive)} if the legs were unrelated)` : ""}</div></div>
        <div class="kpi"><div class="v">${total ? fx(1 / total, 2) : "–"}</div><div class="l">minimum odds for it to be worth it</div></div></div>
      <form class="mini" onsubmit="return false"><label for="bo">Your bookmaker's odds</label><input id="bo" data-bo type="text" inputmode="decimal" placeholder="e.g. 1.85" value="${esc(oddsIn)}"><span data-bov class="sub"></span></form>
      <button class="lnk" data-clear style="margin-top:8px">Clear the bet</button></div>${advice}`
    : `<p class="empty">No legs yet. Choose a game above to add one.</p>`}
    <p class="sub small" style="margin-top:12px">Chances come from the site's model (player chances, game total, winner, margin). Legs from different games, and different players, are treated as unrelated (measured: team-mates barely affect each other). The same player's stats, and a player's points with the game total, are linked as measured on last season's games. In-progress games use the live update. Your bet is kept only in this browser.</p></section></div>`;
  // events
  const gsel = app.querySelector("[data-bg]"), bf = app.querySelector("[data-bf]"), msg = app.querySelector("[data-bmsg]");
  gsel.addEventListener("change", async () => {
    bf.innerHTML = ""; msg.textContent = "";
    if (!gsel.value) return;
    let M; try { M = await get(`match/${encodeURIComponent(gsel.value)}.json`); } catch (e) { msg.textContent = "This game has no estimate yet."; return; }
    const P = M.prediction, g = M.game;
    if (!P) { msg.textContent = "This game has no estimate yet."; return; }
    const players = ["home", "away"].flatMap(s => ((P.players || {})[s] || []).map(p => ({ s, p })));
    bf.innerHTML = `<select data-bt aria-label="Type"><option value="player">Player</option><option value="total">Game total points</option><option value="winner">Winner</option><option value="spread">Win by more than</option></select>
      <span data-bx class="calc" style="margin:0"></span>`;
    const bt = bf.querySelector("[data-bt]"), bx = bf.querySelector("[data-bx]");
    const draw = () => {
      const t = bt.value;
      if (t === "player") bx.innerHTML = `<select data-bp aria-label="Player">${players.map(({ s, p }) => `<option value="${s}|${esc(p.id)}">${esc(p.name)} (${esc(g[s].short)})</option>`).join("")}</select>
        <select data-bs aria-label="Stat">${PSTATS.map(k => `<option value="${k}">${SN[k]}</option>`).join("")}</select>
        <select data-bd aria-label="Over or under"><option value="over">or more (X+)</option><option value="under">or fewer</option></select>
        <input data-bl type="text" inputmode="decimal" placeholder="e.g. 20" aria-label="Number"><button class="btn" data-add>Add</button>`;
      else if (t === "total") bx.innerHTML = `<select data-bd aria-label="Over or under"><option value="over">Over</option><option value="under">Under</option></select>
        <input data-bl type="text" inputmode="decimal" placeholder="e.g. 224.5" aria-label="Line"><button class="btn" data-add>Add</button>`;
      else bx.innerHTML = `<select data-bw aria-label="Team"><option value="home">${esc(g.home.short)}</option><option value="away">${esc(g.away.short)}</option></select>
        ${t === "spread" ? `<input data-bl type="text" inputmode="decimal" placeholder="e.g. 5.5" aria-label="Points">` : ""}<button class="btn" data-add>Add</button>`;
      bx.querySelector("[data-add]").addEventListener("click", () => {
        const leg = { game: g.id, league: g.league, type: t };
        const raw = bx.querySelector("[data-bl]") ? parseFloat(bx.querySelector("[data-bl]").value.replace(",", ".")) : null;
        if (t !== "winner" && (raw == null || isNaN(raw))) { msg.textContent = "Type a number first."; return; }
        if (t === "player") {
          const [s, pid] = bx.querySelector("[data-bp]").value.split("|");
          Object.assign(leg, { side: s, pid, stat: bx.querySelector("[data-bs]").value, dir: bx.querySelector("[data-bd]").value });
          leg.line = Number.isInteger(raw) ? (leg.dir === "over" ? raw - 0.5 : raw + 0.5) : raw;
        } else if (t === "total") { leg.dir = bx.querySelector("[data-bd]").value; leg.line = raw; }
        else { leg.side = bx.querySelector("[data-bw]").value; if (t === "spread") leg.line = raw; }
        BET.push(leg); saveBet(); renderBet();
      });
    };
    bt.addEventListener("change", draw); draw();
  });
  app.querySelectorAll("[data-rm]").forEach(b => b.addEventListener("click", () => { BET.splice(+b.dataset.rm, 1); saveBet(); renderBet(); }));
  // edit a leg in place
  app.querySelectorAll("[data-ed]").forEach(b => b.addEventListener("click", () => {
    const i = +b.dataset.ed, l = BET[i], M = ms[l.game], box = app.querySelector(`[data-edbox="${i}"]`);
    if (!box.hidden) { box.hidden = true; return; }
    const g = M.game, show = l.type === "player" ? (l.dir === "over" ? Math.ceil(l.line) : Math.floor(l.line)) : l.line;
    const dirSel = (over, under) => `<select data-ed-d aria-label="Over or under"><option value="over" ${l.dir === "over" ? "selected" : ""}>${over}</option><option value="under" ${l.dir === "under" ? "selected" : ""}>${under}</option></select>`;
    const teamSel = `<select data-ed-w aria-label="Team"><option value="home" ${l.side === "home" ? "selected" : ""}>${esc(g.home.short)}</option><option value="away" ${l.side === "away" ? "selected" : ""}>${esc(g.away.short)}</option></select>`;
    const num = `<input data-ed-l type="text" inputmode="decimal" value="${show ?? ""}" aria-label="Number">`;
    box.innerHTML = (l.type === "player" ? `<select data-ed-s aria-label="Stat">${PSTATS.map(k => `<option value="${k}" ${k === l.stat ? "selected" : ""}>${SN[k]}</option>`).join("")}</select>${dirSel("or more (X+)", "or fewer")}${num}`
      : l.type === "total" ? `${dirSel("Over", "Under")}${num}`
      : l.type === "spread" ? `${teamSel}${num}` : teamSel) + `<button class="btn" data-ed-save>Save</button>`;
    box.hidden = false;
    box.querySelector("[data-ed-save]").addEventListener("click", () => {
      const q = sel => box.querySelector(sel);
      const raw = q("[data-ed-l]") ? parseFloat(q("[data-ed-l]").value.replace(",", ".")) : null;
      if (q("[data-ed-l]") && (raw == null || isNaN(raw))) { q("[data-ed-l]").focus(); return; }
      if (l.type === "player") {
        l.stat = q("[data-ed-s]").value; l.dir = q("[data-ed-d]").value;
        l.line = Number.isInteger(raw) ? (l.dir === "over" ? raw - 0.5 : raw + 0.5) : raw;
      } else if (l.type === "total") { l.dir = q("[data-ed-d]").value; l.line = raw; }
      else { l.side = q("[data-ed-w]").value; if (l.type === "spread") l.line = raw; }
      saveBet(); renderBet();
    });
  }));
  const cl = app.querySelector("[data-clear]"); if (cl) cl.addEventListener("click", () => { BET = []; saveBet(); renderBet(); });
  const bo = app.querySelector("[data-bo]");
  if (bo) { const upd = () => { const o = parseFloat(bo.value.replace(",", ".")); const out = app.querySelector("[data-bov]");
      try { sessionStorage.setItem("hbn-odds", bo.value); } catch (e) { /* ignore */ }
      if (!o || !total) { out.textContent = ""; return; }
      const ev = total * o - 1;
      out.innerHTML = ev >= 0 ? `<b class="pos">Worth it</b>: on average you'd get back ${fx((1 + ev) * 100, 0)}% of what you stake` : `<b class="neg">Not worth it</b>: you'd need odds of at least ${fx(1 / total, 2)}; on average you'd lose ${fx(-ev * 100, 0)}% of what you stake`; };
    bo.addEventListener("input", upd); upd(); }
}

/* ---------- player calls ---------- */
async function renderProps(q) {
  setNav("props"); title("Player calls");
  const D = await get("props.json");
  const [flg, fst, fsf] = ((q || "all|all|all") + "|all").split("|");
  const list = D.calls.filter(c => (flg === "all" || c.league === flg) && (fst === "all" || c.stat === fst) && (fsf !== "safe" || c.safe));
  const chip = (val, cur, label, other, first) => `<a href="#/props/${first ? `${val}|${other}` : `${other}|${val}`}|${fsf}" ${val === cur ? 'aria-current="page"' : ""}>${label}</a>`;
  const sfChip = (val, label) => `<a href="#/props/${flg}|${fst}|${val}" ${val === fsf ? 'aria-current="page"' : ""}>${label}</a>`;
  const groups = new Map();
  for (const c of list) { if (!groups.has(c.game)) groups.set(c.game, []); groups.get(c.game).push(c); }
  const body = [...groups.values()].map(cs => { const c0 = cs[0];
    return `<div class="card" style="margin-bottom:12px"><div class="fx-top"><a href="#/partido/${encodeURIComponent(c0.game)}" style="color:inherit;font-weight:700;text-decoration:none">${esc(c0.home)} – ${esc(c0.away)}</a><span class="sub small">${lgPill(c0.league)} ${dFmt.format(new Date(c0.date))}${c0.time_tbc ? "" : ` · ${tFmt.format(new Date(c0.date))}`}</span></div>
      <div class="tbl-wrap"><table class="t"><thead><tr><th class="l">Player</th><th class="l">Call</th><th>Chance</th><th>Expected</th><th title="Games in his last 10 over the line">Last 10</th></tr></thead><tbody>
      ${cs.map(c => `<tr><td class="l">${esc(c.player)} <span class="sub small">· ${esc(c.team)}</span></td><td class="l">${c.safe ? "⭐ " : ""}${(c.dir || "over") === "under" ? `${Math.floor(c.line)} or fewer` : `${Math.ceil(c.line)}+`} ${SN1[c.stat]}</td><td class="num">${pct(c.p)}</td><td>${fx(c.mu)}</td><td>${c.hits != null ? `${c.hits}/10` : ""}</td></tr>`).join("")}</tbody></table></div></div>`; }).join("");
  app.innerHTML = `<div class="wrap"><section class="hero"><h1>Player calls</h1>
    <p>Every player line with at least an 85% chance (over and under), for games in the next 3 days. Open a game to check any other line from your bookmaker.</p>
    <div class="chips">${chip("all", flg, "All leagues", fst, true)}${Object.entries(LEAGUES).map(([k, v]) => chip(k, flg, v, fst, true)).join("")}</div>
    <div class="chips">${chip("all", fst, "All stats", flg, false)}${PSTATS.map(k => chip(k, fst, SN[k], flg, false)).join("")}</div>
    <div class="chips">${sfChip("all", "All 85%+ calls")}${sfChip("safe", "⭐ Safest only")}</div></section>
    <p class="note">An 85% line is usually far from what the player is expected to do (well below for overs, well above for unders), so bookmakers pay little for it. These are statistical chances, not certainties: about 1 in 9 such calls still misses. ⭐ Safest (chance 90%+, 25+ expected minutes, met it in all of his last 10) hit 92.7% in the NBA and 93.8% in the EuroLeague on last season's games — about 1 in 14 still misses.</p>
    <section class="section">${body || '<p class="empty">No player calls for these filters right now.</p>'}</section></div>`;
}

/* ---------- track record ---------- */
function calibSvg(bins) {
  const W = 300, H = 220, pad = 40, sx = p => pad + (p - 0.5) / 0.5 * (W - pad - 10), sy = p => H - pad - (p - 0.5) / 0.5 * (H - pad - 10);
  const pts = bins.filter(b => b.n >= 5);
  return `<svg class="calib" viewBox="0 0 ${W} ${H}" role="img" aria-label="Calibration: chance given vs actual hit rate">
    <line x1="${sx(0.5)}" y1="${sy(0.5)}" x2="${sx(1)}" y2="${sy(1)}" stroke="currentColor" stroke-opacity=".3" stroke-dasharray="4 4"/>
    ${[0.5, 0.75, 1].map(v => `<text x="${sx(v)}" y="${H - 12}" font-size="11" text-anchor="middle" fill="currentColor" opacity=".6">${v * 100}%</text><text x="${pad - 6}" y="${sy(v) + 4}" font-size="11" text-anchor="end" fill="currentColor" opacity=".6">${v * 100}%</text>`).join("")}
    ${pts.map(b => `<circle cx="${sx(b.p)}" cy="${sy(Math.max(0.5, Math.min(1, b.hit)))}" r="${4 + Math.sqrt(b.n) / 2}" fill="var(--ball)" fill-opacity=".85"><title>${pct(b.p)} given · ${pct(b.hit)} actual · ${b.n} games</title></circle>`).join("")}
  </svg><p class="sub small">Horizontal: chance given to the favourite. Vertical: how often they won. The closer to the diagonal, the better calibrated.</p>`;
}
function summaryBlock(S, label) {
  if (!S || !S.n) return `<p class="empty">No games scored yet.</p>`;
  const duel = (m, b, lab) => { const mx = Math.max(m, b); return `<div class="duel"><span class="small">Model</span><span class="bar"><i style="width:${m / mx * 100}%;background:var(--ball)"></i></span><span class="num">${fx(m, 3)}</span>
    <span class="small">${lab}</span><span class="bar"><i style="width:${b / mx * 100}%;background:var(--muted)"></i></span><span class="num">${fx(b, 3)}</span></div>`; };
  return `<div class="kpis">
      <div class="kpi"><div class="v">${S.n}</div><div class="l">games ${label}</div></div>
      <div class="kpi"><div class="v">${pct(S.win_acc)}</div><div class="l">winner right (average chance given: ${pct(S.win_p)})</div></div>
      ${S.calls ? `<div class="kpi"><div class="v">${pct(S.calls.hit)}</div><div class="l">of ${S.calls.n} calls came true (average chance: ${pct(S.calls.p)})</div></div>` : ""}
      <div class="kpi"><div class="v">${pct(S.spread_acc)}</div><div class="l">favourite won by more than the margin line</div></div>
      ${S.player_calls ? `<div class="kpi"><div class="v">${pct(S.player_calls.hit)}</div><div class="l">of ${S.player_calls.n.toLocaleString("en-GB")} player calls came true (average chance: ${pct(S.player_calls.p)}; ${S.player_calls.void.toLocaleString("en-GB")} void)</div></div>` : ""}</div>
    ${S.parlays ? `<div class="kpis" style="margin-top:12px">${["4", "5"].filter(n => S.parlays[n]).map(n => `<div class="kpi"><div class="v">${pct(S.parlays[n].hit, 1)}</div><div class="l">${n}-leg suggested combos came in, of ${S.parlays[n].n} (average chance ${pct(S.parlays[n].p, 1)})</div></div>`).join("")}</div>` : ""}
    ${S.player_calls && S.player_calls.safe ? `<div class="kpis" style="margin-top:12px"><div class="kpi"><div class="v">${pct(S.player_calls.safe.hit, 1)}</div><div class="l">⭐ safest player calls came true, of ${S.player_calls.safe.n.toLocaleString("en-GB")} (average chance ${pct(S.player_calls.safe.p, 1)})</div></div></div>` : ""}
    ${S.player_calls ? `<div class="tbl-wrap" style="margin-top:14px"><table class="t"><thead><tr><th class="l">Player calls</th><th>Calls</th><th>Hit rate</th><th>Avg chance</th></tr></thead><tbody>
      ${PSTATS.flatMap(k => ["over", "under"].map(d => [k, d])).map(([k, d]) => { const c = S.player_calls.by[`${k}|${d}`] || (d === "over" ? S.player_calls.by[k] : null); if (!c) return ""; return `<tr><td class="l">${SN[k]} · ${d === "over" ? "X+" : "X or fewer"}</td><td>${c.n.toLocaleString("en-GB")}</td><td>${pct(c.hit, 1)}</td><td>${pct(c.p, 1)}</td></tr>`; }).join("")}</tbody></table></div>` : ""}
    <div class="grid2" style="margin-top:14px"><div class="card"><h3>Win probability error</h3>${duel(S.brier, S.base_brier, "Home court only")}
      <p class="sub small" style="margin-top:8px">Brier score: lower is better. The baseline gives every home team the same chance (the league's home win rate).</p></div>
      <div class="card"><h3>Calibration</h3>${calibSvg(S.calib || [])}</div></div>
    <div class="tbl-wrap" style="margin-top:14px"><table class="t"><thead><tr><th class="l">Stat (game total)</th><th>Model avg error</th><th>League-average error</th><th>Bias</th><th>Calls</th><th>Hit rate</th><th>Avg chance</th></tr></thead><tbody>
      ${["win", ...STATS].map(k => { const st = S.stats[k], c = S.calls && S.calls.by[k];
        return `<tr><td class="l">${SN[k]}</td><td>${st ? fx(st.mae) : "–"}</td><td>${st ? fx(st.base_mae) : "–"}</td><td>${st ? sgn(st.bias) : "–"}</td><td>${c ? c.n : "–"}</td><td>${c ? pct(c.hit) : "–"}</td><td>${c ? pct(c.p) : "–"}</td></tr>`; }).join("")}
    </tbody></table></div>`;
}
async function renderAccuracy() {
  setNav("historial"); title("Track record");
  const A = await get("accuracy.json");
  const rows = (A.recent || []).map(r => `<tr><td class="l">${sFmt.format(new Date(r.date))}</td><td class="l">${lgPill(r.league)}</td><td class="l"><a href="#/partido/${encodeURIComponent(r.id)}">${esc(r.home)} ${r.score[0]}-${r.score[1]} ${esc(r.away)}</a></td><td>${r.win_ok ? '<span class="pos">✓</span>' : '<span class="neg">✗</span>'} ${pct(r.p_pick)}</td><td>${r.stats.pts ? sgn(r.stats.pts.err) : "–"}</td><td>${callScore(r.calls_hit, r.calls.length)}</td><td>${r.pc_n ? callScore(r.pc_hit, r.pc_n) : "–"}</td></tr>`).join("");
  const bt = Object.entries(A.backtest || {});
  app.innerHTML = `<div class="wrap"><section class="hero"><h1>Track record</h1><p>Every estimate is frozen at tip-off and compared with what happened. This is where you see whether the chances are worth what they say.</p></section>
    <section class="section"><h2>All leagues</h2>${summaryBlock(A.overall, "scored")}</section>
    ${Object.entries(A.leagues || {}).filter(([, S]) => S && S.n).map(([lg, S]) => `<section class="section"><h2>${LEAGUES[lg]}</h2>${summaryBlock(S, "scored")}</section>`).join("")}
    ${rows ? `<section class="section"><h2>Latest scored games</h2><div class="tbl-wrap"><table class="t"><thead><tr><th class="l">Date</th><th class="l">League</th><th class="l">Game</th><th>Winner</th><th>Points error</th><th>Calls</th><th>Player calls</th></tr></thead><tbody>${rows}</tbody></table></div></section>` : ""}
    ${bt.length ? `<section class="section"><h2>Test on last season</h2><p class="note">Rather than wait months, the same method was run through last season week by week, using only the games already played at each point. It does not count in the live record above, but it shows what to expect.</p>
      ${bt.map(([lg, S]) => `<h3 style="margin-top:22px">${LEAGUES[lg]} · season ${esc(S.season)}</h3>${summaryBlock(S, "tested")}`).join("")}</section>` : ""}
  </div>`;
}

function renderAbout() {
  setNav("about"); title("How it works");
  const L = (META && META.leagues) || {};
  app.innerHTML = `<div class="wrap"><section class="hero"><h1>How it works</h1></section>
  <section class="section"><h2>Where the data comes from</h2>
    <p>Every 3 hours an automatic job downloads the schedule, results and box scores: the <b>NBA</b> from ESPN's public feed (including its injury report), the <b>EuroLeague</b> from its official API and <b>Liga ACB</b> from the pages of acb.com. ACB has no open data feed, so its website is read directly: that is why it is marked beta, and if the site changes it may stop updating until the reader is adjusted. Team names are always shown exactly as each source publishes them.</p></section>
  <section class="section"><h2>Rating each team</h2>
    <p>For each stat (points, rebounds, assists and threes) the model fits a regression on every game in the league: what a team does is explained as the <b>league average</b>, plus its <b>offence</b>, plus what the <b>opposing defence</b> usually allows, plus <b>home court</b> and, in the NBA, the effect of the <b>second night of a back-to-back</b>. Home court and fatigue are not assumed: they are measured from each league's data${L.nba && L.nba.home_adv != null ? ` (right now, in the NBA, home court is worth ${sgn(L.nba.home_adv)} points and a back-to-back ${sgn(L.nba.b2b)})` : ""}.</p>
    <p>Recent games count more (a game loses half its weight every 60 days in the NBA and every 90 in Europe) and last season counts only 35%, because rosters change. Teams are also pulled towards the average while they have few games, so three good results don't make them runaway favourites.</p></section>
  <section class="section"><h2>From ratings to probabilities</h2>
    <p>Each team's expected points give the expected margin. Its typical error is measured on this season's games (and widened by 8% to stay cautious), and a normal distribution turns it into a <b>win probability</b>. The same goes for each stat's total: for each line (say, over or under 225.5 points) the model works out the chance of finishing above or below it.</p>
    <p>A <b>call</b> for a stat is the tightest line with at least an <b>85% chance</b>, on the side where this game differs from a typical game in the league. If no line gets there, there is no call. The winner is a call too when the favourite has at least 85%. So each game has up to 5 calls, and afterwards the site counts how many came true.</p></section>
  <section class="section"><h2>Betting lines (NBA)</h2>
    <p>ESPN publishes a betting line for each NBA game (who is favourite and by how much, and the total points). Markets see things a model can't, such as late injury news. So the site blends its own estimate with that line, with weights measured on last season's games: it tries every mix and keeps the one that would have predicted best. The game page shows the line, the model's own number and the mix used. Player estimates follow the blended team total. There is no free line for the EuroLeague or ACB, so those use the model alone.</p></section>
  <section class="section"><h2>Absences and players</h2>
    <p>For NBA games in the next two days the injury report is read. What a missing player costs was measured on real NBA games: per point he averages, his team's expected margin drops about 0.13, because team-mates absorb most of his scoring. Those team-mates get more minutes and shots in their own estimates, also by measured amounts. A player who already missed most of the last 10 games counts for nothing, because the rating has already seen the team without him. In expected blowouts (12+ points) NBA bench players get about 14% more, as measured; starters' points barely change.</p>
    <p>For <b>players</b>, the expected number is his per-minute rate (recent games weigh more, last season counts half) × his expected minutes (mostly his last few games) × how much the rival allows of that stat. The chance of going over each line comes from a count distribution whose spread was measured on real games for each league and stat, and checked so that calls said to be about 88% landed about 88% of the time (NBA 2025-26: 31,906 calls, 88.5% said, 89.2% hit). A player call is the highest line he goes over with at least 85%. Player calls are frozen and scored like the rest; if the player doesn't play, the call is void, as at bookmakers. Things the model can't see: late scratches in Europe (there is no injury report), minutes limits and coaching decisions.</p></section>
  <section class="section"><h2>Games in progress</h2>
    <p>Games stay on the site while they are being played. If an hourly update catches a game in progress, the chances are recalculated with what has already happened: the live score and each player's numbers so far, plus the pre-game expectation for the share of the game that is left (with a spread that narrows as time runs out). A player who already has 20 points shows 100% for 20+. These in-game numbers are only for following the game: the track record always judges the estimate frozen just before tip-off.</p></section>
  <section class="section"><h2>Honesty</h2>
    <p>Estimates are redone on every update until tip-off; then they are <b>frozen</b> and never touched again. Afterwards they are compared with the result and summarised in the <a href="#/historial">track record</a>, next to a simple baseline (the league average and home court) to show whether the model adds anything. The GitHub repository's history keeps every version, so anyone can check they existed before the game.</p>
    <p>These are statistical estimates to understand games, not betting advice.</p></section></div>`;
}

/* ---------- search ---------- */
let SEARCH = null;
async function searchData() { if (!SEARCH) SEARCH = await get("search.json"); return SEARCH; }
const norm = s => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
function runSearch(q, D) {
  const n = norm(q.trim());
  if (n.length < 2) return [];
  const teams = D.teams.filter(t => norm(t.name).includes(n) || norm(t.abbr || "") === n).slice(0, 6).map(t => ({ href: `#/equipo/${encodeURIComponent(t.id)}`, label: t.name, sub: LEAGUES[t.league] }));
  const matches = D.matches.filter(m => norm(m.name).includes(n)).slice(0, 6).map(m => ({ href: `#/partido/${encodeURIComponent(m.id)}`, label: m.name, sub: sFmt.format(new Date(m.date)) }));
  return [...teams, ...matches];
}
function bindSearch() {
  const form = document.querySelector("[data-search]"), input = form.querySelector("input"), drop = form.querySelector(".drop");
  let items = [], on = -1;
  const draw = () => { drop.hidden = !items.length; drop.innerHTML = items.map((x, i) => `<a href="${x.href}" class="${i === on ? "on" : ""}"><span>${esc(x.label)}</span><span class="sub small">${esc(x.sub)}</span></a>`).join(""); };
  input.addEventListener("input", async () => { items = runSearch(input.value, await searchData()); on = -1; draw(); });
  input.addEventListener("keydown", e => {
    if (e.key === "ArrowDown") { on = Math.min(items.length - 1, on + 1); draw(); e.preventDefault(); }
    else if (e.key === "ArrowUp") { on = Math.max(0, on - 1); draw(); e.preventDefault(); }
    else if (e.key === "Escape") { items = []; draw(); }
  });
  form.addEventListener("submit", e => { e.preventDefault(); const x = items[Math.max(0, on)]; if (x) { location.hash = x.href; input.value = ""; items = []; draw(); } });
  drop.addEventListener("click", () => { input.value = ""; items = []; draw(); });
  document.addEventListener("click", e => { if (!form.contains(e.target)) { items = []; draw(); } });
}

/* ---------- router ---------- */
async function route() {
  const h = decodeURIComponent(location.hash.replace(/^#\/?/, ""));
  const [page, arg] = [h.split("/")[0], h.split("/").slice(1).join("/")];
  app.innerHTML = `<div class="wrap"><p class="loading">Loading…</p></div>`;
  try {
    if (!page) await renderHome();
    else if (page === "home") await renderHome(arg);
    else if (page === "liga") await renderLeague(arg);
    else if (page === "equipos") await renderTeams();
    else if (page === "equipo") await renderTeam(arg);
    else if (page === "partido") await renderMatch(arg);
    else if (page === "historial") await renderAccuracy();
    else if (page === "props") await renderProps(arg);
    else if (page === "bet") await renderBet();
    else if (page === "como-funciona") renderAbout();
    else await renderHome();
  } catch (e) {
    console.error(e);
    app.innerHTML = `<div class="wrap"><section class="hero"><h1>Not found</h1><p>There is no data for this page yet.</p><p><a href="#/">Back to home</a></p></section></div>`;
  }
  window.scrollTo(0, 0);
  app.focus({ preventScroll: true });
}
async function boot() {
  try {
    META = await get("meta.json");
    document.getElementById("freshness").textContent = `Data updated ${ago(META.updated)} (${new Date(META.updated).toLocaleString("en-GB")}).`;
  } catch (e) { /* first deploy: no data yet */ }
  bindSearch();
  window.addEventListener("hashchange", route);
  route();
}
boot();
