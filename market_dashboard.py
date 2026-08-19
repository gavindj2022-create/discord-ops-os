"""One-page Market Dashboard — everything on a single, phone-friendly HTML page.

Pulls the whole market stack (tracker + strategies, signals, patterns, AI
Boom-vs-Crash, froth, indicators, portfolio, news) into one dark, visual page
with clickable links. Inspired by the "Claude trading bot" dashboard reels:
gauges up top, strategy tracker in the middle, risk rules always visible.

Every section is best-effort: a failed fetch renders a placeholder, never a
crash. Output:
  · vault  Dashboard/Market Dashboard.html   (open on PC, always current)
  · Discord #market-brief                    (HTML attached + summary embed,
                                              tap the file on phone → open in browser)

CLI:  python market_dashboard.py           build + save only
      python market_dashboard.py --post    build + save + post to #market-brief
"""

import html as html_mod
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from discord_lib import embed, load_json, post_webhook, syslog

VAULT = Path(r"C:\Users\ninja\Gavs Brain\Gavs Brain")
OUT_PATH = VAULT / "Dashboard" / "Market Dashboard.html"
PUBLISH_STATE = Path(__file__).parent / "dashboard_publish.json"
GIST_FILENAME = "market_dashboard.html"

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def esc(text):
    return html_mod.escape(str(text or ""))


def yahoo(sym):
    return f"https://finance.yahoo.com/quote/{sym}"


def tradingview(sym):
    tv = {"SPY": "AMEX-SPY", "QQQ": "NASDAQ-QQQ", "BTC-USD": "CRYPTO-BTCUSD",
          "GC=F": "COMEX-GC1%21", "CL=F": "NYMEX-CL1%21"}.get(sym)
    return f"https://www.tradingview.com/symbols/{tv}/" if tv else yahoo(sym)


# ── data ──

def build_data():
    """Gather every section, each best-effort."""
    data = {"generated": datetime.now().strftime("%A, %B %d · %H:%M"), "errors": []}

    def grab(key, fn):
        try:
            data[key] = fn()
        except Exception as exc:
            data[key] = None
            data["errors"].append(f"{key}: {exc}")

    import ai_bubble
    import ai_debate
    import market_indicators
    import news_brief
    import patterns
    import portfolio
    import trade_signals

    def _signals():
        sigs, states = trade_signals.scan_all()
        return {"signals": sigs, "states": states}

    grab("signals", _signals)
    grab("patterns", patterns.detect_all)
    grab("debate", lambda: ai_debate.debate_summary(include_headlines=False))
    grab("froth", ai_bubble.froth_score)
    grab("indicators", market_indicators.build_indicators)

    def _portfolio():
        quotes = portfolio.fetch_all_quotes()
        holdings = []
        total = day_change = 0.0
        for h in portfolio.all_holdings():
            q = quotes.get(h["sym"])
            if not q:
                holdings.append({"sym": h["sym"], "yf": h.get("yf", h["sym"]),
                                 "price": None, "pct": None, "value": None})
                continue
            qty = h.get("qty") or 0
            value = q["price"] * qty
            total += value
            day_change += value - q["prev_close"] * qty
            holdings.append({"sym": h["sym"], "yf": h.get("yf", h["sym"]),
                             "price": q["price"], "pct": q["pct"], "value": value})
        holdings.sort(key=lambda x: x["value"] or 0, reverse=True)
        pct_day = (day_change / (total - day_change) * 100) if (total - day_change) else 0.0
        return {"holdings": holdings, "total": total, "day_change": day_change,
                "pct_day": pct_day}

    grab("portfolio", _portfolio)

    def _news():
        items, _ = news_brief.fetch_news_items()
        hits = news_brief.portfolio_hits(items)
        return {"items": items[:8], "hits": hits[:4]}

    grab("news", _news)
    return data


# ── html pieces ──

CSS = """
:root{--bg:#0b0d12;--card:#12151d;--card2:#171b26;--line:#232a3a;--txt:#e8e6df;
--dim:#8b93a7;--gold:#d4af37;--cyan:#22d3ee;--green:#2ecc71;--red:#e74c3c;
--yellow:#f1c40f}
*{margin:0;padding:0;box-sizing:border-box}
body{background:var(--bg);color:var(--txt);font:15px/1.5 'Segoe UI',system-ui,sans-serif;padding:18px}
a{color:var(--cyan);text-decoration:none}a:hover{text-decoration:underline}
.wrap{max-width:1200px;margin:0 auto}
header{display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;
border-bottom:1px solid var(--line);padding-bottom:12px;margin-bottom:18px}
h1{font-size:22px;letter-spacing:.12em;color:var(--gold);font-weight:600}
h1 span{color:var(--txt);font-weight:300}
.stamp{color:var(--dim);font-size:13px}
.grid{display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(320px,1fr))}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px}
.card h2{font-size:12px;letter-spacing:.18em;text-transform:uppercase;color:var(--dim);
margin-bottom:12px;display:flex;justify-content:space-between;align-items:center}
.card h2 .pill{font-size:11px;letter-spacing:0;text-transform:none;color:var(--bg);
background:var(--gold);border-radius:99px;padding:1px 9px;font-weight:700}
.full{grid-column:1/-1}
.gauges{display:flex;gap:18px;justify-content:space-around;flex-wrap:wrap}
.gauge{text-align:center;width:130px}
.donut{width:110px;height:110px;border-radius:50%;margin:0 auto 8px;display:grid;place-items:center;position:relative}
.donut::before{content:'';position:absolute;inset:10px;border-radius:50%;background:var(--card)}
.donut b{position:relative;font-size:24px}
.donut small{position:relative;display:block;font-size:10px;color:var(--dim)}
.glabel{font-size:12px;color:var(--dim)}
.gread{font-size:13px;font-weight:600;margin-top:2px}
table{width:100%;border-collapse:collapse;font-size:14px}
th{color:var(--dim);text-align:left;font-size:11px;letter-spacing:.1em;text-transform:uppercase;
padding:4px 8px;border-bottom:1px solid var(--line)}
td{padding:7px 8px;border-bottom:1px solid #1b2130}
tr:last-child td{border-bottom:none}
.r{text-align:right}.mono{font-variant-numeric:tabular-nums}
.chip{display:inline-block;border-radius:6px;padding:1px 8px;font-size:12px;font-weight:600}
.chip.g{background:#153f2a;color:var(--green)}.chip.r{background:#43201d;color:#ff8a80}
.chip.y{background:#3f3a15;color:var(--yellow)}.chip.n{background:#20263a;color:var(--dim)}
.up{color:var(--green)}.dn{color:#ff8a80}.dim{color:var(--dim)}
.sig{background:var(--card2);border:1px solid var(--line);border-left:4px solid var(--cyan);
border-radius:10px;padding:12px;margin-bottom:10px}
.sig.long{border-left-color:var(--green)}.sig.short{border-left-color:var(--red)}
.sig .top{font-weight:700;font-size:15px;margin-bottom:4px}
.sig .note{color:var(--dim);font-size:13px;margin-bottom:8px}
.kv{display:flex;gap:14px;flex-wrap:wrap;font-size:13px}
.kv b{color:var(--gold)}
.pat{padding:8px 0;border-bottom:1px solid #1b2130}
.pat:last-child{border-bottom:none}
.pat .meaning{color:var(--dim);font-size:13px;display:block;margin-top:2px}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.case h3{font-size:13px;margin-bottom:8px}
.case div{font-size:13px;color:var(--txt);padding:4px 0;border-bottom:1px solid #1b2130}
.case div:last-child{border-bottom:none}
.case .why{color:var(--dim)}
ul.news{list-style:none}
ul.news li{padding:6px 0;border-bottom:1px solid #1b2130;font-size:14px}
ul.news li:last-child{border-bottom:none}
ul.news .src{color:var(--dim);font-size:12px}
.rules{background:linear-gradient(135deg,#1a1408,#12151d);border:1px solid #3a3220;
border-radius:14px;padding:16px;font-size:14px}
.rules b{color:var(--gold)}
.links{display:flex;gap:10px;flex-wrap:wrap;margin-top:10px}
.links a{background:var(--card2);border:1px solid var(--line);border-radius:8px;
padding:5px 12px;font-size:13px}
footer{color:var(--dim);font-size:12px;text-align:center;margin-top:22px}
@media(max-width:720px){.cols{grid-template-columns:1fr}body{padding:10px}}
"""


def donut(value, lo, hi, color, label, read, center=None, unit=""):
    """CSS conic-gradient donut gauge, 0-100 style."""
    if value is None:
        return f"<div class='gauge'><div class='donut' style='background:#20263a'><b>–</b></div><div class='glabel'>{esc(label)}</div></div>"
    pct = max(0, min(100, (value - lo) / ((hi - lo) or 1) * 100))
    deg = pct * 3.6
    center_txt = center if center is not None else f"{value:+d}" if lo < 0 else f"{round(value)}"
    return (f"<div class='gauge'><div class='donut' style=\"background:conic-gradient({color} {deg}deg,#20263a {deg}deg)\">"
            f"<b style='color:{color}'>{esc(center_txt)}<small>{esc(unit)}</small></b></div>"
            f"<div class='glabel'>{esc(label)}</div><div class='gread' style='color:{color}'>{esc(read)}</div></div>")


def _chip_class(state):
    s = state or ""
    if any(k in s for k in ("LONG", "BREAKOUT", "UPTREND", "↑")):
        return "g"
    if any(k in s for k in ("SHORT", "BREAKDOWN", "DOWNTREND", "↓")):
        return "r"
    if any(k in s for k in ("stretch", "coiled")):
        return "y"
    return "n"


STRATEGY_SHORT = {"SPY": "mean reversion · 15m", "QQQ": "mean reversion · 15m",
                  "BTC-USD": "breakout · 1h", "GC=F": "trend · daily",
                  "CL=F": "trend · daily"}


def tracker_card(sig_data):
    if not sig_data:
        return "<div class='card full'><h2>Main tracker</h2><p class='dim'>data unavailable</p></div>"
    rows = []
    for st in sig_data["states"]:
        price = st.get("price")
        detail = ""
        if st.get("z") is not None:
            detail = f"z {st['z']:+.2f} · RSI {st.get('rsi')}"
        elif st.get("adx") is not None:
            detail = f"ADX {st['adx']}"
        elif "hi" in st:
            detail = f"channel ${st['lo']:,.0f}–${st['hi']:,.0f}"
        rows.append(
            f"<tr><td>{st.get('emoji', '')} <a href='{tradingview(st['sym'])}' target='_blank'>"
            f"<b>{esc(st['label'])}</b></a></td>"
            f"<td class='dim'>{esc(STRATEGY_SHORT.get(st['sym'], ''))}</td>"
            f"<td class='r mono'>{f'${price:,.2f}' if price else '–'}</td>"
            f"<td><span class='chip {_chip_class(st.get('state'))}'>{esc(st.get('state', ''))}</span></td>"
            f"<td class='dim mono'>{esc(detail)}</td></tr>")
    return ("<div class='card full'><h2>🎛️ Main tracker <span class='pill'>live strategy state</span></h2>"
            "<table><tr><th>Instrument</th><th>Strategy</th><th>Price</th><th>State</th><th>Read</th></tr>"
            + "".join(rows) + "</table></div>")


def signals_card(sig_data):
    if not sig_data or not sig_data["signals"]:
        return ("<div class='card'><h2>⚡ Active signals</h2>"
                "<p class='dim'>No live entries right now — the engine posts to #market-brief the moment a setup triggers.</p></div>")
    cards = []
    for s in sig_data["signals"]:
        side = s["side"]
        target = f"${s['target']:,.2f}" if s.get("target") else "trail"
        cards.append(
            f"<div class='sig {side}'><div class='top'>{s['emoji']} {esc(s['label'])} · "
            f"{'🟢 LONG' if side == 'long' else '🔴 SHORT'} <span class='dim'>· {esc(s['time'])}</span></div>"
            f"<div class='note'>{esc(s['note'])}</div>"
            f"<div class='kv'><span>Entry <b>${s['entry']:,.2f}</b></span>"
            f"<span>Stop <b>${s['stop']:,.2f}</b> (hard −1%)</span>"
            f"<span>Target <b>{target}</b></span>"
            f"<span>Size <b>${s['size']['notional']:,.0f}</b> · vol ×{s['size']['vol_scalar']}</span>"
            f"<span>Risk <b>${s['size']['risk_usd']:,.0f}</b></span></div></div>")
    return f"<div class='card'><h2>⚡ Active signals</h2>{''.join(cards)}</div>"


def patterns_card(hits):
    if hits is None:
        return "<div class='card'><h2>🧩 Patterns</h2><p class='dim'>unavailable</p></div>"
    if not hits:
        return "<div class='card'><h2>🧩 Patterns recognized</h2><p class='dim'>Nothing notable on the tracker today.</p></div>"
    rows = []
    chip = {"bull": "g", "bear": "r", "neutral": "y"}
    for h in hits[:9]:
        rows.append(
            f"<div class='pat'><span class='chip {chip.get(h['bias'], 'n')}'>{h['emoji']} {esc(h['name'])}</span> "
            f"{h['inst_emoji']} <b>{esc(h['label'])}</b> — {esc(h['detail'])}"
            f"<span class='meaning'>↳ {esc(h['meaning'])}</span></div>")
    return f"<div class='card'><h2>🧩 Patterns recognized <span class='pill'>{len(hits)}</span></h2>{''.join(rows)}</div>"


def debate_card(s):
    if not s:
        return "<div class='card'><h2>⚖️ AI Boom vs Crash</h2><p class='dim'>unavailable</p></div>"
    def case(rows):
        out = []
        for f in rows[:5]:
            out.append(f"<div>{f['emoji']} <b>{esc(f['label'])}</b><br><span class='why'>{esc(f['detail'])}</span></div>")
        return "".join(out) or "<div class='why'>no strong signals</div>"
    return (f"<div class='card full'><h2>⚖️ AI Boom vs Crash — weight of evidence</h2>"
            f"<div class='cols'><div class='case'><h3 class='up'>🐂 BULL / BOOM</h3>{case(s['bull'])}</div>"
            f"<div class='case'><h3 class='dn'>🐻 BEAR / CRASH</h3>{case(s['bear'])}</div></div>"
            f"<p style='margin-top:10px;font-size:13px'><b style='color:var(--gold)'>⚡ Swing factor:</b> {esc(s['swing'])} "
            f"<span class='dim'>— the single strongest signal moving the tape right now.</span></p></div>")


def portfolio_card(p):
    if not p:
        return "<div class='card'><h2>💼 Portfolio</h2><p class='dim'>unavailable</p></div>"
    rows = []
    for h in p["holdings"]:
        if h["price"] is None:
            rows.append(f"<tr><td><a href='{yahoo(h['yf'])}' target='_blank'>{esc(h['sym'])}</a></td>"
                        f"<td class='r dim' colspan='3'>n/a</td></tr>")
            continue
        cls = "up" if h["pct"] >= 0 else "dn"
        rows.append(f"<tr><td><a href='{yahoo(h['yf'])}' target='_blank'><b>{esc(h['sym'])}</b></a></td>"
                    f"<td class='r mono'>${h['price']:,.2f}</td>"
                    f"<td class='r mono {cls}'>{h['pct']:+.2f}%</td>"
                    f"<td class='r mono'>${h['value']:,.2f}</td></tr>")
    cls = "up" if p["day_change"] >= 0 else "dn"
    head = (f"<span class='pill'>${p['total']:,.0f} · "
            f"{p['pct_day']:+.2f}% today</span>")
    return (f"<div class='card'><h2>💼 Portfolio {head}</h2>"
            f"<table><tr><th>Holding</th><th class='r'>Price</th><th class='r'>Day</th><th class='r'>Value</th></tr>"
            + "".join(rows) + "</table></div>")


def indicators_card(ind):
    if not ind:
        return "<div class='card'><h2>📊 Indicators</h2><p class='dim'>unavailable</p></div>"
    def strip_md(line):
        return line.replace("**", "").replace("`", "")
    blocks = []
    for title, lines in (("Sentiment", ind["sentiment"]), ("Rates & Dollar", ind["rates"]),
                         ("Commodities", ind["commodities"]), ("Breadth", [ind["breadth"]])):
        rows = "".join(f"<div style='padding:3px 0;font-size:14px'>{esc(strip_md(l))}</div>" for l in lines)
        blocks.append(f"<div style='margin-bottom:10px'><h3 style='font-size:12px;color:var(--dim);letter-spacing:.1em;text-transform:uppercase;margin-bottom:4px'>{title}</h3>{rows}</div>")
    return f"<div class='card'><h2>📊 Cross-asset indicators</h2>{''.join(blocks)}</div>"


def news_card(news):
    if not news:
        return "<div class='card'><h2>📰 News</h2><p class='dim'>unavailable</p></div>"
    lis = []
    for h in news["hits"]:
        it = h["item"]
        lis.append(f"<li>🎯 <b>{esc(h['sym'])}</b> — <a href='{esc(it.get('link'))}' target='_blank'>"
                   f"{esc(it.get('title', '')[:110])}</a> <span class='src'>({esc(it.get('source'))})</span></li>")
    for it in news["items"]:
        lis.append(f"<li><a href='{esc(it.get('link'))}' target='_blank'>{esc(it.get('title', '')[:110])}</a> "
                   f"<span class='src'>({esc(it.get('source'))} · {esc(it.get('lane'))})</span></li>")
    return f"<div class='card'><h2>📰 Signal news <span class='pill'>portfolio hits first</span></h2><ul class='news'>{''.join(lis[:12])}</ul></div>"


def render_html(data):
    import trade_signals
    cfg = trade_signals.load_config()

    d = data.get("debate")
    tilt_donut = donut(d["tilt"] if d else None, -100, 100,
                       "var(--green)" if d and d["tilt"] >= 15 else ("var(--red)" if d and d["tilt"] <= -15 else "var(--yellow)"),
                       "AI Boom ⇄ Crash", d["label"] if d else "n/a",
                       center=f"{d['tilt']:+d}" if d else None)
    froth = data.get("froth")
    froth_score = froth[0] if froth else None
    froth_donut = donut(froth_score, 0, 100,
                        "var(--red)" if (froth_score or 0) >= 66 else ("var(--yellow)" if (froth_score or 0) >= 40 else "var(--green)"),
                        "Froth score", froth[1].split("—")[0].replace("🔴", "").replace("🟡", "").replace("🟢", "").strip() if froth else "n/a")
    ind = data.get("indicators")
    fg = ind["fear_greed"] if ind else None
    fg_donut = donut(fg["score"] if fg else None, 0, 100,
                     "var(--red)" if fg and fg["score"] >= 75 else ("var(--green)" if fg and fg["score"] <= 30 else "var(--yellow)"),
                     "Fear & Greed", fg["rating"] if fg else "n/a")

    quick_links = ("<div class='links'>"
                   f"<a href='{tradingview('SPY')}' target='_blank'>📈 SPY chart</a>"
                   f"<a href='{tradingview('QQQ')}' target='_blank'>🤖 QQQ chart</a>"
                   f"<a href='{tradingview('BTC-USD')}' target='_blank'>₿ BTC chart</a>"
                   f"<a href='{tradingview('GC=F')}' target='_blank'>🥇 Gold chart</a>"
                   f"<a href='{tradingview('CL=F')}' target='_blank'>🛢️ Oil chart</a>"
                   "<a href='https://edition.cnn.com/markets/fear-and-greed' target='_blank'>😱 CNN F&G</a>"
                   "<a href='https://www.forexfactory.com/calendar' target='_blank'>🗓️ Econ calendar</a>"
                   "</div>")

    rules = (f"<div class='rules full'><b>🛡️ RISK RULES (non-negotiable)</b> — "
             f"Hard <b>{cfg['stop_pct']:g}% stop</b> on every trade, no exceptions · "
             f"risk <b>{cfg['risk_pct']:g}%</b> of the ${cfg['account_size']:,} account per trade · "
             f"position size shrinks automatically when volatility rises (vol scalar "
             f"{cfg['vol_scalar_min']}–{cfg['vol_scalar_max']}×) · one signal per bar, no revenge trades."
             f"{quick_links}</div>")

    errors = ""
    if data.get("errors"):
        errors = f"<footer>degraded sections: {esc('; '.join(data['errors'][:4]))}</footer>"

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Limitless · Market Dashboard</title><style>{CSS}</style></head>
<body><div class="wrap">
<header><h1>LIMITLESS <span>· MARKET DASHBOARD</span></h1>
<div class="stamp">{esc(data['generated'])} · auto-generated by Alfred</div></header>
<div class="grid">
<div class="card full"><h2>🌡️ Market mood</h2><div class="gauges">{tilt_donut}{fg_donut}{froth_donut}</div></div>
{tracker_card(data.get('signals'))}
{signals_card(data.get('signals'))}
{patterns_card(data.get('patterns'))}
{debate_card(data.get('debate'))}
{portfolio_card(data.get('portfolio'))}
{indicators_card(data.get('indicators'))}
{news_card(data.get('news'))}
{rules}
</div>
<footer>Limitless · Alfred · keyless data (Yahoo/CNN/FRED/RSS) · not financial advice</footer>
{errors}
</div></body></html>"""


# ── save + post ──

def publish_gist(html_path):
    """Publish/refresh the dashboard as a SECRET GitHub gist (via the logged-in
    gh CLI) and return a permanent, browser-openable link through gistpreview.

    The gist is created once and PATCHed in place on every refresh, so the URL
    never changes — safe to pin in Discord. Secret gist = unguessable id, not
    listed or indexed (anyone WITH the link can view). Returns None on any
    failure so callers can fall back to the Discord attachment link.

    OPT-IN: does nothing until Gav sets "publish": true in
    dashboard_publish.json — publishing portfolio data to an external URL is
    deliberately his call, not Alfred's."""
    import subprocess
    try:
        state = json.loads(PUBLISH_STATE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        state = {}
    if not state.get("publish"):
        return None
    gist_id = state.get("gist_id")
    file_arg = f"files[{GIST_FILENAME}][content]=@{html_path}"
    try:
        if gist_id:
            subprocess.run(
                ["gh", "api", f"gists/{gist_id}", "-X", "PATCH", "-F", file_arg],
                check=True, capture_output=True, timeout=60)
        else:
            out = subprocess.run(
                ["gh", "api", "gists", "-X", "POST",
                 "-F", "description=Limitless Market Dashboard (auto-updated by Alfred)",
                 "-F", "public=false", "-F", file_arg, "--jq", ".id"],
                check=True, capture_output=True, timeout=60, text=True)
            gist_id = out.stdout.strip()
            state["gist_id"] = gist_id
            PUBLISH_STATE.write_text(json.dumps(state, indent=2), encoding="utf-8")
        return f"https://gistpreview.github.io/?{gist_id}/{GIST_FILENAME}"
    except Exception as exc:
        syslog(f"dashboard gist publish failed: {exc}", "warn")
        return None


def stable_link():
    """The permanent dashboard URL (None until first publish)."""
    try:
        gist_id = json.loads(PUBLISH_STATE.read_text(encoding="utf-8")).get("gist_id")
        return f"https://gistpreview.github.io/?{gist_id}/{GIST_FILENAME}" if gist_id else None
    except (OSError, json.JSONDecodeError):
        return None


def save(html_text, path=OUT_PATH):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html_text, encoding="utf-8")
    return path


def summary_embed(data, note="", link=None):
    d = data.get("debate")
    froth = data.get("froth")
    sig = data.get("signals") or {"signals": [], "states": []}
    import trade_signals
    lines = trade_signals.tracker_lines(sig["states"]) if sig["states"] else ["no data"]
    desc = (f"⚖️ **AI Boom vs Crash:** {d['emoji']} `{d['tilt']:+d}` · {d['label']}\n" if d else "") + \
           (f"🫧 **Froth:** `{froth[0]}/100`\n" if froth else "") + \
           f"⚡ **Live signals:** {len(sig['signals'])}\n\n" + "\n".join(lines)
    if link:
        desc = f"### [🔗 OPEN THE DASHBOARD]({link})\n*(tap the title or this link — opens in your browser)*\n\n" + desc
    if note:
        desc += f"\n\n{note}"
    return embed(
        title="🖥️ MARKET DASHBOARD",
        url=link,
        description=desc[:3900],
        color=0x22D3EE,
        footer="Limitless · Alfred · one-page market dashboard",
        timestamp=True,
    )


def post(html_path, data):
    """Post the dashboard to #market-brief with a clickable link.

    Primary link = permanent gistpreview URL (opens in the browser anywhere,
    never changes → pinnable). Fallback = the Discord CDN attachment link
    (downloads rather than renders, but always available)."""
    hooks = load_json("webhooks.json")
    url = hooks.get("market_brief")
    if not url:
        return None
    link = publish_gist(html_path)
    note = ""
    try:
        import requests  # noqa: F401  (post_webhook_file needs it)
        from discord_lib import post_webhook_file
        msg = post_webhook_file(url, html_path, content="")
        attachments = (msg or {}).get("attachments") or []
        if attachments and not link:
            link = attachments[0].get("url")
            note = ("*(this link saves the page, then it opens — for an instant "
                    "permanent link see “Dashboard link options” in OPERATIONS.md)*")
    except Exception as exc:
        syslog(f"dashboard file post skipped: {exc}", "warn")
    return post_webhook(url, embeds=[summary_embed(data, note=note, link=link)])


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    data = build_data()
    path = save(render_html(data))
    print(f"dashboard written: {path}")
    if "--post" in argv:
        msg = post(path, data)
        link = ((msg or {}).get("embeds") or [{}])[0].get("url")
        print("dashboard posted to #market-brief")
        if link:
            print("link:", link)
    if data["errors"]:
        print("degraded sections:", "; ".join(data["errors"]))


if __name__ == "__main__":
    main()
