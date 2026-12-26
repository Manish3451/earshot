"""Earshot mock-ups v2: three looks, one set of pages. Run: python3 build.py (no libraries needed).

    a/  Light, gallery-quiet  (Inter Tight, off-white, deep green, hairlines; signature: thin waveform line)
    b/  Dark, quiet luxury    (Manrope, near-black, muted gold; signature: the same line in gold)
    c/  Warm neutral          (Figtree, stone, terracotta; signature: rounded voice bubbles for live words)

Every variant gets the same six pages and the same copy:
    landing.html  login.html  home.html  live.html  calls.html  call-detail.html
Only the tokens (colours, font, radius) and the one signature detail change.

Honesty rules: every person, business, number and call is sample data, labelled once per page.
Speed numbers come only from EVAL.md 7i and 7j and say how they were measured.
"""
import math
import random
from pathlib import Path

ROOT = Path(__file__).parent
DEMO = "https://cal.com/manish-mandal-ofbw27"

# ---------------------------------------------------------------- the three looks
VARIANTS = {
    "a": {
        "name": "Light, gallery-quiet",
        "font": "Inter Tight",
        "gf": "Inter+Tight:wght@400;500",
        "sig": "line",
        "tokens": """
  --bg: #FAFAF7; --surface: #FFFFFF; --text: #151513; --muted: #5E5E58; --rule: #E3E2DC;
  --accent: #1F4D3A; --on-accent: #FAFAF7; --soft: #EFEFEA;
  --r-btn: 2px; --r-card: 3px; --track: -0.022em;""",
        "extra": """
.panel { background: transparent; border: 0; border-top: 1px solid var(--rule); border-radius: 0; padding: 24px 0 0; }
.card { background: var(--surface); }
.tabs a[aria-current="page"] { color: var(--text); box-shadow: inset 0 -1px 0 var(--accent); }
.link { color: var(--accent); }
""",
    },
    "b": {
        "name": "Dark, quiet luxury",
        "font": "Manrope",
        "gf": "Manrope:wght@400;500",
        "sig": "line",
        "tokens": """
  --bg: #0E0E0F; --surface: #151517; --text: #EDEBE6; --muted: #A09D95; --rule: #26262A;
  --accent: #B8A06A; --on-accent: #0E0E0F; --soft: #1C1C1F;
  --r-btn: 6px; --r-card: 10px; --track: -0.018em;""",
        "extra": """
.panel { background: var(--surface); border: 1px solid var(--rule); border-radius: var(--r-card); padding: 24px; }
.tabs a[aria-current="page"] { color: var(--text); box-shadow: inset 0 -1px 0 var(--text); }
.link { color: var(--text); text-decoration: underline; text-decoration-color: var(--muted); text-underline-offset: 3px; }
.btn--secondary { border-color: #3A3A3F; }
.wordmark .mark { background: var(--text); }
.case blockquote { border-left-color: var(--muted); }
.turns .now .said::after { background: var(--text); }
.steps-list li.now::before { background: var(--text); border-color: var(--text); box-shadow: 0 0 0 3px var(--soft); }
:focus-visible { outline-color: var(--text); }
""",
    },
    "c": {
        "name": "Warm neutral",
        "font": "Figtree",
        "gf": "Figtree:wght@400;500",
        "sig": "bubble",
        "tokens": """
  --bg: #F3EFE8; --surface: #FBF9F5; --text: #2A2724; --muted: #69625A; --rule: #E2DBCF;
  --accent: #B65A3C; --on-accent: #FFFFFF; --soft: #EAE4DA;
  --r-btn: 999px; --r-card: 18px; --track: -0.012em;""",
        "extra": """
.panel { background: var(--surface); border: 0; border-radius: var(--r-card); padding: 28px; }
.card { border: 0; }
.tabs a { border-radius: 999px; padding: 6px 14px; box-shadow: none; }
.tabs a[aria-current="page"] { color: var(--text); background: var(--soft); }
.link { color: var(--accent); }
.steps-grid .step, .case { background: var(--surface); border: 0; border-radius: var(--r-card); padding: 32px; }
.plans { border: 0; gap: 16px; }
.plans .plan { background: var(--surface); border: 0; border-radius: var(--r-card); padding: 32px; }
.notice { border: 0; background: var(--surface); }
""",
    },
}

# ---------------------------------------------------------------- shared CSS (structure)
CSS = """
*, *::before, *::after { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body { margin: 0; background: var(--bg); color: var(--text); font-family: var(--font), ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
  font-size: 16px; line-height: 1.6; font-weight: 400; font-variant-numeric: tabular-nums; -webkit-font-smoothing: antialiased; }
h1, h2, h3, p, ol, ul, dl, dd, figure { margin: 0; padding: 0; }
ol, ul { list-style: none; }
h1, h2, h3 { font-weight: 500; letter-spacing: var(--track); }
a { color: inherit; text-decoration: none; }
button, input, select { font: inherit; color: inherit; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
.wrap { max-width: 1120px; margin: 0 auto; padding: 0 40px; }
.muted { color: var(--muted); }
.link:hover { text-decoration: underline; text-underline-offset: 3px; }

/* sample-data line: the one small size */
.sample { font-size: 13px; color: var(--muted); padding: 12px 0; }
.sample .wrap { display: flex; justify-content: space-between; align-items: center; gap: 16px; flex-wrap: wrap; }
.states { display: inline-flex; gap: 4px; align-items: center; }
.states span { margin-right: 6px; }
.states button { border: 1px solid var(--rule); background: transparent; padding: 3px 10px; border-radius: var(--r-btn); cursor: pointer; font-size: 13px; color: var(--muted); }
.states button[aria-pressed="true"] { color: var(--text); border-color: var(--muted); }

/* buttons */
.btn { display: inline-flex; align-items: center; justify-content: center; gap: 10px; height: 44px; padding: 0 22px; border-radius: var(--r-btn);
  font-weight: 500; font-size: inherit; border: 1px solid transparent; cursor: pointer; white-space: nowrap; background: none; }
.btn--primary { background: var(--accent); color: var(--on-accent); }
.btn--primary:hover { filter: brightness(1.08); }
.btn--secondary { border-color: var(--rule); color: var(--text); background: transparent; }
.btn--secondary:hover { border-color: var(--muted); }
.btn:disabled { opacity: .45; cursor: default; }
.btn-row { display: flex; gap: 12px; flex-wrap: wrap; align-items: center; }

/* wordmark */
.wordmark { font-weight: 500; letter-spacing: var(--track); display: inline-flex; align-items: center; gap: 10px; }
.wordmark .mark { width: 9px; height: 9px; border-radius: 50%; background: var(--accent); display: inline-block; }

/* ---------- public nav */
.nav .wrap { display: flex; align-items: center; height: 72px; gap: 40px; }
.nav .links { display: flex; gap: 32px; color: var(--muted); }
.nav .links a:hover, .nav .login:hover { color: var(--text); }
.nav .grow { flex: 1; }
.nav .login { color: var(--muted); }

/* ---------- sections: two sizes each, 48px heading + 16px body */
section.s { padding: 128px 0; border-top: 1px solid var(--rule); }
section.s h2 { font-size: 36px; line-height: 1.15; }
.s-head { display: grid; grid-template-columns: 1fr 1fr; gap: 64px; align-items: end; margin-bottom: 64px; }
.s-head p { color: var(--muted); max-width: 46ch; }

/* hero */
.hero { padding: 96px 0 128px; }
.hero .wrap { display: grid; grid-template-columns: 1.05fr 1fr; gap: 80px; align-items: center; }
.hero h1 { font-size: 60px; line-height: 1.04; }
.hero .lead { color: var(--muted); margin-top: 28px; max-width: 42ch; }
.hero .btn-row { margin-top: 40px; }
.sig { display: block; color: var(--accent); margin-top: 28px; max-width: 100%; height: auto; }
.sig path { fill: none; stroke: currentColor; stroke-width: 1.25; stroke-linecap: round; stroke-linejoin: round; }

/* call card */
.card { border: 1px solid var(--rule); border-radius: var(--r-card); padding: 28px; background: var(--surface); }
.card__top { display: flex; justify-content: space-between; align-items: center; gap: 16px; padding-bottom: 20px; border-bottom: 1px solid var(--rule); }
.card__top .who { display: flex; flex-direction: column; }
.card__top .who span { color: var(--muted); }
.card__foot { padding-top: 20px; border-top: 1px solid var(--rule); color: var(--muted); display: flex; justify-content: space-between; gap: 16px; flex-wrap: wrap; }

/* live indicator */
.live { display: inline-flex; align-items: center; gap: 10px; color: var(--muted); white-space: nowrap; }
.live .dot { width: 7px; height: 7px; border-radius: 50%; background: var(--accent); }
.pulse { display: block; width: 44px; height: 16px; overflow: hidden; color: var(--accent); }
.pulse path { fill: none; stroke: currentColor; stroke-width: 1.25; stroke-linecap: round; }
.pulse g { animation: slide 2.4s linear infinite; }
@keyframes slide { to { transform: translateX(-44px); } }
@media (prefers-reduced-motion: reduce) { .pulse g { animation: none; } }

/* turns (A/B): plain lines */
.turns { display: flex; flex-direction: column; gap: 18px; padding: 24px 0; }
.turns li { display: grid; grid-template-columns: 64px 1fr; gap: 16px; }
.turns .who { color: var(--muted); }
.turns .now .said::after { content: ""; display: inline-block; width: 1px; height: 1em; background: var(--accent); margin-left: 3px; vertical-align: -2px; animation: blink 1s steps(1) infinite; }
@keyframes blink { 50% { opacity: 0; } }

/* bubbles (C): the signature */
.bubbles { display: flex; flex-direction: column; gap: 10px; padding: 24px 0; }
.bubbles li { max-width: 82%; padding: 10px 18px; border-radius: 20px; background: var(--soft); align-self: flex-end; border-bottom-right-radius: 6px; }
.bubbles li.agent { align-self: flex-start; background: var(--bg); border-bottom-right-radius: 20px; border-bottom-left-radius: 6px; }
.panel .bubbles li.agent, .card .bubbles li.agent { background: var(--bg); }
.bubbles li.now { box-shadow: inset 0 0 0 1px var(--accent); }
.bubbles .who { display: none; }
.bubbles .t { display: block; color: var(--muted); }

/* steps */
.steps-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 48px; }
.step .n { color: var(--muted); display: block; margin-bottom: 20px; }
.step h3 { font-size: 16px; margin-bottom: 8px; }
.step p { color: var(--muted); }

/* use cases */
.cases { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }
.case { border: 1px solid var(--rule); border-radius: var(--r-card); padding: 40px; display: flex; flex-direction: column; gap: 20px; }
.case h3 { font-size: 16px; }
.case .where { color: var(--muted); }
.case .does { color: var(--muted); }
.case blockquote { margin: 0; padding-left: 16px; border-left: 1px solid var(--accent); }
.case .bubbles { padding: 0; }

/* speed */
.speed { display: grid; grid-template-columns: 1fr 1fr; gap: 64px; }
.figs { display: flex; flex-direction: column; gap: 40px; }
.fig b { display: block; font-weight: 500; font-size: 36px; line-height: 1.15; letter-spacing: var(--track); }
.fig span { color: var(--muted); display: block; margin-top: 8px; max-width: 40ch; }
.speed .note { color: var(--muted); margin-top: 24px; max-width: 44ch; }

/* pricing */
.plans { display: grid; grid-template-columns: repeat(3, 1fr); border-top: 1px solid var(--rule); }
.plan { padding: 32px 32px 32px 0; display: flex; flex-direction: column; gap: 8px; }
.plan + .plan { padding-left: 32px; border-left: 1px solid var(--rule); }
.plan h3 { font-size: 16px; }
.plan .price { font-size: 36px; line-height: 1.15; letter-spacing: var(--track); }
.plan p { color: var(--muted); }
.fine { color: var(--muted); margin-top: 32px; }

/* FAQ */
.faq { display: grid; grid-template-columns: 1fr 1.4fr; gap: 64px; }
.faq details { border-bottom: 1px solid var(--rule); }
.faq details:first-child { border-top: 1px solid var(--rule); }
.faq summary { cursor: pointer; list-style: none; padding: 20px 0; display: flex; justify-content: space-between; gap: 16px; font-weight: 500; }
.faq summary::-webkit-details-marker { display: none; }
.faq summary::after { content: "+"; color: var(--muted); font-weight: 400; }
.faq details[open] summary::after { content: "\\2212"; }
.faq details p { color: var(--muted); padding: 0 0 20px; max-width: 54ch; }

/* close + footer */
.close .wrap { display: flex; justify-content: space-between; align-items: end; gap: 40px; flex-wrap: wrap; }
.close p { color: var(--muted); margin-top: 16px; }
.foot { border-top: 1px solid var(--rule); padding: 48px 0 56px; }
.foot .wrap { display: flex; justify-content: space-between; gap: 32px; flex-wrap: wrap; align-items: baseline; }
.foot nav { display: flex; gap: 28px; color: var(--muted); flex-wrap: wrap; }
.foot .legal { flex-basis: 100%; font-size: 13px; color: var(--muted); margin-top: 24px; }

/* ---------- login */
.auth { min-height: calc(100vh - 46px); display: grid; place-items: center; padding: 48px 24px 96px; }
.auth__box { width: 100%; max-width: 400px; }
.auth__box .wordmark { margin-bottom: 64px; }
.auth__box h1 { font-size: 36px; line-height: 1.15; margin-top: 28px; }
.auth__box > p { color: var(--muted); margin-top: 12px; }
.google { width: 100%; margin-top: 36px; height: 48px; border: 1px solid var(--rule); background: var(--surface); color: var(--text); }
.google:hover { border-color: var(--muted); }
.google svg { width: 18px; height: 18px; }
.auth .after { color: var(--muted); margin-top: 28px; }
.notice { margin-top: 28px; border: 1px solid var(--rule); border-radius: var(--r-card); padding: 20px 22px; background: var(--surface); }
.notice strong { font-weight: 500; display: block; }
.notice p { color: var(--muted); margin-top: 6px; }
.notice .link { display: inline-block; margin-top: 12px; }
.auth .sig { margin: 0; }
.auth .bubbles { padding: 0; }

/* ---------- app */
.app { font-size: 14px; }
.app .btn { height: 36px; padding: 0 16px; }
.bar { border-bottom: 1px solid var(--rule); }
.bar .wrap { max-width: 1240px; display: flex; align-items: center; height: 60px; gap: 40px; }
.tabs { display: flex; gap: 8px; height: 100%; align-items: center; }
.tabs a { color: var(--muted); height: 100%; display: inline-flex; align-items: center; padding: 0 8px; gap: 8px; }
.tabs a:hover { color: var(--text); }
.c .tabs a { height: auto; }
.bar .grow { flex: 1; }
.bar .ws { color: var(--muted); display: flex; gap: 20px; }
.bar .ws b { color: var(--text); font-weight: 400; }
.main { max-width: 1240px; padding-top: 48px; padding-bottom: 96px; }
.ph { display: flex; justify-content: space-between; align-items: end; gap: 24px; margin-bottom: 40px; flex-wrap: wrap; }
.ph h1 { font-size: 24px; line-height: 1.25; }
.ph p { color: var(--muted); margin-top: 4px; }
.crumbs { color: var(--muted); margin-bottom: 8px; display: flex; gap: 8px; }
.crumbs a:hover { color: var(--text); }
.panel h2 { font-size: 14px; }
.panel__head { display: flex; justify-content: space-between; align-items: baseline; gap: 16px; margin-bottom: 8px; }
.panel__head span { color: var(--muted); }
.stack { display: flex; flex-direction: column; gap: 24px; }
.grid2 { display: grid; grid-template-columns: 1.7fr 1fr; gap: 24px; align-items: start; }

.strip { display: flex; align-items: center; gap: 24px; padding: 18px 24px; border: 1px solid var(--rule); border-radius: var(--r-card); background: var(--surface); margin-bottom: 24px; }
.strip .grow { flex: 1; color: var(--muted); }
.strip b { font-weight: 500; }

.stats { display: grid; grid-template-columns: repeat(4, 1fr); margin-bottom: 24px; }
.stat { padding: 20px 24px 24px; }
.stat + .stat { border-left: 1px solid var(--rule); }
.stat .k { color: var(--muted); display: block; }
.stat .v { font-size: 24px; line-height: 1.25; display: block; margin-top: 6px; letter-spacing: var(--track); }
.stat .s { color: var(--muted); }
.a .stats { border-top: 1px solid var(--rule); border-bottom: 1px solid var(--rule); }
.a .stat:first-child { padding-left: 0; }
.b .stats, .c .stats { background: var(--surface); border-radius: var(--r-card); }
.b .stats { border: 1px solid var(--rule); }

table { width: 100%; border-collapse: collapse; }
th { text-align: left; font-weight: 400; color: var(--muted); padding: 12px 16px 12px 0; border-bottom: 1px solid var(--rule); white-space: nowrap; }
td { padding: 14px 16px 14px 0; border-bottom: 1px solid var(--rule); white-space: nowrap; }
tr:last-child td { border-bottom: 0; }
td.r, th.r { text-align: right; padding-right: 0; }
tbody tr:hover td { color: var(--text); }
.out-handed { color: var(--muted); }
.table-wrap { overflow-x: auto; }

.outs { display: flex; flex-direction: column; }
.outs li { display: flex; justify-content: space-between; padding: 10px 0; border-bottom: 1px solid var(--rule); }
.outs li:last-child { border-bottom: 0; }
.outs li span:last-child { color: var(--muted); }

.filters { display: flex; gap: 12px; margin-bottom: 24px; flex-wrap: wrap; }
.input { height: 36px; border: 1px solid var(--rule); border-radius: var(--r-btn); background: var(--surface); padding: 0 12px; min-width: 160px; }
.input.search { flex: 1; min-width: 260px; }
.input::placeholder { color: var(--muted); }
.pager { display: flex; justify-content: space-between; align-items: center; padding-top: 16px; color: var(--muted); }

.livehead { display: flex; justify-content: space-between; align-items: center; gap: 16px; }
.callline { display: block; width: 100%; color: var(--accent); margin: 16px 0 8px; }
.callline path { fill: none; stroke: currentColor; stroke-width: 1.25; stroke-linecap: round; stroke-linejoin: round; }
.callline .rest { stroke: var(--rule); }
.steps-list li { padding: 10px 0; display: flex; gap: 12px; color: var(--muted); border-bottom: 1px solid var(--rule); }
.steps-list li:last-child { border-bottom: 0; }
.steps-list li::before { content: ""; width: 7px; height: 7px; border-radius: 50%; border: 1px solid var(--muted); margin-top: 7px; flex: none; }
.steps-list li.done { color: var(--text); }
.steps-list li.done::before { background: var(--text); border-color: var(--text); }
.steps-list li.now { color: var(--text); }
.steps-list li.now::before { background: var(--accent); border-color: var(--accent); }
.kv { display: grid; grid-template-columns: auto 1fr; gap: 10px 24px; }
.kv dt { color: var(--muted); }
.kv dd { text-align: right; }
.toolrows li { display: flex; justify-content: space-between; gap: 16px; padding: 10px 0; border-bottom: 1px solid var(--rule); }
.toolrows li:last-child { border-bottom: 0; }
.toolrows li span:last-child { color: var(--muted); }
.cutnote { color: var(--muted); }
.turns li.cutnote { display: block; padding-left: 80px; }
.app .sample .wrap { max-width: 1240px; }
.bubbles .cutnote { padding: 0; align-self: center; background: none; }

.player { display: flex; align-items: center; gap: 20px; padding: 20px 24px; border: 1px solid var(--rule); border-radius: var(--r-card); background: var(--surface); margin-bottom: 24px; }
.player .play { width: 40px; height: 40px; border-radius: 50%; border: 1px solid var(--rule); display: grid; place-items: center; background: transparent; cursor: pointer; flex: none; }
.player .play svg { width: 14px; height: 14px; margin-left: 2px; }
.player .callline { margin: 0; flex: 1; height: 32px; }
.player .time { color: var(--muted); white-space: nowrap; }
.track { flex: 1; height: 4px; background: var(--soft); border-radius: 4px; position: relative; }
.track span { position: absolute; inset: 0 auto 0 0; width: 40%; background: var(--accent); border-radius: 4px; }
.track span::after { content: ""; position: absolute; right: -6px; top: -4px; width: 12px; height: 12px; border-radius: 50%; background: var(--accent); }
.timing { color: var(--muted); }

/* ---------- mobile */
@media (max-width: 860px) {
  .wrap { padding: 0 20px; }
  .nav .wrap { gap: 16px; height: 64px; }
  .nav .links { display: none; }
  .nav .btn { height: 40px; padding: 0 16px; }
  .hero { padding: 48px 0 80px; }
  .hero .wrap, .s-head, .steps-grid, .cases, .speed, .faq, .plans, .grid2 { grid-template-columns: 1fr; }
  .hero .wrap { gap: 56px; }
  .hero h1 { font-size: 44px; }
  section.s { padding: 80px 0; }
  section.s h2, .fig b, .plan .price { font-size: 30px; }
  .s-head { gap: 16px; margin-bottom: 40px; }
  .steps-grid, .speed, .faq { gap: 40px; }
  .plan, .plan + .plan { padding: 28px 0; border-left: 0; }
  .plan + .plan { border-top: 1px solid var(--rule); }
  .c .plans .plan { padding: 28px; border-top: 0; }
  .case { padding: 28px; }
  .card { padding: 22px; }
  .turns li { grid-template-columns: 56px 1fr; gap: 12px; }
  .turns li.cutnote { padding-left: 68px; }
  .auth__box .wordmark { margin-bottom: 48px; }
  .stats { grid-template-columns: 1fr 1fr; }
  .auth { place-items: start center; padding-top: 72px; min-height: 0; }
}
"""

# ---------------------------------------------------------------- small parts
GOOGLE = '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="#4285F4" d="M23.5 12.3c0-.8-.1-1.6-.2-2.3H12v4.5h6.5a5.6 5.6 0 0 1-2.4 3.6v3h3.9c2.2-2.1 3.5-5.1 3.5-8.8Z"/><path fill="#34A853" d="M12 24c3.2 0 6-1.1 8-2.9l-3.9-3c-1.1.7-2.5 1.2-4.1 1.2-3.1 0-5.8-2.1-6.7-5H1.3v3.1A12 12 0 0 0 12 24Z"/><path fill="#FBBC05" d="M5.3 14.3a7.2 7.2 0 0 1 0-4.6V6.6h-4a12 12 0 0 0 0 10.8l4-3.1Z"/><path fill="#EA4335" d="M12 4.8c1.8 0 3.3.6 4.6 1.8l3.4-3.4A12 12 0 0 0 1.3 6.6l4 3.1c.9-2.8 3.6-4.9 6.7-4.9Z"/></svg>'
PLAY = '<svg viewBox="0 0 24 24" aria-hidden="true" fill="currentColor"><path d="M6 4v16l14-8z"/></svg>'


def wave_path(w, h, seed, segs=None, step=1.5):
    """A thin line that looks like speech: bursts of wiggle with quiet gaps. segs: list of (length share, loudness)."""
    rnd = random.Random(seed)
    segs = segs or [(0.18, 0.9), (0.05, 0.05), (0.24, 0.6), (0.06, 0.05), (0.2, 1.0), (0.05, 0.05), (0.22, 0.7)]
    total = sum(s for s, _ in segs)
    bounds, acc = [], 0.0
    for share, loud in segs:
        bounds.append((acc / total * w, (acc + share) / total * w, loud))
        acc += share
    pts, x = [], 0.0
    phase = rnd.random() * 6
    while x <= w:
        amp = 0.0
        for a, b, loud in bounds:
            if a <= x <= b:
                env = math.sin(math.pi * (x - a) / max(1, b - a)) ** 0.8
                amp = loud * env
        jitter = 0.65 + 0.35 * math.sin(x * 0.11 + phase) * math.sin(x * 0.037 + 1.3)
        y = h / 2 + amp * jitter * (h / 2 - 1.5) * math.sin(x * 0.55 + phase)
        pts.append(f"{x:.1f},{y:.1f}")
        x += step
    return "M" + " L".join(pts)


def sig_line(w=360, h=28, seed=7, cls="sig"):
    return f'<svg class="{cls}" width="{w}" height="{h}" viewBox="0 0 {w} {h}" aria-hidden="true"><path d="{wave_path(w, h, seed)}"/></svg>'


def pulse():
    """Live call indicator: the same line, looping. 88px of periodic wiggle seen through a 44px window."""
    pts = []
    for i in range(0, 177):
        x = i * 0.5
        amp = 0.25 + 0.75 * abs(math.sin(math.pi * x / 44 * 2))
        y = 8 + amp * 6 * math.sin(x * 2 * math.pi / 5.5)
        pts.append(f"{x:.1f},{y:.1f}")
    return f'<svg class="pulse" viewBox="0 0 44 16" aria-hidden="true"><g><path d="M{" L".join(pts)}"/></g></svg>'


def live_ind(v, clock="00:42", label="Live"):
    mark = pulse() if v["sig"] == "line" else '<span class="dot"></span>'
    if v is VARIANTS["b"]:
        mark = '<span class="dot"></span>' + pulse()
    return f'<span class="live" role="status">{mark}<span>{label} {clock}</span></span>'


def turns(v, items, cls=""):
    """items: (who, said, extra classes, time). Line variants show plain rows, the bubble variant shows bubbles."""
    if v["sig"] == "bubble":
        out = ""
        for who, said, c, t in items:
            if who == "cut":
                out += f'<li class="cutnote">{said}</li>'
                continue
            role = "agent" if who == "Agent" else "caller"
            tt = f'<span class="t">{t}</span>' if t else ""
            out += f'<li class="{role} {c}"><span class="who">{who}</span><span class="said">{said}</span>{tt}</li>'
        return f'<ol class="bubbles {cls}">{out}</ol>'
    out = ""
    for who, said, c, t in items:
        if who == "cut":
            out += f'<li class="cutnote">{said}</li>'
            continue
        tt = f'<span class="t muted" style="display:block">{t}</span>' if t else ""
        out += f'<li class="{c}"><span class="who">{who}</span><span><span class="said">{said}</span>{tt}</span></li>'
    return f'<ol class="turns {cls}">{out}</ol>'


def head(v, key, title, body_cls=""):
    fam = v["gf"]
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Earshot mock-up {key.upper()}</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family={fam}&display=swap" rel="stylesheet">
<link rel="stylesheet" href="style.css">
</head>
<body class="{key} {body_cls}">
"""


def sample(extra=""):
    return f'<div class="sample"><div class="wrap"><span>Mock-up. Names, numbers and calls on this page are sample data.</span>{extra}</div></div>'


def states(group, names):
    btns = "".join(f'<button type="button" data-for="{group}" data-show="{k}" aria-pressed="false">{t}</button>' for k, t in names)
    return f'<span class="states" role="group" aria-label="Preview state"><span>Preview</span>{btns}</span>'


END = '<script src="../mock.js"></script>\n</body>\n</html>\n'

# ---------------------------------------------------------------- landing
HERO_TURNS = [
    ("Caller", "Hi, can I move my cleaning to Thursday?", "", ""),
    ("Agent", "Of course. Thursday has 10:30 or 2:15.", "agent", ""),
    ("Caller", "10:30, please.", "", ""),
    ("Agent", "<span data-stream>Booked. Thursday at 10:30 with Dr. Okafor.</span>", "agent now", ""),
]


def landing(v, key):
    sig = sig_line() if v["sig"] == "line" else ""
    case1 = [("Caller", "Do you have anything Saturday morning?", "", ""), ("Agent", "Saturday at 9:00 is free. Shall I book it?", "agent", "")]
    case2 = [("Customer", "हाँ, कल शाम को भेज दीजिए।", "", ""), ("Agent", "जी, कल शाम 5 से 7 बुक कर दिया।", "agent", "")]
    if v["sig"] == "bubble":
        c1, c2 = turns(v, case1), turns(v, case2)
    else:
        c1 = f'<blockquote>“{case1[1][1]}”</blockquote>'
        c2 = f'<blockquote lang="hi">“{case2[1][1]}”</blockquote>'
    return head(v, key, "Answer every call") + f"""{sample()}
<header class="nav"><div class="wrap">
  <a class="wordmark" href="landing.html"><span class="mark" aria-hidden="true"></span>Earshot</a>
  <nav class="links" aria-label="Main"><a href="#how">How it works</a><a href="#uses">Use cases</a><a href="#pricing">Pricing</a><a href="#faq">Questions</a></nav>
  <span class="grow"></span>
  <a class="login" href="login.html">Log in</a>
  <a class="btn btn--primary" href="{DEMO}">Book a demo</a>
</div></header>
<main>
<section class="hero"><div class="wrap">
  <div>
    <h1>Answer every call.</h1>
    {sig}
    <p class="lead">Earshot is an AI phone agent that books, moves and confirms appointments in English and Hindi. We set it up, give it a voice and run it for you.</p>
    <div class="btn-row"><a class="btn btn--primary" href="{DEMO}">Book a demo</a><a class="btn btn--secondary" href="#how">See how it works</a></div>
  </div>
  <figure class="card" aria-label="A sample call in progress">
    <div class="card__top"><div class="who"><b style="font-weight:500">Brightside Dental</b><span>Front desk</span></div>{live_ind(v)}</div>
    {turns(v, HERO_TURNS)}
    <figcaption class="card__foot"><span>Booked Thursday, 10:30</span><span>Reply began 0.58 s</span></figcaption>
  </figure>
</div></section>

<section class="s" id="how"><div class="wrap">
  <div class="s-head"><h2>How it works</h2><p>You talk to us once. We build the agent, connect it to your calendar or order system, and keep tuning it.</p></div>
  <ol class="steps-grid">
    <li class="step"><span class="n">1</span><h3>Tell us how your calls go</h3><p>A 20-minute call. We write down the steps your front desk follows today.</p></li>
    <li class="step"><span class="n">2</span><h3>We set it up in about a week</h3><p>Voice, greeting, the actions it can take, and when it hands over to your team.</p></li>
    <li class="step"><span class="n">3</span><h3>It answers, you watch</h3><p>Every call shows up with its words, timing and outcome, live or afterwards.</p></li>
  </ol>
</div></section>

<section class="s" id="uses"><div class="wrap">
  <div class="s-head"><h2>Two desks, one agent</h2><p>The same engine, set up for the calls your team already makes every day.</p></div>
  <div class="cases">
    <article class="case"><span class="where">Clinics and home services, abroad</span><h3>An English receptionist with no hold music</h3>{c1}<p class="does">Books, moves and cancels visits. Hands over to a person when it should.</p></article>
    <article class="case"><span class="where">D2C brands, India</span><h3>Delivery calls in Hindi and English</h3>{c2}<p class="does">Confirms cash-on-delivery orders and rebooks failed deliveries before they return.</p></article>
  </div>
</div></section>

<section class="s"><div class="wrap speed">
  <div><h2>Measured, not promised</h2><p class="note">Measured on 2 scripted calls on an RTX 4090, with the network excluded. Phone network time comes on top. Source: our test log, EVAL.md 7i and 7j.</p></div>
  <div class="figs">
    <div class="fig"><b>0.33–0.72 s</b><span>From the caller going quiet to the real answer starting, after the 400 ms silence wait.</span></div>
    <div class="fig"><b>0.40 s</b><span>Until a short “ji” plays, so the caller knows they were heard.</span></div>
  </div>
</div></section>

<section class="s" id="pricing"><div class="wrap">
  <div class="s-head"><h2>Simple monthly plans</h2><p>Setup included. Prices in US dollars; plans in rupees start at ₹7,999 a month.</p></div>
  <div class="plans">
    <div class="plan"><h3>Starter</h3><span class="price">$149</span><p>300 minutes a month, 1 agent</p></div>
    <div class="plan"><h3>Growth</h3><span class="price">$349</span><p>1,000 minutes a month, up to 3 agents</p></div>
    <div class="plan"><h3>Custom</h3><span class="price">Let's talk</span><p>Volume pricing and your own GPU</p></div>
  </div>
  <p class="fine">Extra minutes are $0.20 each. <a class="link" href="{DEMO}">Book a demo</a> and we'll size it with you.</p>
</div></section>

<section class="s" id="faq"><div class="wrap faq">
  <h2>Questions</h2>
  <div>
    <details open><summary>Will callers know it's an AI?</summary><p>Yes. Every agent says it is automated in its first line.</p></details>
    <details><summary>What happens when it can't help?</summary><p>It hands the call to your team with a short note, or takes a message.</p></details>
    <details><summary>How long does setup take?</summary><p>About a week from the first call.</p></details>
    <details><summary>Which languages does it speak?</summary><p>English, Hindi, and the mix of both that many callers use.</p></details>
    <details><summary>Are calls recorded?</summary><p>Only with consent. You can see every transcript in your dashboard.</p></details>
  </div>
</div></section>

<section class="s close"><div class="wrap">
  <div><h2>Hear it on your own calls</h2><p>20 minutes, on an agent set up with your business name.</p></div>
  <a class="btn btn--primary" href="{DEMO}">Book a demo</a>
</div></section>
</main>
<footer class="foot"><div class="wrap">
  <span class="wordmark"><span class="mark" aria-hidden="true"></span>Earshot</span>
  <nav aria-label="Footer"><a href="#how">How it works</a><a href="#pricing">Pricing</a><a href="login.html">Log in</a><a href="mailto:hello@earshot.example">hello@earshot.example</a><a href="../index.html">All mock-ups</a></nav>
  <p class="legal">No client names, logos or results appear here because none are public yet.</p>
</div></footer>
""" + END


# ---------------------------------------------------------------- login
def login(v, key):
    if v["sig"] == "line":
        art = sig_line(w=120, h=24, seed=21)
    else:
        art = turns(v, [("Agent", "Welcome back. Your calls are waiting.", "agent now", "")])
    return head(v, key, "Log in") + f"""{sample(states("auth", [("ready", "Ready"), ("denied", "Not invited")]))}
<main class="auth"><div class="auth__box" id="auth" data-states="ready">
  <a class="wordmark" href="landing.html"><span class="mark" aria-hidden="true"></span>Earshot</a>
  {art}
  <h1>Log in</h1>
  <p>Earshot is invite-only. Use the Google account your invite was sent to.</p>
  <a class="btn google" href="home.html">{GOOGLE}Continue with Google</a>
  <div class="notice" role="alert" data-when="denied" hidden>
    <strong>This account isn't invited</strong>
    <p>priya.n@gmail.com isn't on Brightside Dental's list. Ask the person who invited your team, or write to hello@earshot.example.</p>
    <a class="link" href="login.html">Use another account</a>
  </div>
  <p class="after">No invite yet? <a class="link" href="{DEMO}">Book a demo</a> and we'll send one.</p>
</div></main>
""" + END


# ---------------------------------------------------------------- app shell
TABS = [("home.html", "Home"), ("live.html", "Live call"), ("calls.html", "Past calls")]


def app(v, key, name, title, body):
    tabs = "".join(f'<a href="{h}"{" aria-current=\"page\"" if h == name else ""}>{t}</a>' for h, t in TABS)
    return head(v, key, title, "app") + f"""{sample()}
<header class="bar"><div class="wrap">
  <a class="wordmark" href="home.html"><span class="mark" aria-hidden="true"></span>Earshot</a>
  <nav class="tabs" aria-label="App">{tabs}</nav>
  <span class="grow"></span>
  <div class="ws"><span>Brightside Dental</span><b>Priya N.</b></div>
</div></header>
<main class="wrap main">
{body}
</main>
""" + END


CALLS = [
    ("09:12", "+1 555 014 2290", "Front desk", "2:41", "Booked", "0.6 s"),
    ("09:31", "+1 555 018 7731", "Front desk", "1:05", "Moved", "0.5 s"),
    ("09:48", "+1 555 011 4402", "Front desk", "3:12", "Handed over", "0.7 s"),
    ("10:05", "+1 555 016 0093", "Clinic reminder", "0:48", "Confirmed", "0.4 s"),
    ("10:22", "+1 555 019 3318", "Front desk", "0:19", "Hung up", "0.6 s"),
    ("10:40", "+1 555 013 8820", "Clinic reminder", "1:33", "Cancelled", "0.5 s"),
    ("11:02", "+1 555 012 6674", "Front desk", "2:02", "Handed over", "0.7 s"),
    ("11:17", "+1 555 017 5501", "Front desk", "1:47", "Booked", "0.6 s"),
]
CALLS_HEAD = '<thead><tr><th>Time</th><th>Caller</th><th>Agent</th><th>Length</th><th>Outcome</th><th class="r">First reply</th></tr></thead>'


def rows(n):
    out = ""
    for t, num, ag, ln, oc, fr in CALLS[:n]:
        cls = ' class="out-handed"' if oc in ("Handed over", "Hung up", "Cancelled") else ""
        out += f'<tr><td>{t}</td><td><a href="call-detail.html">{num}</a></td><td>{ag}</td><td>{ln}</td><td{cls}>{oc}</td><td class="r">{fr}</td></tr>'
    return out


def home(v, key):
    body = f"""
<div class="ph"><div><h1>Good morning, Priya</h1><p>Wednesday 16 December</p></div><a class="btn btn--secondary" href="calls.html">See past calls</a></div>
<a class="strip" href="live.html">{live_ind(v)}<span class="grow">+1 555 014 2290, front desk agent</span><b>Open live call</b></a>
<div class="stats">
  <div class="stat"><span class="k">Calls today</span><span class="v">38</span><span class="s">31 handled by the agent</span></div>
  <div class="stat"><span class="k">Handed to staff</span><span class="v">6</span><span class="s">Median wait 0:21</span></div>
  <div class="stat"><span class="k">First reply, median</span><span class="v">0.6 s</span><span class="s">After the caller stops</span></div>
  <div class="stat"><span class="k">Minutes this month</span><span class="v">612</span><span class="s">Of 1,000 on Growth</span></div>
</div>
<div class="grid2">
  <div class="panel"><div class="panel__head"><h2>Recent calls</h2><a class="link" href="calls.html">All calls</a></div>
    <div class="table-wrap"><table>{CALLS_HEAD}<tbody>{rows(6)}</tbody></table></div></div>
  <div class="panel"><div class="panel__head"><h2>Outcomes today</h2><span>38 calls</span></div>
    <ul class="outs"><li><span>Booked or moved</span><span>21</span></li><li><span>Confirmed</span><span>5</span></li><li><span>Handed to staff</span><span>6</span></li><li><span>Hung up</span><span>4</span></li><li><span>Cancelled</span><span>2</span></li></ul></div>
</div>
"""
    return app(v, key, "home.html", "Home", body)


LIVE_TURNS = [
    ("Agent", "Hi, you've reached Brightside Dental. I'm the automated assistant. How can I help?", "agent", "00:00"),
    ("Caller", "Hi, I need to move my cleaning. I can't do Friday.", "", "00:06"),
    ("Agent", "Of course. Can I have your name and date of birth?", "agent", "00:10 · Reply 0.52 s"),
    ("Caller", "Dana Whitfield, March 3rd 1988.", "", "00:15"),
    ("Agent", "Thanks, Dana. Thursday has 10:30 or 2:15.", "agent", "00:24 · Reply 0.61 s"),
    ("cut", "The caller cut in at 00:31. The agent stopped and kept only what was heard.", "", ""),
    ("Caller", "10:30 works.", "", "00:31"),
    ("Agent", "<span data-stream>Booked. Thursday at 10:30 with Dr. Okafor. Anything else?</span>", "agent now", "00:36 · Reply 0.58 s"),
]


def call_line(w=1200, h=40, seed=9, played=1.0):
    d = wave_path(w, h, seed, segs=[(0.1, 0.8), (0.03, 0.04), (0.12, 0.6), (0.04, 0.04), (0.14, 0.9), (0.03, 0.04), (0.1, 0.7), (0.05, 0.04), (0.12, 1.0), (0.03, 0.04), (0.14, 0.7), (0.1, 0.5)])
    if played >= 1:
        return f'<svg class="callline" viewBox="0 0 {w} {h}" preserveAspectRatio="none" aria-label="The call so far"><path d="{d}"/></svg>'
    cut = w * played
    return (f'<svg class="callline" viewBox="0 0 {w} {h}" preserveAspectRatio="none" aria-label="Recording, played to 01:04">'
            f'<defs><clipPath id="p1"><rect width="{cut:.0f}" height="{h}"/></clipPath><clipPath id="p2"><rect x="{cut:.0f}" width="{w}" height="{h}"/></clipPath></defs>'
            f'<path class="rest" clip-path="url(#p2)" d="{d}"/><path clip-path="url(#p1)" d="{d}"/></svg>')


def live(v, key):
    line = call_line(w=1200, h=36) if v["sig"] == "line" else ""
    body = f"""
<div class="ph"><div><div class="crumbs"><a href="home.html">Home</a><span>/</span><span>Live call</span></div><h1>+1 555 014 2290</h1><p>Front desk agent, voice Ava, US English</p></div>
  <div class="btn-row"><button class="btn btn--secondary" type="button">Take over</button><button class="btn btn--secondary" type="button">End call</button></div></div>
<div class="grid2">
  <div class="panel">
    <div class="livehead"><h2>Live words</h2>{live_ind(v)}</div>
    {line}
    {turns(v, LIVE_TURNS)}
  </div>
  <div class="stack">
    <div class="panel"><div class="panel__head"><h2>Current step</h2><span>Front desk</span></div>
      <ol class="steps-list"><li class="done">Greet and say it's an AI</li><li class="done">Check the patient</li><li class="done">Offer free slots</li><li class="now">Book and confirm</li><li>Close the call</li></ol></div>
    <div class="panel"><div class="panel__head"><h2>Actions taken</h2><span>3, all ok</span></div>
      <ul class="toolrows"><li><span>Checked the patient record</span><span>96 ms</span></li><li><span>Found free slots</span><span>180 ms</span></li><li><span>Booked Thursday 10:30</span><span>240 ms</span></li></ul></div>
    <div class="panel"><div class="panel__head"><h2>This call</h2></div>
      <dl class="kv"><dt>Silence wait</dt><dd>400 ms</dd><dt>Median reply</dt><dd>0.58 s</dd><dt>Cut-ins</dt><dd>1</dd><dt>Cost so far</dt><dd>$0.0006</dd></dl></div>
  </div>
</div>
"""
    return app(v, key, "live.html", "Live call", body)


def calls(v, key):
    body = f"""
<div class="ph"><div><h1>Past calls</h1><p>Every call, with its recording, words and timing.</p></div><button class="btn btn--secondary" type="button">Export CSV</button></div>
<form class="filters" role="search" onsubmit="return false">
  <input class="input search" type="search" aria-label="Search calls" placeholder="Search by number or words said">
  <select class="input" aria-label="Agent"><option>All agents</option><option>Front desk</option><option>Clinic reminder</option></select>
  <select class="input" aria-label="Outcome"><option>Any outcome</option><option>Booked</option><option>Handed over</option><option>Cancelled</option></select>
  <select class="input" aria-label="Date"><option>Today</option><option>Last 7 days</option><option>This month</option></select>
</form>
<div class="panel">
  <div class="table-wrap"><table>{CALLS_HEAD}<tbody>{rows(8)}</tbody></table></div>
  <div class="pager"><span>1 to 8 of 38 today</span><div class="btn-row"><button class="btn btn--secondary" type="button" disabled>Previous</button><button class="btn btn--secondary" type="button">Next</button></div></div>
</div>
"""
    return app(v, key, "calls.html", "Past calls", body)


DETAIL_TURNS = [
    ("Agent", "Hi, you've reached Brightside Dental. I'm the automated assistant. How can I help?", "agent", "00:00"),
    ("Caller", "Hi, I need to move my cleaning. I can't do Friday.", "", "00:06"),
    ("Agent", "Of course. Can I have your name and date of birth?", "agent", "00:10 · Reply began 0.38 s after the silence wait"),
    ("Caller", "Dana Whitfield, March 3rd 1988.", "", "00:15"),
    ("Agent", "Thanks, Dana. Thursday has 10:30 or 2:15.", "agent", "00:24 · Reply began 0.52 s after the silence wait"),
    ("cut", "The caller cut in at 00:31.", "", ""),
    ("Caller", "10:30 works.", "", "00:31"),
    ("Agent", "Booked. Thursday at 10:30 with Dr. Okafor. Anything else?", "agent", "00:36 · Reply began 0.46 s after the silence wait"),
]


def detail(v, key):
    scrub = call_line(w=1000, h=32, played=0.4) if v["sig"] == "line" else '<div class="track" role="img" aria-label="Played to 01:04 of 02:41"><span></span></div>'
    body = f"""
<div class="ph"><div><div class="crumbs"><a href="calls.html">Past calls</a><span>/</span><span>09:12</span></div><h1>Call with +1 555 014 2290</h1><p>Wednesday 16 December, 09:12, front desk agent, 2:41</p></div>
  <div class="btn-row"><button class="btn btn--secondary" type="button">Copy link</button><button class="btn btn--secondary" type="button">Download transcript</button></div></div>
<div class="player"><button class="play" type="button" aria-label="Play recording">{PLAY}</button>{scrub}<span class="time">01:04 / 02:41</span></div>
<div class="grid2">
  <div class="panel"><div class="panel__head"><h2>Transcript</h2><span>8 turns</span></div>{turns(v, DETAIL_TURNS)}</div>
  <div class="stack">
    <div class="panel"><div class="panel__head"><h2>Outcome</h2><span>Booked</span></div>
      <dl class="kv"><dt>Slot</dt><dd>Thu 17 Dec, 10:30</dd><dt>With</dt><dd>Dr. Okafor, cleaning</dd><dt>Patient</dt><dd>Dana Whitfield</dd><dt>Handed over</dt><dd>No</dd></dl></div>
    <div class="panel"><div class="panel__head"><h2>Actions taken</h2><span>3, all ok</span></div>
      <ul class="toolrows"><li><span>Checked the patient record</span><span>96 ms</span></li><li><span>Found free slots</span><span>180 ms</span></li><li><span>Booked Thursday 10:30</span><span>240 ms</span></li></ul></div>
    <div class="panel"><div class="panel__head"><h2>Call facts</h2></div>
      <dl class="kv"><dt>Median reply</dt><dd>0.46 s</dd><dt>Cut-ins</dt><dd>1</dd><dt>Voice</dt><dd>Ava, US English</dd><dt>Model cost</dt><dd>$0.0011</dd><dt>Minutes billed</dt><dd>3</dd></dl></div>
  </div>
</div>
"""
    return app(v, key, "call-detail.html", "Call detail", body)


# ---------------------------------------------------------------- index (compare the three)
PAGES = [("landing.html", "Landing"), ("login.html", "Log in"), ("home.html", "Home"), ("live.html", "Live call"), ("calls.html", "Past calls"), ("call-detail.html", "Call detail")]
ONE_LINE = {
    "a": "Off-white and near-black with one deep green, hairline rules, Inter Tight. Signature: a thin waveform line under the headline that returns as the live indicator.",
    "b": "Near-black with soft white text, muted gold only on the main button, the live dot and the waveform line. Manrope.",
    "c": "Warm stone and charcoal with one terracotta, soft rounded panels, Figtree. Signature: live words shown as rounded voice bubbles.",
}


def index():
    cols = ""
    for k, v in VARIANTS.items():
        links = "".join(f'<li><a href="{k}/{p}">{t}</a></li>' for p, t in PAGES)
        cols += f"""<article><a href="{k}/landing.html" class="thumb"><img src="shots/{k}-landing.png" alt="Landing page, variant {k.upper()}"></a>
  <h2>{k.upper()}. {v["name"]}</h2><p>{ONE_LINE[k]}</p><ul>{links}</ul>
  <p class="m">Mobile: <a href="shots/{k}-landing-mobile.png">landing</a>, <a href="shots/{k}-login-mobile.png">log in</a></p></article>"""
    (ROOT / "index.html").write_text(f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Earshot mock-ups v2 · Pick one</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter+Tight:wght@400;500&display=swap" rel="stylesheet">
<style>
body {{ margin: 0; font-family: "Inter Tight", system-ui, sans-serif; background: #F6F6F3; color: #151513; font-size: 15px; line-height: 1.6; }}
.w {{ max-width: 1440px; margin: 0 auto; padding: 64px 40px 96px; }}
h1 {{ font-weight: 500; font-size: 32px; letter-spacing: -0.02em; margin: 0; }}
.intro {{ color: #5E5E58; margin: 8px 0 48px; max-width: 70ch; }}
.grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 32px; }}
article h2 {{ font-weight: 500; font-size: 15px; margin: 20px 0 6px; }}
article p {{ color: #5E5E58; margin: 0; }}
.thumb {{ display: block; aspect-ratio: 4 / 5; overflow: hidden; border: 1px solid #E3E2DC; background: #fff; }}
.thumb img {{ width: 100%; display: block; }}
ul {{ list-style: none; padding: 0; margin: 16px 0 0; display: flex; flex-wrap: wrap; gap: 6px 18px; }}
a {{ color: #1F4D3A; }}
.m {{ margin-top: 10px !important; }}
@media (max-width: 900px) {{ .grid {{ grid-template-columns: 1fr; }} }}
</style></head><body><div class="w">
<h1>Earshot mock-ups, version 2</h1>
<p class="intro">Three looks for the same six pages and the same copy. Pick one, or point at parts you like in each. Everything inside is sample data; speed numbers are the measured ones from EVAL.md.</p>
<div class="grid">{cols}</div>
</div></body></html>
""")


def main():
    for k, v in VARIANTS.items():
        d = ROOT / k
        d.mkdir(exist_ok=True)
        (d / "style.css").write_text(f"/* Earshot mock-ups v2, variant {k.upper()}: {v['name']}. Written by build.py. */\n:root {{ --font: \"{v['font']}\";{v['tokens']}\n}}\n" + CSS + v["extra"])
        for name, fn in [("landing.html", landing), ("login.html", login), ("home.html", home), ("live.html", live), ("calls.html", calls), ("call-detail.html", detail)]:
            (d / name).write_text(fn(v, k))
    index()


if __name__ == "__main__":
    main()
