"""Writes every Earshot mock-up page from shared parts: python3 build.py (no libraries needed).

    css:           src/shared.css + src/site.css -> site.css (public pages)
                   src/shared.css + src/app.css  -> app.css  (app pages)
    public pages:  sample line + masthead nav + body + mast footer
    app pages:     sample line + top bar + body
Every person, business, phone number and call on these pages is sample data. Speed figures come from
EVAL.md and README.md and say how they were measured. Plans and prices are the current ones from site/index.html.
"""
import math
import re
import random
from pathlib import Path

OUT = Path(__file__).parent
SRC = OUT / "src"
DEMO = "https://cal.com/manish-mandal-ofbw27"
FONTS = '<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link href="https://fonts.googleapis.com/css2?family=Instrument+Serif&family=Geist:wght@400;500&family=Geist+Mono&display=swap" rel="stylesheet">'

SITE_STAMP = """/* Hallmark · shape: Bento Grid (public pages) + app screen (app.css) · genre: atmospheric · theme: Lumen (deal 1/3, seed earshot-low-latency-voice-agent-6ae1·b02db21f·2026-12-25·r0) · job: hire · draw: 14bc35
 * hero: Stage (swapped from Corridor: the brief asks for a live call beside the head) · nav: masthead · footer: mast · imagery: the product, built (the live call, transcripts, tool runs); no photographs · signature: the call line, a waveform where the caller is ink, the agent is brass and a barge-in is a rose dashed cut, with the live words under it
 * axes: dark/roman-serif/warm · posture: restrained · lumen: night · contrast: pass · fold: pass · fonts: Google Fonts with Georgia, system-ui and ui-monospace fallbacks · v2.0.0 */
/* Hallmark · pre-emit critique: P4 H4 E4 S5 R4 V4 · weakest: P, a voice agency page argues little; the speed section states what is not proven yet beside what is */
/* Hallmark · waive 38iii · one rose verb, answers, in the landing hero only · Lumen names the verb as its signature */
/* Hallmark · waive 84 · the Earshot app answers on localhost:8000 · these mock-ups redesign that app, so a capture would show the old screens */
/* Hallmark · waive 39b · the 28px buttons are the mock-up state switcher in the sample line · reviewer chrome that the shipped product will not have */
/* Hallmark · waive 44c · pricing, book-demo and privacy open with a short Banner head, content starts by 640px · inner pages lead with their plans, calendar or text, not a full screen hero */
/* Hallmark · waive 59 · the Banner head on pricing, book-demo and privacy sits 64px over its content · a head and the plans, calendar or text it names read as one block */
/* Hallmark · waive 47c · the hero well is the live call screen built from app.css parts · the live call is the product this mock-up set proposes */
"""
APP_STAMP = """/* Hallmark · shape: app screen · genre: atmospheric · theme: Lumen (deal 1/3, seed earshot-low-latency-voice-agent-6ae1·b02db21f·2026-12-25·r0) · job: hire · draw: 14bc35
 * hero: none · nav: top bar, six destinations · footer: none · imagery: the product · signature: the call line on the live call, the call detail player and the home strip
 * axes: dark/roman-serif/warm · posture: restrained · lumen: night · contrast: pass · scale: fixed 1.2 · v2.0.0 */
/* Hallmark · pre-emit critique: P4 H4 E4 S5 R4 V4 · weakest: E, seven screens from one build script; shared parts carry every control state */
/* Hallmark · waive 39b · the 28px buttons are the mock-up state switcher in the sample line · reviewer chrome that the shipped product will not have */
"""


def build_css():
    shared = (SRC / "shared.css").read_text()
    imports = '@import url("./tokens.css");\n@import url("./base.css");\n\n'
    (OUT / "site.css").write_text(SITE_STAMP + imports + shared + "\n" + (SRC / "site.css").read_text())
    (OUT / "app.css").write_text(APP_STAMP + imports + shared + "\n" + (SRC / "app.css").read_text())


# ---------------------------------------------------------------- the call line (signature)
def wave(segs, seed=3, w=720, h=96, live=False, cut=None, head=None, label="Waveform of the call", bar=4, gap=3):
    """segs: list of (role, bars). role c = caller (ink), a = agent (brass), q = quiet. cut/head: bar index."""
    rnd = random.Random(seed)
    n = sum(b for _, b in segs)
    step = w / n
    bw = max(1.5, step * bar / (bar + gap))
    rects, i = [], 0
    for role, count in segs:
        for k in range(count):
            env = math.sin(math.pi * (k + 0.5) / count) ** 0.6 if role != "q" else 0.12
            amp = 0.15 + 0.85 * env * (0.45 + 0.55 * rnd.random()) if role != "q" else 0.06 + 0.06 * rnd.random()
            bh = max(2, amp * h)
            y = (h - bh) / 2
            cls = {"a": "a", "c": "", "q": "q"}[role]
            if live and i >= n - 10 and role == "a":
                cls += " tail"
            c = f' class="{cls.strip()}"' if cls.strip() else ""
            rects.append(f'<rect{c} x="{i * step:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="{bw / 2:.1f}"/>')
            i += 1
    extra = ""
    if cut is not None:
        x = cut * step - (step - bw) / 2
        extra += f'<line class="cut" x1="{x:.1f}" y1="-6" x2="{x:.1f}" y2="{h + 6}"/><text x="{x + 6:.1f}" y="4">barge-in</text>'
    if head is not None:
        x = head * step - (step - bw) / 2
        extra += f'<line class="head" x1="{x:.1f}" y1="-4" x2="{x:.1f}" y2="{h + 4}"/>'
    cls = "wave wave--live" if live else "wave"
    return f'<svg class="{cls}" viewBox="0 0 {w} {h}" role="img" aria-label="{label}">{"".join(rects)}{extra}</svg>'


GLYPH = '<svg class="glyph" viewBox="0 0 22 22" aria-hidden="true"><rect x="1" y="8" width="2.6" height="6" rx="1.3"/><rect x="5.6" y="4" width="2.6" height="14" rx="1.3"/><rect class="a" x="10.2" y="1" width="2.6" height="20" rx="1.3"/><rect x="14.8" y="5" width="2.6" height="12" rx="1.3"/><rect x="19.4" y="9" width="2.6" height="4" rx="1.3"/></svg>'
GOOGLE = '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M21.6 12.2c0-.7-.1-1.4-.2-2H12v3.8h5.4a4.6 4.6 0 0 1-2 3v2.5h3.2c1.9-1.7 3-4.3 3-7.3Z"/><path fill="currentColor" opacity=".8" d="M12 22c2.7 0 5-.9 6.6-2.4l-3.2-2.5c-.9.6-2 1-3.4 1-2.6 0-4.8-1.8-5.6-4.1H3.1v2.6A10 10 0 0 0 12 22Z"/><path fill="currentColor" opacity=".6" d="M6.4 14a6 6 0 0 1 0-3.9V7.5H3.1a10 10 0 0 0 0 9l3.3-2.5Z"/><path fill="currentColor" opacity=".7" d="M12 6c1.5 0 2.8.5 3.8 1.5l2.9-2.9A10 10 0 0 0 3.1 7.5l3.3 2.6C7.2 7.8 9.4 6 12 6Z"/></svg>'
PHONE = '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2"/></svg>'
PLAY = '<svg viewBox="0 0 24 24" aria-hidden="true" fill="currentColor"><path d="M7 4.5v15l13-7.5z"/></svg>'


def head(title, css):
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} | Earshot mock-up</title>
<meta name="description" content="Earshot mock-up: {title}. Sample data only.">
{FONTS}
<link rel="stylesheet" href="{css}">
<script>document.documentElement.classList.add('js');</script>
</head>
"""


def sample(extra=""):
    return f"""<div class="sample"><div class="container"><span>Mock-up. People, businesses, phone numbers and calls on this page are sample data.</span>{extra}</div></div>"""


def states(group, names, label="State"):
    btns = "".join(f'<button type="button" data-for="{group}" data-show="{k}" aria-pressed="false">{v}</button>' for k, v in names)
    return f'<span class="states" role="group" aria-label="{label}"><span>mock-up state:</span>{btns}</span>'


PUBLIC = [("landing.html", "product"), ("india.html", "india"), ("pricing.html", "pricing")]


def mast(cur):
    links = "".join(f'<a href="{h}"{" aria-current=\"page\"" if h == cur else ""}>{t}</a>' for h, t in PUBLIC)
    return f"""<header class="mast"><div class="container">
  <nav aria-label="Main">{links}</nav>
  <a class="wordmark" href="landing.html">{GLYPH}earshot</a>
  <div class="acts"><a class="signin" href="login.html">log in</a><a class="btn btn--primary" href="book-demo.html">book a demo</a></div>
</div></header>"""


FOOT = f"""<footer class="foot"><div class="container">
  <div class="big">{GLYPH}earshot</div>
  <nav class="links" aria-label="Footer">
    <a href="landing.html">product</a><a href="india.html">india</a><a href="pricing.html">pricing</a><a href="book-demo.html">book a demo</a><a href="login.html">log in</a><a href="privacy.html">privacy</a><a href="index.html">all mock-ups</a>
  </nav>
  <p class="legal">Earshot builds and runs AI phone agents in English and Hindi. No client names, logos or results appear here because none are public yet.</p>
</div></footer>"""


def public(name, title, cur, body, extra_sample=""):
    (OUT / name).write_text(head(title, "site.css") + f"""<body>
{sample(extra_sample)}
{mast(cur)}
<main id="main">
{body}
</main>
{FOOT}
<script src="mock.js"></script>
</body>
</html>
""")


def line(who, said, meta="", agent=False, cls=""):
    m = f'<div class="meta">{meta}</div>' if meta else ""
    role = "agent" if agent else "caller"
    return f'<li class="line line--{role} {cls}"><span class="who">{who}</span><span class="said">{said}</span>{m}</li>'


# ---------------------------------------------------------------- landing
HERO_WAVE = wave([("a", 30), ("q", 4), ("c", 22), ("a", 9), ("c", 14), ("q", 3), ("a", 26)], seed=7, w=720, h=88, live=True, cut=69)

LANDING = f"""
<section class="hero"><div class="container">
  <div>
    <h1>the phone rings.<br>earshot <span class="verb">answers</span>.</h1>
    <p class="lead">We build and run an AI phone agent for your business.</p>
    <div class="btn-row"><a class="btn btn--primary" href="book-demo.html">book a demo</a><a class="btn btn--secondary" href="pricing.html">see pricing</a></div>
  </div>
  <figure class="well call blueprint" aria-label="A sample call in progress" style="margin:0">
    <div class="call__top">
      <div class="call__who"><strong>Brightside Dental, front desk</strong><span class="readout">inbound, +1 555 014 2290, voice ava</span></div>
      <span class="chip chip--live" role="status">live 00:42</span>
    </div>
    <div class="call__wave">{HERO_WAVE}
      <div class="legend"><span><i></i>caller</span><span><i class="a"></i>agent</span><span><i class="c"></i>caller cut in</span></div>
    </div>
    <ol class="lines">
      {line("caller", "Can I move my cleaning to Thursday?")}
      {line("agent", 'Thursday has 10:30 or 2:15, which<span class="cutmark">cut</span>', agent=True)}
      {line("caller", "Ten thirty.")}
      {line("agent", '<span data-stream>Booked. Thursday at 10:30 with Dr. Okafor.</span><span class="caret" aria-hidden="true"></span>', agent=True)}
    </ol>
    <figcaption class="call__foot"><span class="chip"><b>book_slot</b> ok 240 ms</span><span class="chip chip--accent">reply began 0.58 s</span><span class="chip">english, us</span></figcaption>
  </figure>
</div></section>

<section><div class="container">
  <div class="head-row"><h2>two desks, one agent</h2></div>
  <div class="bento">
    <article class="well tile t-7">
      <span class="where">Clinics and home services, abroad</span>
      <h3>an english receptionist with no hold music</h3>
      <p>Books, moves and cancels visits.</p>
      <span class="readout" style="margin-top:auto">find_slots, book_slot, escalate</span>
    </article>
    <article class="well tile t-5">
      <span class="where">D2C brands, India</span>
      <h3>cod calls in hinglish</h3>
      <ol class="lines">{line("customer", '<span class="hi" lang="hi">हाँ, कल शाम को भेज दीजिए।</span>')}{line("agent", '<span class="hi" lang="hi">जी, कल 5 से 7 बुक कर दिया।</span>', agent=True, meta='<span class="chip"><b>reschedule</b> ok</span><span class="chip"><b>notify_driver</b> ok</span>')}</ol>
    </article>
    <article class="well tile t-4"><h3>lets callers cut in</h3></article>
    <article class="well tile t-4"><h3>hands over to a person</h3></article>
    <article class="well tile t-4"><h3>only promises what is booked</h3></article>
  </div>
</div></section>

<section class="band"><div class="container">
  <div class="head-row"><h2>it speaks before it finishes thinking</h2><p>Each sentence is spoken as soon as it is ready.</p></div>
  <div class="well path blueprint" role="img" aria-label="Diagram: the slow path waits for the whole reply; Earshot speaks the first sentence while writing the rest">
    <div class="path__row"><span class="path__name">wait, then speak</span>
      <div class="nodes"><span class="node">caller stops</span><span class="wire"></span><span class="node">hear</span><span class="wire"></span><span class="node">whole reply</span><span class="wire"></span><span class="node">speak</span></div></div>
    <div class="path__row path__row--us"><span class="path__name">earshot</span>
      <div class="nodes"><span class="node">caller stops</span><span class="wire hot"></span><span class="node hot">instant ji</span><span class="wire hot"></span><span class="node">hear</span><span class="wire hot"></span><span class="node hot">sentence one</span><span class="wire"></span><span class="node">the rest</span></div></div>
    <p class="path__note">A 400 ms silence ends the turn; transcribing starts at 200 ms.</p>
  </div>
</div></section>

<section><div class="container">
  <div class="head-row"><h2>measured, not promised</h2><p>From our test log, EVAL.md.</p></div>
  <div class="figs">
    <div class="well fig fig--lead"><b>0.33 to 0.72<small>s</small></b><span class="what">caller goes quiet to real answer starting</span><span class="how">After the 400 ms wait. 2 scripted calls, RTX 4090, network excluded. EVAL.md 7j.</span></div>
    <div class="well fig"><b>0.40<small>s</small></b><span class="what">until a short ji plays, every turn</span><span class="how">2 scripted calls. EVAL.md 7i.</span></div>
    <div class="well fig"><b>500</b><span class="what">calls at once, 0 errors</span><span class="how">Simulated model, server only. README.</span></div>
  </div>
  <div class="well caveat"><span class="chip chip--warn">not proven yet</span><span>Hosted on Modal: median 1.96 s to the first full sentence, 3 turns. EVAL.md 7s.</span></div>
</div></section>

<section><div class="container langs">
  <div><h2>english, hindi and the mix in between</h2><p class="lead muted" style="margin-top:var(--space-md)">Meera and Kabir switch mid-sentence.</p></div>
  <div class="voices">
    <div class="well voice"><strong>ava</strong><span class="readout">us english</span><span class="said">“Thursday works.”</span></div>
    <div class="well voice"><strong>michael</strong><span class="readout">us english</span><span class="said">“One moment.”</span></div>
    <div class="well voice"><strong>meera</strong><span class="readout">hindi, english</span><span class="said hi" lang="hi">“जी, address confirm कर लिया।”</span></div>
    <div class="well voice"><strong>kabir</strong><span class="readout">hindi, english</span><span class="said hi" lang="hi">“ड्राइवर को बता देता हूँ।”</span></div>
  </div>
</div></section>

<section class="band"><div class="container">
  <div class="head-row"><h2>monthly plans, setup included</h2><p>Current plans, US dollars. <a class="link" href="india.html">Rupee plans</a>.</p></div>
  <table class="rates">
    <thead><tr><th scope="col">plan</th><th scope="col">per month</th><th scope="col">minutes</th></tr></thead>
    <tbody>
      <tr><td class="plan">starter</td><td class="price">$149</td><td>300 minutes, 1 agent</td></tr>
      <tr class="pick"><td class="plan">growth</td><td class="price">$349</td><td>1,000 minutes, up to 3 agents</td></tr>
      <tr><td class="plan">custom</td><td class="price">let's talk</td><td>volume pricing, your own GPU</td></tr>
    </tbody>
  </table>
  <p class="fine">Extra minutes $0.20. <a class="link" href="pricing.html">Compare plans</a></p>
</div></section>

<section><div class="container faq">
  <h2>good to know</h2>
  <div>
    <details><summary>Will callers know it's an AI?</summary><p>Yes, the greeting says so.</p></details>
    <details><summary>What if it can't help?</summary><p>It hands over to your team.</p></details>
    <details><summary>How long is setup?</summary><p>About a week.</p></details>
    <div class="well disclose"><h3>ai disclosure and consent</h3><p>Every agent says it is automated in its first line. Calls are recorded only with consent.</p></div>
  </div>
</div></section>

<section class="close"><div class="container">
  <h2>hear it on your own calls</h2>
  <div class="contact"><p>20 minutes, on an agent set up with your name.</p><a class="btn btn--primary" href="book-demo.html">book a demo</a><a class="link" href="mailto:hello@earshot.example">hello@earshot.example</a></div>
</div></section>
"""

# ---------------------------------------------------------------- pricing
def plan(name, amount, per, mins, items, pick=False):
    li = "".join(f"<li>{x}</li>" for x in items)
    tag = '<span class="chip chip--accent">most teams pick this</span>' if pick else ""
    return f"""<article class="well plan{' plan--pick' if pick else ''}"><h3>{name}</h3><div class="amount">{amount}<small>{per}</small></div><div class="readout">{mins}</div><ul>{li}</ul><a class="btn {'btn--primary' if pick else 'btn--secondary'}" href="book-demo.html">{'book a demo' if pick else 'talk to us'}</a></article>"""


PRICING = f"""
<section class="page-head"><div class="container">
  <h1>pay for minutes, not seats</h1>
  <p class="lead">We set up, voice and tune the agent. You pick the minutes.</p>
</div></section>
<section><div class="container">
  <div class="switch-row"><h2>current plans</h2>
    <div class="seg" role="tablist" aria-label="Currency"><button role="tab" id="tab-usd" aria-controls="p-usd" aria-selected="true">usd, abroad</button><button role="tab" id="tab-inr" aria-controls="p-inr" aria-selected="false" tabindex="-1">inr, india</button></div></div>
  <div id="p-usd" role="tabpanel" aria-labelledby="tab-usd" class="plans">
    {plan("starter", "$149", " / month", "300 call minutes", ["1 voice agent", "Every call transcribed", "Email support"])}
    {plan("growth", "$349", " / month", "1,000 call minutes", ["Up to 3 agents", "Actions in your systems", "Priority support"], pick=True)}
    {plan("custom", "let's talk", "", "high volume", ["Volume pricing", "A dedicated GPU", "A named contact"])}
  </div>
  <div id="p-inr" role="tabpanel" aria-labelledby="tab-inr" class="plans" hidden>
    {plan("starter", "₹7,999", " / month", "1,000 call minutes", ["1 case", "Hindi, Hinglish or English", "WhatsApp support"])}
    {plan("growth", "₹19,999", " / month", "3,000 call minutes", ["Up to 3 cases", "Your order system connected", "Daily report"], pick=True)}
    {plan("custom", "let's talk", "", "high volume", ["Courier and 3PL volume", "A dedicated GPU", "A named contact"])}
  </div>
  <p class="fine">Extra minutes $0.20 or ₹6. Setup fee quoted after the demo.</p>
</div></section>
<section><div class="container">
  <div class="head-row"><h2>what every plan does</h2><p>Safety rules live in code.</p></div>
  <div class="table-wrap"><table class="compare">
    <thead><tr><th scope="col">feature</th><th scope="col">starter</th><th scope="col">growth</th><th scope="col">custom</th></tr></thead>
    <tbody>
      <tr><th scope="row">Says it is an AI</th><td>yes</td><td>yes</td><td>yes</td></tr>
      <tr><th scope="row">Checks who answered first</th><td>yes</td><td>yes</td><td>yes</td></tr>
      <tr><th scope="row">Hands over to a person</th><td>yes</td><td>yes</td><td>yes</td></tr>
      <tr><th scope="row">Agents</th><td>1</td><td>up to 3</td><td>unlimited</td></tr>
      <tr><th scope="row">Actions in your own systems</th><td>no</td><td>yes</td><td>yes</td></tr>
      <tr><th scope="row">Dedicated GPU</th><td>no</td><td>no</td><td>yes</td></tr>
    </tbody>
  </table></div>
</div></section>
<section class="close"><div class="container">
  <h2>not sure which plan?</h2>
  <div class="contact"><p>Tell us your monthly call volume on a 20-minute call and we'll size it.</p><a class="btn btn--primary" href="book-demo.html">book a demo</a></div>
</div></section>
"""

# ---------------------------------------------------------------- india
IN_WAVE = wave([("a", 24), ("c", 18), ("a", 20), ("q", 3), ("c", 12), ("a", 28)], seed=11, w=720, h=80)
INDIA = f"""
<section class="hero"><div class="container">
  <div>
    <h1>call every cod order before it ships</h1>
    <p class="lead">Hinglish calls that confirm orders and rescue failed deliveries.</p>
    <div class="btn-row"><a class="btn btn--primary" href="book-demo.html">book a demo</a><a class="btn btn--secondary" href="#plans">see plans in rupees</a></div>
  </div>
  <figure class="well call blueprint" aria-label="A sample failed-delivery call" style="margin:0">
    <div class="call__top"><div class="call__who"><strong>Kurta Co., failed delivery</strong><span class="readout">outbound, AWB1001, voice meera</span></div><span class="chip">ended 01:12</span></div>
    <div class="call__wave">{IN_WAVE}</div>
    <ol class="lines" lang="hi">
      {line("agent", '<span class="hi">नमस्ते, मैं Kurta Co. की ओर से AI सहायक बोल रही हूँ। क्या मेरी बात राहुल जी से हो रही है?</span>', agent=True)}
      {line("customer", '<span class="hi">हाँ जी, कल शाम को भेज दीजिए।</span>')}
      {line("agent", '<span class="hi">जी, कल शाम 5 से 7 बुक कर दिया।</span>', agent=True, meta='<span class="chip"><b>reschedule</b> ok</span><span class="chip"><b>notify_driver</b> ok</span>')}
    </ol>
    <figcaption class="call__foot"><span class="chip chip--accent">outcome: rescued</span><span class="chip">hinglish</span></figcaption>
  </figure>
</div></section>
<section><div class="container">
  <div class="head-row"><h2>three calls your team makes every day</h2><p>Each one updates the order record.</p></div>
  <div class="bento">
    <article class="well tile t-4"><h3>cod confirmation</h3><p>Cash at the door, or a payment link.</p><span class="readout">confirm_cod, send_payment_link</span></article>
    <article class="well tile t-4"><h3>failed delivery</h3><p>Rebook before it becomes an RTO.</p><span class="readout">reschedule, update_address, mark_refused</span></article>
    <article class="well tile t-4"><h3>unclear address</h3><p>Get a landmark, then rebook.</p><span class="readout">update_address, notify_driver</span></article>
  </div>
</div></section>
<section class="band" id="plans"><div class="container">
  <div class="head-row"><h2>plans in rupees</h2><p>Current plans, billed monthly.</p></div>
  <table class="rates">
    <thead><tr><th scope="col">plan</th><th scope="col">per month</th><th scope="col">minutes</th></tr></thead>
    <tbody>
      <tr><td class="plan">starter</td><td class="price">₹7,999</td><td>1,000 minutes</td></tr>
      <tr class="pick"><td class="plan">growth</td><td class="price">₹19,999</td><td>3,000 minutes</td></tr>
      <tr><td class="plan">custom</td><td class="price">let's talk</td><td>courier and 3PL volume</td></tr>
    </tbody>
  </table>
  <p class="fine">Extra minutes ₹6 each. One-time setup fee, quoted after your demo call.</p>
</div></section>
<section class="close"><div class="container">
  <h2>try it on your own brand</h2>
  <div class="contact"><p>We set the demo up with your brand name and one of your real cases.</p><a class="btn btn--primary" href="book-demo.html">book a demo</a></div>
</div></section>
"""

# ---------------------------------------------------------------- book a demo
SLOTS = "".join(f'<a href="{DEMO}" target="_blank" rel="noopener">{t}</a>' for t in ["Mon 10:00", "Mon 15:30", "Tue 09:30", "Tue 17:00", "Wed 11:00", "Wed 16:00", "Thu 10:30", "Fri 14:00"])
BOOK = f"""
<section class="page-head"><div class="container">
  <h1>book a 20-minute demo</h1>
  <p class="lead">You call the agent and play your own customer.</p>
</div></section>
<section><div class="container book">
  <div class="well cal">
    <div class="panel__head" style="display:flex;justify-content:space-between;align-items:center;gap:var(--space-md);flex-wrap:wrap"><h2>pick a time</h2><span class="readout">times in your timezone, sample week</span></div>
    <div class="slots">{SLOTS}</div>
    <p class="small muted">Opens Cal.com. The live page embeds it here.</p>
    <a class="btn btn--primary" href="{DEMO}" target="_blank" rel="noopener" style="align-self:flex-start">open the calendar</a>
  </div>
  <div>
    <h2 style="margin-bottom:var(--space-md)">in the call</h2>
    <ol class="agenda">
      <li><span>0 to 5</span><span>How your calls go today.</span></li>
      <li><span>5 to 15</span><span>You call an agent set up with your name. Interrupt it.</span></li>
      <li><span>15 to 20</span><span>The plan that fits and the setup week.</span></li>
    </ol>
    
  </div>
</div></section>
"""

# ---------------------------------------------------------------- login
LOGIN_WAVE = wave([("c", 18), ("q", 3), ("a", 26), ("q", 4), ("c", 14), ("a", 30)], seed=21, w=640, h=120)


def login_page():
    body = f"""<body>
{sample(states("auth", [("ready", "ready"), ("busy", "signing in"), ("denied", "not invited"), ("failed", "error")]))}
<main id="main" class="auth">
  <div class="auth__side blueprint">
    <a class="wordmark" href="landing.html">{GLYPH}earshot</a>
    {LOGIN_WAVE}
    <div class="side-copy"><h2>every call, with the words and the timing</h2><p class="muted" style="margin-top:var(--space-sm);max-width:44ch">Live calls, past calls and your agents, in one place.</p></div>
  </div>
  <div class="auth__form" id="auth" data-states="ready">
    <h1>log in</h1>
    <p>Earshot is invite-only. Use the Google account your invite was sent to.</p>
    <div data-when="ready denied failed"><a class="btn google" href="app-home.html">{GOOGLE}continue with google</a></div>
    <div data-when="busy" hidden><button class="btn google" type="button" aria-busy="true" disabled><span class="spin" aria-hidden="true"></span>waiting for google</button></div>
    <div class="well notice notice--error" role="alert" data-when="denied" hidden><strong>This account isn't invited</strong><span>priya.n@gmail.com is not on this workspace's list. Ask the person who invited your team, or write to hello@earshot.example.</span><a class="link" href="login.html">use another account</a></div>
    <div class="well notice notice--error" role="alert" data-when="failed" hidden><strong>Google didn't answer</strong><span>Nothing was changed. Try again in a minute; if it keeps failing, check that pop-ups are allowed.</span></div>
    <p class="small muted">No account yet? <a class="link" href="book-demo.html">Book a demo</a> and we'll send an invite.</p>
    <p class="small muted"><a class="link" href="privacy.html">Privacy</a></p>
  </div>
</main>
<script src="mock.js"></script>
</body>
</html>
"""
    (OUT / "login.html").write_text(head("Log in", "site.css") + body)


# ---------------------------------------------------------------- privacy
PRIVACY = """
<section class="page-head"><div class="container"><h1>privacy</h1><p class="lead">Layout only; text to review.</p></div></section>
<section><div class="container doc">
  <nav class="toc" aria-label="On this page"><a href="#p1">what we collect</a><a href="#p2">call recordings</a><a href="#p3">where data lives</a><a href="#p4">how long</a><a href="#p5">your rights</a><a href="#p6">contact</a></nav>
  <div class="prose">
    <section id="p1"><h2>what we collect</h2><p>Your Google name and email; per call, the audio and transcript.</p></section>
    <section id="p2"><h2>call recordings</h2><p>Agents say they are automated. Recording needs consent.</p></section>
    <section id="p3"><h2>where data lives</h2><p>Our GPUs, in <span class="tbd">region to confirm</span>.</p></section>
    <section id="p4"><h2>how long</h2><p>Kept <span class="tbd">period to confirm</span>, then deleted.</p></section>
    <section id="p5"><h2>your rights</h2><p>Ask for a copy, a fix or deletion.</p></section>
    <section id="p6"><h2>contact</h2><p>Write to <span class="tbd">contact email to confirm</span>.</p></section>
  </div>
</div></section>
"""

# ---------------------------------------------------------------- app shell
APP_TABS = [("app-home.html", "home", ""), ("live.html", "live", "1"), ("calls.html", "calls", ""), ("agents.html", "agents", ""), ("numbers.html", "numbers", ""), ("settings.html", "settings", "")]


def bar(cur):
    tabs = ""
    for h, t, c in APP_TABS:
        cnt = f'<span class="count" aria-label="{c} live">{c}</span>' if c else ""
        tabs += f'<a href="{h}"{" aria-current=\"page\"" if h == cur else ""}>{t}{cnt}</a>'
    return f"""<header class="bar"><div class="container">
  <a class="wordmark" href="app-home.html">{GLYPH}earshot</a>
  <nav class="tabs" aria-label="App">{tabs}</nav>
  <span class="grow"></span>
  <div class="ws"><span>Brightside Dental</span><span class="avatar" aria-label="Signed in as Priya N.">PN</span></div>
</div></header>"""


def app(name, title, cur, body, extra=""):
    (OUT / name).write_text(head(title, "app.css") + f"""<body>
{sample(extra)}
{bar(cur)}
<main id="main"><div class="container">
{body}
</div></main>
<script src="mock.js"></script>
</body>
</html>
""")


def mini(seed):
    return wave([("a", 8), ("c", 6), ("a", 8), ("c", 5), ("a", 9)], seed=seed, w=96, h=22, label="Call waveform", bar=2, gap=2)


CALLS = [
    ("09:12", "+1 555 014 2290", "Front desk", "en", "2:41", "Booked", "good", "0.6 s"),
    ("09:31", "+1 555 018 7731", "Front desk", "en", "1:05", "Moved", "good", "0.7 s"),
    ("09:48", "+1 555 011 4402", "Front desk", "en", "3:12", "Handed over", "warn", "0.9 s"),
    ("10:05", "+1 555 016 0093", "Clinic reminder", "en", "0:48", "Confirmed", "good", "0.5 s"),
    ("10:22", "+1 555 019 3318", "Front desk", "en", "0:19", "Hung up", "", "0.6 s"),
    ("10:40", "+1 555 013 8820", "Clinic reminder", "en", "1:33", "Cancelled", "error", "0.8 s"),
    ("11:02", "+1 555 012 6674", "Front desk", "es", "2:02", "Handed over", "warn", "1.1 s"),
    ("11:17", "+1 555 017 5501", "Front desk", "en", "1:47", "Booked", "good", "0.6 s"),
]


def chip_for(out, tone):
    cls = {"good": "chip--accent", "warn": "chip--warn", "error": "chip--error"}.get(tone, "")
    return f'<span class="chip {cls}">{out.lower()}</span>'


def calls_rows(n=8, seed0=30):
    rows = ""
    for i, (t, num, case, lang, dur, out, tone, rep) in enumerate(CALLS[:n]):
        rows += f'<tr><td class="readout">{t}</td><td class="strong"><a class="row-link" href="call-detail.html">{num}</a></td><td>{case}</td><td>{lang}</td><td class="readout">{dur}</td><td>{mini(seed0 + i)}</td><td>{chip_for(out, tone)}</td><td class="r readout">{rep}</td></tr>'
    return rows


CALLS_HEAD = '<thead><tr><th scope="col">time</th><th scope="col">caller</th><th scope="col">agent</th><th scope="col">lang</th><th scope="col">length</th><th scope="col">call</th><th scope="col">outcome</th><th scope="col" class="r">first reply</th></tr></thead>'

HOURS = [2, 3, 6, 9, 12, 8, 7, 10, 11, 6, 4, 0, 0, 0]
HOME_WAVE = wave([("a", 20), ("c", 16), ("a", 14), ("c", 10), ("a", 22)], seed=5, w=520, h=40, live=True)
HOME = f"""
<div class="page-title"><div><h1>today</h1><p>Wednesday 16 December, Brightside Dental</p></div><div class="btn-row"><a class="btn btn--secondary" href="agents.html">edit agents</a><a class="btn btn--primary" href="live.html">open live call</a></div></div>
<a class="well live-strip" href="live.html" style="text-decoration:none;color:inherit"><span class="chip chip--live" role="status">live 00:42</span>{HOME_WAVE}<span class="readout">+1 555 014 2290, front desk</span></a>
<div class="well stats">
  <div class="stat"><span class="k">calls today</span><span class="v">38</span><span class="s">31 answered by the agent</span></div>
  <div class="stat"><span class="k">minutes this month</span><span class="v">612<small>of 1,000</small></span><div class="meter" role="img" aria-label="612 of 1,000 minutes used"><span style="width:61.2%"></span></div></div>
  <div class="stat"><span class="k">handed to staff today</span><span class="v">6</span><span class="s">median wait 0:21</span></div>
  <div class="stat"><span class="k">median first reply today</span><span class="v">0.7<small>s</small></span><span class="s">after the caller stops</span></div>
</div>
<div class="grid g-main">
  <div class="well panel"><div class="panel__head"><h2>recent calls</h2><a class="link small" href="calls.html">all calls</a></div>
    <div class="table-wrap"><table class="t">{CALLS_HEAD}<tbody>{calls_rows(6)}</tbody></table></div></div>
  <div class="stack">
    <div class="well panel"><div class="panel__head"><h2>outcomes today</h2><span class="readout">38 calls</span></div>
      <div class="outs">
        <div class="out"><span>booked or moved</span><span class="bar-track"><span class="bar-fill good" style="width:55%"></span></span><span class="n">21</span></div>
        <div class="out"><span>confirmed</span><span class="bar-track"><span class="bar-fill good" style="width:13%"></span></span><span class="n">5</span></div>
        <div class="out"><span>handed to staff</span><span class="bar-track"><span class="bar-fill" style="width:16%"></span></span><span class="n">6</span></div>
        <div class="out"><span>cancelled</span><span class="bar-track"><span class="bar-fill" style="width:5%"></span></span><span class="n">2</span></div>
        <div class="out"><span>hung up</span><span class="bar-track"><span class="bar-fill" style="width:10%"></span></span><span class="n">4</span></div>
      </div></div>
    <div class="well panel"><div class="panel__head"><h2>calls by hour</h2><span class="readout">07:00 to 20:00</span></div>
      <div class="hours" role="img" aria-label="Calls per hour today, peak at 11:00 with 12 calls">{''.join(f'<span class="{"now" if i == 4 else ""}" style="height:{max(2, v / 12 * 100):.0f}%"></span>' for i, v in enumerate(HOURS))}</div>
      <div class="hours-axis" aria-hidden="true">{''.join(f'<span>{7 + i}</span>' for i in range(14))}</div></div>
  </div>
</div>
"""

# ---------------------------------------------------------------- live call
LIVE_WAVE = wave([("a", 34), ("q", 4), ("c", 26), ("a", 12), ("c", 18), ("q", 4), ("a", 30), ("c", 22), ("a", 30)], seed=9, w=1300, h=140, live=True, cut=88, label="The live call so far: caller in ink, agent in brass, one barge-in")


def live_page():
    body = f"""
<div id="live" data-states="live">
<div data-when="live ended">
<div class="page-title"><div><div class="crumbs"><a href="app-home.html">home</a><span>/</span><span>live call</span></div><h1>live call</h1></div>
  <div class="btn-row"><span id="live-msg" class="note" role="status"></span><button class="btn btn--secondary" type="button" data-mock="live-msg" data-does="rings your front desk and passes the caller over with a note">take over the call</button><button class="btn btn--danger" type="button" data-mock="live-msg" data-does="ends the call politely">end call</button></div></div>
<div class="well stage blueprint">
  <div class="stage__top"><div class="stage__who"><strong>+1 555 014 2290</strong><span class="readout">front desk agent, voice ava, english</span></div>
    <div class="chips"><span class="chip chip--live" role="status" data-when="live">live</span><span class="chip" data-when="ended" hidden>ended, booked</span><span class="stage__clock">00:42</span></div></div>
  {LIVE_WAVE}
  <div class="legend" style="display:flex;gap:var(--space-md);font-size:var(--t-1);color:var(--color-muted)"><span>ink: caller</span><span>brass: agent</span><span>rose dashed line: caller cut in</span></div>
</div>
<div class="grid g-live">
  <div class="well panel"><div class="panel__head"><h2>live words</h2><span class="readout">updates every 0.7 s while the caller talks</span></div>
    <ol class="lines transcript">
      {line("agent", "Hi, you've reached Brightside Dental. I'm the automated assistant. How can I help?", agent=True, meta='<span class="chip">greeting from cache 3 ms</span>')}
      {line("caller", "Hi, I need to move my cleaning, I can't do Friday.", meta='<span class="chip">heard 0.31 s</span>')}
      {line("agent", "Of course. Can I have your name and date of birth?", agent=True, meta='<span class="chip chip--accent">reply 0.52 s</span>')}
      {line("caller", "Dana Whitfield, March 3rd 1988.", meta='<span class="chip">heard 0.29 s</span>')}
      {line("agent", 'Thanks Dana. Thursday has 10:30 or 2:15<span class="heard">, or if you prefer next week</span>', agent=True, meta='<span class="chip chip--accent">reply 0.61 s</span><span class="chip"><b>find_slots</b> 180 ms</span>')}
      <li class="cutline"><span>caller cut in at 00:31, agent stopped, kept only what was heard</span></li>
      {line("caller", "Ten thirty works.", meta='<span class="chip">heard 0.27 s</span>')}
      {line("agent", '<span data-stream>Booked. Thursday at 10:30 with Dr. Okafor. Anything else?</span><span class="caret" aria-hidden="true"></span>', agent=True, meta='<span class="chip chip--accent">reply 0.58 s</span><span class="chip"><b>book_slot</b> 240 ms</span>')}
    </ol></div>
  <div class="stack">
    <div class="well panel"><div class="panel__head"><h2>current step</h2><span class="readout">front desk case</span></div>
      <ol class="steps"><li class="done">Greet and say it's an AI</li><li class="done">Verify the patient</li><li class="done">Offer free slots</li><li class="now">Book and confirm</li><li>Close the call</li></ol></div>
    <div class="well panel"><div class="panel__head"><h2>tools fired</h2><span class="readout">3 calls, all ok</span></div>
      <ul class="tools">
        <li><code>verify_patient</code><span class="chip chip--accent">ok 96 ms</span><span class="readout args">name, dob matched record P-2291</span></li>
        <li><code>find_slots</code><span class="chip chip--accent">ok 180 ms</span><span class="readout args">thu 10:30, thu 14:15</span></li>
        <li><code>book_slot</code><span class="chip chip--accent">ok 240 ms</span><span class="readout args">thu 10:30, dr okafor, cleaning</span></li>
      </ul></div>
    <div class="well panel"><div class="panel__head"><h2>this call's speed</h2></div>
      <div class="chips"><span class="chip">silence wait 400 ms</span><span class="chip chip--accent">median reply 0.58 s</span><span class="chip">cut-ins 1</span><span class="chip">cost so far $0.0006</span></div></div>
  </div>
</div>
</div>
<div data-when="loading" hidden>
  <div class="page-title"><div><h1>live call</h1><p>Connecting to the call</p></div></div>
  <div class="well stage" aria-busy="true"><span class="sk" style="width:30%;height:18px"></span><span class="sk" style="width:100%;height:120px;margin-top:var(--space-lg)"></span></div>
  <div class="grid g-live"><div class="well panel"><span class="sk" style="width:40%"></span><span class="sk" style="width:90%;margin-top:var(--space-md)"></span><span class="sk" style="width:75%;margin-top:var(--space-sm)"></span><span class="sk" style="width:85%;margin-top:var(--space-sm)"></span></div><div class="well panel"><span class="sk" style="width:50%"></span><span class="sk" style="width:70%;margin-top:var(--space-md)"></span><span class="sk" style="width:60%;margin-top:var(--space-sm)"></span></div></div>
</div>
<div data-when="empty" hidden>
  <div class="page-title"><div><h1>live call</h1></div></div>
  <div class="well state-box blueprint"><h2>no call in progress</h2><p>When a caller rings one of your numbers, the call opens here with its words, steps and tools as they happen.</p><div class="btn-row"><a class="btn btn--primary" href="agents.html">place a test call</a><a class="btn btn--secondary" href="calls.html">see past calls</a></div></div>
</div>
<div data-when="error" hidden>
  <div class="page-title"><div><h1>live call</h1></div></div>
  <div class="well state-box"><span class="chip chip--error" role="status">voice offline</span><h2>the speech service is waking up</h2><p>The GPU that hears and speaks was asleep. A cold start took 80 s when we measured it. Calls that ring now go to your fallback number.</p><div class="btn-row"><button class="btn btn--secondary" type="button" data-mock="err-msg" data-does="checks the speech service again">check again</button><span id="err-msg" class="note" role="status"></span></div></div>
</div>
</div>
"""
    app("live.html", "Live call", "live.html", body, states("live", [("live", "live"), ("loading", "connecting"), ("empty", "no call"), ("error", "error"), ("ended", "ended")]))


# ---------------------------------------------------------------- calls list
def calls_page():
    sk_rows = "".join('<tr>' + "".join(f'<td><span class="sk" style="width:{w}%"></span></td>' for w in (60, 80, 70, 40, 50, 90, 70, 50)) + '</tr>' for _ in range(6))
    body = f"""
<div class="page-title"><div><h1>calls</h1><p>Every call, with its recording, words, tools and timing.</p></div><a class="btn btn--secondary" href="#">export csv</a></div>
<form class="filters" role="search" onsubmit="return false">
  <div class="field search"><label for="q">search</label><input class="input" id="q" type="search" placeholder="number, name or words said"></div>
  <div class="field"><label for="f-agent">agent</label><select class="input" id="f-agent"><option>all agents</option><option>Front desk</option><option>Clinic reminder</option></select></div>
  <div class="field"><label for="f-out">outcome</label><select class="input" id="f-out"><option>any outcome</option><option>Booked</option><option>Handed over</option><option>Cancelled</option><option>Hung up</option></select></div>
  <div class="field"><label for="f-lang">language</label><select class="input" id="f-lang"><option>any</option><option>English</option><option>Spanish</option></select></div>
  <div class="field"><label for="f-date">date</label><select class="input" id="f-date"><option>today</option><option>last 7 days</option><option>this month</option></select></div>
</form>
<div class="well panel" id="calls" data-states="full">
  <div data-when="full"><div class="table-wrap"><table class="t">{CALLS_HEAD}<tbody>{calls_rows(8)}</tbody></table></div>
    <div class="pager"><span>1 to 8 of 38 today</span><div class="btn-row"><button class="btn btn--ghost" type="button" disabled>previous</button><button class="btn btn--ghost" type="button">next</button></div></div></div>
  <div data-when="loading" hidden aria-busy="true"><div class="table-wrap"><table class="t">{CALLS_HEAD}<tbody>{sk_rows}</tbody></table></div></div>
  <div data-when="empty" hidden class="state-box"><h2>no calls yet</h2><p>Calls appear here the moment they end. Place a test call to see how one looks.</p><a class="btn btn--primary" href="agents.html">place a test call</a></div>
  <div data-when="nomatch" hidden class="state-box"><h2>no calls match these filters</h2><p>Nothing for “refund” with outcome handed over today. Widen the date or clear a filter.</p><button class="btn btn--secondary" type="button">clear filters</button></div>
  <div data-when="error" hidden class="state-box"><span class="chip chip--error" role="status">couldn't load</span><h2>the call log didn't answer</h2><p>Your calls are safe; the list just failed to load. Try again, and if it keeps failing we'll see it in our alerts.</p><button class="btn btn--secondary" type="button">try again</button></div>
</div>
"""
    app("calls.html", "Calls", "calls.html", body, states("calls", [("full", "full"), ("loading", "loading"), ("empty", "empty"), ("nomatch", "no match"), ("error", "error")]))


# ---------------------------------------------------------------- call detail
DETAIL_WAVE = wave([("a", 34), ("q", 4), ("c", 26), ("a", 12), ("c", 18), ("q", 4), ("a", 30), ("c", 22), ("a", 30), ("q", 3), ("c", 10), ("a", 20)], seed=9, w=1100, h=88, cut=88, head=120, label="Recording of the call, playhead at 01:04")


def tline(who, said, t, timing=None, agent=False, tools=""):
    tb = ""
    if timing:
        w, h_, th, s = timing
        tot = w + h_ + th + s
        tb = f'<div class="timing"><div class="tbar" role="img" aria-label="silence {w} ms, hearing {h_} ms, thinking {th} ms, first audio at {tot} ms"><span class="w" style="width:{w / 1400 * 100:.1f}%"></span><span class="h" style="width:{h_ / 1400 * 100:.1f}%"></span><span class="th" style="width:{th / 1400 * 100:.1f}%"></span><span class="s" style="width:{s / 1400 * 100:.1f}%"></span></div><span class="readout">reply began {tot / 1000:.2f} s after the caller stopped</span></div>'
    return line(f'{who}<br><span class="readout">{t}</span>', said, meta=tools, agent=agent).replace("</li>", tb + "</li>")


DETAIL = f"""
<div class="page-title"><div><div class="crumbs"><a href="calls.html">calls</a><span>/</span><span>09:12, +1 555 014 2290</span></div><h1>call with +1 555 014 2290</h1><p>Wednesday 16 December, 09:12, front desk agent, 2:41</p></div>
  <div class="btn-row"><button class="btn btn--secondary" type="button">copy link</button><button class="btn btn--secondary" type="button">download transcript</button></div></div>
<div class="well player">
  <div class="player__ctl"><button class="play" type="button" aria-label="Play recording">{PLAY}</button><span class="readout">01:04 / 02:41</span><span class="grow" style="flex:1"></span><div class="seg" role="group" aria-label="Speed" style="display:inline-flex;gap:var(--space-2xs)"><button class="btn btn--ghost" type="button">1x</button><button class="btn btn--ghost" type="button">1.5x</button><button class="btn btn--ghost" type="button">2x</button></div></div>
  <div style="margin-top:var(--space-md)">{DETAIL_WAVE}</div>
</div>
<div class="grid g-main">
  <div class="well panel"><div class="panel__head"><h2>transcript and timing per turn</h2><div class="tlegend"><span><i class="w"></i>silence wait</span><span><i class="h"></i>hearing</span><span><i class="th"></i>thinking</span><span><i class="s"></i>first audio</span></div></div>
    <ol class="lines">
      {tline("agent", "Hi, you've reached Brightside Dental. I'm the automated assistant. How can I help?", "00:00", agent=True)}
      {tline("caller", "Hi, I need to move my cleaning, I can't do Friday.", "00:06")}
      {tline("agent", "Of course. Can I have your name and date of birth?", "00:10", (400, 20, 300, 60), agent=True)}
      {tline("caller", "Dana Whitfield, March 3rd 1988.", "00:15")}
      {tline("agent", "Thanks Dana. Thursday has 10:30 or 2:15.", "00:24", (400, 15, 420, 70), agent=True, tools='<span class="chip"><b>verify_patient</b> ok</span><span class="chip"><b>find_slots</b> ok</span>')}
      <li class="cutline"><span>caller cut in at 00:31</span></li>
      {tline("caller", "Ten thirty works.", "00:31")}
      {tline("agent", "Booked. Thursday at 10:30 with Dr. Okafor. Anything else?", "00:36", (400, 10, 380, 70), agent=True, tools='<span class="chip"><b>book_slot</b> ok</span>')}
    </ol></div>
  <div class="stack">
    <div class="well panel"><h2 style="margin-bottom:var(--space-sm)">outcome</h2><div class="outcome-big">booked</div><dl class="kv"><dt>slot</dt><dd>Thu 17 Dec, 10:30</dd><dt>with</dt><dd>Dr. Okafor, cleaning</dd><dt>patient</dt><dd>Dana Whitfield, P-2291</dd><dt>handed over</dt><dd>no</dd></dl></div>
    <div class="well panel"><div class="panel__head"><h2>tool runs</h2><span class="readout">3, all ok</span></div>
      <ul class="tools">
        <li><code>verify_patient</code><span class="readout">96 ms</span><span class="readout args">in: name, dob; out: match P-2291</span></li>
        <li><code>find_slots</code><span class="readout">180 ms</span><span class="readout args">in: week of 14 Dec; out: 2 free slots</span></li>
        <li><code>book_slot</code><span class="readout">240 ms</span><span class="readout args">in: thu 10:30; out: confirmed, sms sent</span></li>
      </ul></div>
    <div class="well panel"><h2 style="margin-bottom:var(--space-sm)">call facts</h2><dl class="kv"><dt>median reply</dt><dd>0.86 s</dd><dt>cut-ins</dt><dd>1</dd><dt>voice</dt><dd>Ava, US English</dd><dt>model cost</dt><dd>$0.0011</dd><dt>minutes billed</dt><dd>3</dd></dl></div>
  </div>
</div>
"""

# ---------------------------------------------------------------- agents / cases
CASES = [("Front desk", "inbound, english, draft", True), ("Clinic reminder", "outbound, english", False), ("Failed delivery", "outbound, hindi and english", False), ("Cash on delivery", "outbound, hindi and english", False), ("Unclear address", "outbound, hindi and english", False)]
VOICES = [("ava", "Ava", "female, US English", True), ("michael", "Michael", "male, US English", False), ("meera", "Meera", "female, Hindi and English", False), ("kabir", "Kabir", "male, Hindi and English", False)]
TOOLS = [("verify_patient", True), ("find_slots", True), ("book_slot", True), ("cancel_slot", True), ("send_sms", True), ("escalate", True), ("take_message", False), ("collect_payment", False)]


def agents_page():
    cl = "".join(f'<li><a href="agents.html"{" aria-current=\"true\"" if cur else ""}>{t}<small>{s}</small></a></li>' for t, s, cur in CASES)
    vp = "".join(f'<label><input type="radio" name="voice" value="{k}"{" checked" if on else ""}><span>{n}<br><small>{d}</small></span><button class="btn btn--ghost" type="button" aria-label="Hear {n}" data-mock="agent-msg" data-does="plays a 5-second sample of the voice">hear</button></label>' for k, n, d, on in VOICES)
    tl = "".join(f'<label class="check"><input type="checkbox"{" checked" if on else ""}><code>{t}</code></label>' for t, on in TOOLS)
    body = f"""
<div class="page-title"><div><h1>agents</h1><p>One agent per case: why it calls, what it may do, how to tell it went well.</p></div><button class="btn btn--secondary" type="button">new agent</button></div>
<div class="grid g-cases">
  <div class="well panel"><div class="panel__head"><h2>cases</h2></div><ul class="case-list">{cl}</ul></div>
  <div class="well panel">
    <div class="panel__head"><h2>front desk</h2><span class="chip chip--warn">draft, not answering calls</span></div>
    <div class="form-grid">
      <div class="field full"><label for="greet">greeting</label><textarea class="input" id="greet">Hi, you've reached Brightside Dental. I'm the automated assistant. How can I help?</textarea><span class="hint">Spoken from cache the moment the call connects. It must say it is automated.</span></div>
      <div class="field full"><label for="rules">your rules</label><textarea class="input" id="rules" style="min-height:140px">Book cleanings and check-ups only. For pain or swelling, offer the same-day emergency slot or hand over.
Never quote prices for treatment; say the dentist confirms them.
New patients: take name, date of birth and insurance before booking.</textarea><span class="hint">Plain language. These replace the case's built-in steps.</span></div>
      <div class="well locked full"><strong>always on, cannot be edited</strong><ul><li>Check who answered before sharing any details</li><li>Never say booked before a tool confirms it</li><li>Never invent facts, prices or slots</li><li>Hand over when unsure, angry or asked for a person</li></ul></div>
      <div class="field full"><span class="label" id="voice-l">voice</span><div class="voice-pick" role="radiogroup" aria-labelledby="voice-l">{vp}</div></div>
      <div class="field full"><span class="label">tools it may use</span><div class="events">{tl}</div></div>
      <div class="field"><label for="hand">hand over to</label><input class="input" id="hand" value="+1 555 010 0000 (front desk)"></div>
      <div class="field"><label for="hours">answers</label><select class="input" id="hours"><option>24 hours</option><option>outside office hours only</option></select></div>
    </div>
    <div class="savebar"><span id="agent-msg" class="note" role="status">Unsaved changes</span><div class="btn-row"><button class="btn btn--secondary" type="button" data-mock="agent-msg" data-does="opens a browser call with this draft; it uses minutes and model credit">test call in browser</button><button class="btn btn--primary" type="button">save draft</button></div></div>
  </div>
</div>
"""
    app("agents.html", "Agents", "agents.html", body)


NUMBERS = """
<div class="page-title"><div><h1>numbers and channels</h1><p>Where calls come in and go out. Each one runs one agent.</p></div><button class="btn btn--primary" type="button">add a number</button></div>
<div class="well panel"><div class="table-wrap"><table class="t">
  <thead><tr><th scope="col">number or channel</th><th scope="col">type</th><th scope="col">agent</th><th scope="col">hours</th><th scope="col">fallback</th><th scope="col">status</th><th scope="col" class="r"><span class="visually-hidden">actions</span></th></tr></thead>
  <tbody>
    <tr><td class="strong">+1 555 014 2290</td><td>inbound phone, Twilio</td><td>Front desk</td><td>24 hours</td><td class="readout">+1 555 010 0000</td><td><span class="chip chip--live">answering</span></td><td class="r"><button class="btn btn--ghost" type="button">edit</button></td></tr>
    <tr><td class="strong">+1 555 014 2291</td><td>outbound phone, Twilio</td><td>Clinic reminder</td><td>09:00 to 18:00</td><td class="readout">none</td><td><span class="chip chip--live">calling</span></td><td class="r"><button class="btn btn--ghost" type="button">edit</button></td></tr>
    <tr><td class="strong">website call button</td><td>browser, WebSocket</td><td>Front desk</td><td>24 hours</td><td class="readout">take a message</td><td><span class="chip">paused</span></td><td class="r"><button class="btn btn--ghost" type="button">edit</button></td></tr>
    <tr><td class="strong">+1 555 014 2292</td><td>inbound phone, Twilio</td><td><span class="muted">none</span></td><td>none</td><td class="readout">none</td><td><span class="chip chip--warn">needs an agent</span></td><td class="r"><button class="btn btn--ghost" type="button">connect</button></td></tr>
  </tbody></table></div></div>
<div class="grid g-half" style="margin-top:var(--space-md)">
  <div class="well panel"><h2 style="margin-bottom:var(--space-sm)">forward your existing number</h2><p class="muted" style="max-width:60ch">Keep the number your patients know. Forward it to +1 555 014 2290 when the line is busy or after hours, and the agent answers.</p></div>
  <div class="well panel"><h2 style="margin-bottom:var(--space-sm)">call recording notice</h2><p class="muted" style="max-width:60ch">Every greeting on these numbers says the call is automated and may be recorded. Change it per agent.</p></div>
</div>
"""


def settings_page():
    body = """
<div class="page-title"><div><h1>settings</h1><p>Brightside Dental workspace</p></div></div>
<div class="grid g-cases">
  <div class="side-tabs" role="tablist" aria-label="Settings" aria-orientation="vertical">
    <button role="tab" id="st-team" aria-controls="sp-team" aria-selected="true">team and invites</button>
    <button role="tab" id="st-bill" aria-controls="sp-bill" aria-selected="false" tabindex="-1">usage and billing</button>
    <button role="tab" id="st-api" aria-controls="sp-api" aria-selected="false" tabindex="-1">api and webhooks</button>
  </div>
  <div>
    <div id="sp-team" role="tabpanel" aria-labelledby="st-team" class="stack">
      <div class="well panel"><div class="panel__head"><h2>invite someone</h2><span class="readout">invite-only, google sign-in</span></div>
        <form class="inline-form" data-endpoint="" onsubmit="return false"><div class="field"><label for="inv">google email</label><input class="input" id="inv" type="email" placeholder="name@brightsidedental.example"></div><div class="field" style="flex:0 0 160px;min-width:160px"><label for="role">role</label><select class="input" id="role"><option>viewer</option><option>editor</option><option>owner</option></select></div><button class="btn btn--primary" type="submit">send invite</button></form></div>
      <div class="well panel"><div class="panel__head"><h2>team</h2><span class="readout">4 people</span></div>
        <div class="table-wrap"><table class="t"><thead><tr><th scope="col">person</th><th scope="col">role</th><th scope="col">status</th><th scope="col">last seen</th><th scope="col" class="r"><span class="visually-hidden">actions</span></th></tr></thead><tbody>
          <tr><td class="strong">Priya N.<br><span class="muted small">priya@brightsidedental.example</span></td><td>owner</td><td><span class="chip chip--accent">active</span></td><td class="readout">now</td><td class="r"></td></tr>
          <tr><td class="strong">Marcus O.<br><span class="muted small">marcus@brightsidedental.example</span></td><td>editor</td><td><span class="chip chip--accent">active</span></td><td class="readout">2 h ago</td><td class="r"><button class="btn btn--ghost" type="button">remove</button></td></tr>
          <tr><td class="strong">front.desk@brightsidedental.example</td><td>viewer</td><td><span class="chip">invited</span></td><td class="readout">never</td><td class="r"><button class="btn btn--ghost" type="button">resend</button></td></tr>
          <tr><td class="strong">Lena K.<br><span class="muted small">lena@brightsidedental.example</span></td><td>viewer</td><td><span class="chip chip--accent">active</span></td><td class="readout">3 d ago</td><td class="r"><button class="btn btn--ghost" type="button">remove</button></td></tr>
        </tbody></table></div></div>
    </div>
    <div id="sp-bill" role="tabpanel" aria-labelledby="st-bill" class="stack" hidden>
      <div class="well stats" style="grid-template-columns:repeat(3,minmax(0,1fr))"><div class="stat"><span class="k">plan</span><span class="v">growth</span><span class="s">$349 a month, 1,000 minutes</span></div><div class="stat"><span class="k">minutes used</span><span class="v">612<small>of 1,000</small></span><div class="meter"><span style="width:61.2%"></span></div></div><div class="stat"><span class="k">renews</span><span class="v">1 Jan</span><span class="s">extra minutes $0.20 each</span></div></div>
      <div class="well panel"><div class="panel__head"><h2>invoices</h2></div><div class="table-wrap"><table class="t"><thead><tr><th scope="col">month</th><th scope="col">minutes</th><th scope="col" class="r">amount</th><th scope="col" class="r"><span class="visually-hidden">download</span></th></tr></thead><tbody>
        <tr><td>November 2026</td><td class="readout">944</td><td class="r readout">$349.00</td><td class="r"><a class="link small" href="#">pdf</a></td></tr>
        <tr><td>October 2026</td><td class="readout">1,060</td><td class="r readout">$361.00</td><td class="r"><a class="link small" href="#">pdf</a></td></tr>
      </tbody></table></div></div>
      <div class="well panel"><h2 style="margin-bottom:var(--space-sm)">spending limit</h2><div class="inline-form"><div class="field"><label for="cap">stop extra minutes after</label><input class="input" id="cap" value="$60 a month"></div><button class="btn btn--secondary" type="button">save limit</button></div></div>
    </div>
    <div id="sp-api" role="tabpanel" aria-labelledby="st-api" class="stack" hidden>
      <div class="well panel"><div class="panel__head"><h2>api key</h2><span class="readout">created 2 Dec by Priya N.</span></div><div class="secret"><code>es_live_4f9c...redacted...a21b</code><button class="btn btn--secondary" type="button">copy</button><button class="btn btn--danger" type="button">rotate</button></div><p class="note" style="margin-top:var(--space-xs)">Shown once at creation. Keep it in your server's environment, never in a web page.</p></div>
      <div class="well panel"><div class="panel__head"><h2>webhook</h2><span class="chip chip--accent">last delivery 200, 09:14</span></div>
        <div class="field"><label for="hook">url</label><input class="input" id="hook" value="https://api.brightsidedental.example/earshot"></div>
        <div class="field" style="margin-top:var(--space-md)"><span class="label">events</span><div class="events"><label class="check"><input type="checkbox" checked><code>call.started</code></label><label class="check"><input type="checkbox" checked><code>call.ended</code></label><label class="check"><input type="checkbox" checked><code>tool.ran</code></label><label class="check"><input type="checkbox" checked><code>handoff.requested</code></label><label class="check"><input type="checkbox"><code>transcript.ready</code></label><label class="check"><input type="checkbox"><code>usage.threshold</code></label></div></div>
        <div class="savebar"><span class="note">Signed with your key in the X-Earshot-Signature header.</span><div class="btn-row"><button class="btn btn--secondary" type="button">send a test event</button><button class="btn btn--primary" type="button">save</button></div></div></div>
    </div>
  </div>
</div>
"""
    app("settings.html", "Settings", "settings.html", body)


# ---------------------------------------------------------------- index of mock-ups
def index_page():
    groups = [
        ("public site", [("landing.html", "landing"), ("pricing.html", "pricing"), ("india.html", "india"), ("book-demo.html", "book a demo"), ("login.html", "log in"), ("privacy.html", "privacy")]),
        ("app", [("app-home.html", "home"), ("live.html", "live call"), ("calls.html", "calls"), ("call-detail.html", "call detail"), ("agents.html", "agents"), ("numbers.html", "numbers and channels"), ("settings.html", "settings")]),
    ]
    g = ""
    for name, items in groups:
        li = "".join(f'<li><a class="link" href="{h}">{t}</a><span class="readout">{h}</span></li>' for h, t in items)
        g += f'<section style="border:0;padding-block:var(--space-3xl) 0"><h2 style="margin-bottom:var(--space-md)">{name}</h2><ul class="agenda idx">{li}</ul></section>'
    (OUT / "index.html").write_text(head("All pages", "site.css") + f"""<body>
{sample()}
<main id="main" class="container" style="padding-block:var(--space-3xl)">
  <a class="wordmark" href="landing.html">{GLYPH}earshot</a>
  <h1 style="margin-top:var(--space-xl);font-size:var(--text-display-s)">mock-ups</h1>
  <p class="lead muted" style="margin-top:var(--space-sm)">Static pages for the redesign. Screenshots are in shots/. Rebuild with python3 build.py.</p>
  {g}
</main>
<script src="mock.js"></script>
</body>
</html>
""")


if __name__ == "__main__":
    build_css()
    public("landing.html", "AI phone agents that answer every call", "landing.html", LANDING)
    public("pricing.html", "Pricing", "pricing.html", PRICING)
    public("india.html", "India: COD and delivery calls", "india.html", INDIA)
    public("book-demo.html", "Book a demo", "", BOOK)
    public("privacy.html", "Privacy", "", PRIVACY)
    login_page()
    app("app-home.html", "Home", "app-home.html", HOME)
    live_page()
    calls_page()
    app("call-detail.html", "Call detail", "calls.html", DETAIL)
    agents_page()
    app("numbers.html", "Numbers and channels", "numbers.html", NUMBERS)
    settings_page()
    index_page()
    for f in OUT.glob("*.html"):  # typographic apostrophes in text, never in attributes or scripts
        h = f.read_text()
        h = re.sub(r">([^<]*)<", lambda m: ">" + re.sub(r"(\w)'(\w)", "\\1\u2019\\2", m.group(1)) + "<", h)
        f.write_text(h)
    print("wrote", len(list(OUT.glob("*.html"))), "pages")
