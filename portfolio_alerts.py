"""Portfolio price / percent-move alerts for Founder OS.

Reuses the live Yahoo quotes from portfolio.py. Alerts are checked during market
hours by the scheduler and pushed to #watchlist (phone push via Discord). Each
alert fires at most once per day so a crossed threshold doesn't spam.

State: alerts.json -> {"alerts": [ {alert}, ... ]}
"""

import sys
import uuid
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import portfolio
from discord_lib import embed, load_json, post_webhook, save_json

ALERTS_FILE = "alerts.json"
CONDITIONS = ("above", "below", "move")


# ── state ──

def load_alerts():
    return (load_json(ALERTS_FILE) or {}).get("alerts", [])


def save_alerts(alerts):
    save_json(ALERTS_FILE, {"alerts": alerts})


def _yf_for(sym):
    for h in portfolio.all_holdings():
        if h["sym"].upper() == sym.upper():
            return h.get("yf", sym)
    return sym  # not a holding — assume the symbol is the Yahoo symbol


def add_alert(sym, condition, value):
    condition = condition.lower().strip()
    if condition not in CONDITIONS:
        raise ValueError(f"condition must be one of {CONDITIONS}")
    alert = {
        "id": uuid.uuid4().hex[:6],
        "sym": sym.upper().strip(),
        "yf": _yf_for(sym),
        "condition": condition,
        "value": float(value),
        "created": datetime.now().isoformat(timespec="seconds"),
        "last_triggered": None,
    }
    alerts = load_alerts()
    alerts.append(alert)
    save_alerts(alerts)
    return alert


def remove_alert(alert_id):
    alerts = [a for a in load_alerts() if a["id"] != alert_id]
    save_alerts(alerts)
    return alerts


# ── evaluation ──

def _fires(alert, quote):
    """Return True if the alert condition is currently met."""
    if not quote:
        return False
    price, pct = quote["price"], quote["pct"]
    cond, value = alert["condition"], alert["value"]
    if cond == "above":
        return price >= value
    if cond == "below":
        return price <= value
    if cond == "move":
        return abs(pct) >= value
    return False


def check_alerts(quotes=None, today=None, persist=True):
    """Return the alerts that newly fired (once-per-day). Updates last_triggered."""
    today = today or date.today().isoformat()
    alerts = load_alerts()
    if quotes is None:
        yfs = [{"sym": a["sym"], "yf": a["yf"]} for a in alerts]
        quotes = portfolio.fetch_all_quotes(yfs) if yfs else {}
    fired = []
    for alert in alerts:
        quote = quotes.get(alert["sym"])
        if alert.get("last_triggered") == today:
            continue
        if _fires(alert, quote):
            alert["last_triggered"] = today
            fired.append({**alert, "quote": quote})
    if persist and fired:
        save_alerts(alerts)
    return fired


# ── presentation ──

def describe(alert):
    cond = alert["condition"]
    if cond == "move":
        return f"{alert['sym']} moves ±{alert['value']:g}%"
    return f"{alert['sym']} {cond} ${alert['value']:g}"


def list_text():
    alerts = load_alerts()
    if not alerts:
        return "No alerts set. Add one with `/alert <ticker> <above|below|move> <value>`."
    return "🔔 **Active alerts**\n" + "\n".join(
        f"• `{a['id']}` — {describe(a)}" for a in alerts
    )


def alert_embed(fired):
    lines = []
    for a in fired:
        q = a.get("quote") or {}
        price = portfolio._money(q.get("price"))
        pct = portfolio._pct(q.get("pct"))
        marker = portfolio._marker(q.get("pct"))
        lines.append(f"{marker} **{a['sym']}** {describe(a)} → now **{price}** (`{pct}`)")
    return embed(
        title="🔔 PRICE ALERT",
        description="\n".join(lines),
        color=0xE67E22,
        footer="Limitless · Founder OS · portfolio alerts",
        timestamp=True,
    )


def post_alerts(fired):
    if not fired:
        return None
    url = (load_json("webhooks.json") or {}).get("market_brief")
    if not url:
        return None
    # Phase 0 quiet-house rule: portfolio alerts remain visible in the market
    # lane but do not notify the phone. Olivia rolls them into the next digest.
    return post_webhook(url, content="price alert", embeds=[alert_embed(fired)])


if __name__ == "__main__":
    print(list_text())
