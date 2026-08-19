"""Plain-English definitions for the Market Brief.

Short "why it matters" lines so Gav can read the brief and actually understand it
— macro especially. Rendered as a compact glossary field at the bottom of each page.
Keep each line one sentence; the embed field cap is 1024 chars.
"""

# label → one-line plain-English meaning
MACRO = {
    "Fed Funds Rate": "The interest rate the Fed sets — the price of money. Higher = tighter, pressures stocks/crypto; lower = stimulative.",
    "GDP Growth": "How fast the economy grew last quarter (annualized). Rising & positive = healthy; two negative quarters = recession.",
    "GDPNow": "Atlanta Fed's live estimate of THIS quarter's GDP before official data — an early read on the economy.",
    "Inflation (CPI)": "How fast prices rose vs a year ago. Hot/rising inflation keeps the Fed's rates high; ~2% is the target.",
    "Unemployment": "Share of people who want work but can't find it. Low = strong economy; rising fast = recession warning.",
    "M2 Money Supply": "Total money in the system. Growing = more liquidity (usually good for risk assets); shrinking = tighter.",
}

INDICATORS = {
    "Fear & Greed": "CNN's 0–100 mood gauge. Low = fear (often a buy zone), high = greed (caution). A contrarian tool.",
    "VIX": "The market's fear gauge — expected S&P swings over 30 days. <15 calm, 20–30 nervous, >30 panic.",
    "Yield Curve (10Y-2Y)": "Long minus short bond rates. Negative (inverted) has preceded most recessions; re-steepening can mean one's near.",
    "DXY Dollar": "US dollar strength vs other currencies. A strong dollar pressures commodities, crypto, and foreign profits.",
    "Gold": "Safe-haven metal — rises on fear, inflation, or rate-cut bets.",
    "Oil (WTI)": "Growth + geopolitics gauge. Spikes can re-ignite inflation.",
    "Copper": "'Dr. Copper' — industrial demand barometer; rising = global growth.",
    "Breadth (RSP vs SPY)": "Is the rally broad or just a few mega-caps? Narrow leadership = fragile market.",
}

BUBBLE = {
    "Froth Score": "Composite of valuation + concentration + momentum + sentiment. High = late-cycle / bubble risk.",
    "Buffett Indicator": "Total stock-market value ÷ GDP. >120% rich, >200% historically frothy. Warren Buffett's favorite gauge.",
    "Concentration": "How much the index leans on a handful of mega-caps. High = fragile if those few stumble.",
    "Semis Heat": "How far semiconductors (the AI leaders) sit above their 200-day average. Very extended = overheated.",
    "Hyperscaler Momentum": "Recent trend of the big AI spenders (MSFT/GOOGL/AMZN/META) — the capex driving the AI trade.",
}

CARRY = {
    "USD/JPY": "Yen exchange rate. The carry trade borrows cheap yen to buy risk; a SHARP drop (yen strengthening) means the trade is unwinding — risk-off worldwide.",
    "Nikkei 225": "Japan's main stock index — the first thing to crack in a carry unwind (it fell ~12% in a day in Aug-2024).",
    "10Y JGB Yield": "Japan's 10-year govt bond yield. Rising JGB yields pull Japanese money home, draining funding from global risk assets.",
    "Carry Spread": "US 10Y minus Japan 10Y. A wide spread pays you to hold the carry; when it compresses, the trade stops working and unwinds.",
    "Carry Stress": "Composite 0–100 read of yen strength + Nikkei weakness + spread compression. 🔴 = unwind risk building.",
}

DEBATE = {
    "Tilt": "Net of every bull vs bear signal, −100 (crash) to +100 (boom). It's a weight-of-evidence read, not a prediction.",
    "Carry unwind": "Japan's rate path forcing yen-funded trades to close — the fastest-acting crash trigger (see the Japan page).",
    "Froth": "Valuation/concentration/semis heat — how stretched the AI trade is (see Bubble page).",
    "Breadth": "Whether the rally is broad or just a few mega-caps. Narrow = fragile.",
    "Credit stress": "High-yield bonds underperforming investment-grade = spreads widening = early risk-off warning.",
    "Liquidity": "M2 money supply growth — rising liquidity fuels risk assets; draining liquidity starves them.",
    "Swing factor": "The single strongest signal right now — what's actually moving the tape today.",
}

SETUPS = {
    "Mean reversion (15m)": "When SPY/QQQ stretch 2+ standard deviations from their 20-bar average AND short-term RSI is washed out, price usually snaps back to the average — that snap is the trade.",
    "Momentum breakout (1h)": "When Bitcoin closes outside its last-24-hour range on heavy volume, momentum tends to continue in that direction.",
    "Trend following (daily)": "Gold/oil trades ride the direction of the 20/50-day average cross, but only when ADX says the trend is strong enough to trust.",
    "z-score": "How many standard deviations price sits from its recent average. ±2 = unusually stretched.",
    "ADX": "Trend-strength meter (0–100). Below ~20 = chop (ignore trend signals); above = real trend.",
    "Hard 1% stop": "Every trade exits at 1% against entry. Non-negotiable — it caps any single loss at ~1% of the account.",
    "Vol-adjusted size": "Position size shrinks when the market is wilder than normal and grows (capped) when it's calm, so every trade risks about the same dollars.",
}

VOLATILITY = (
    "Volatility = how violently a name swings. VIX is the market's; per-stock is annualized "
    "from the last ~month of moves. Higher = bigger risk both ways (size positions smaller)."
)

# relationship legend for the Portfolio Tree
TREE_LEGEND = "🏭 supplier · 🤝 customer/buyer · ⚔️ competitor · 🧩 same-theme · 📊 ETF proxy · 🏢 same parent"


def glossary(defs_dict, keys=None, header=None):
    """Build a compact glossary string from a defs dict (optionally a subset)."""
    keys = keys or list(defs_dict.keys())
    lines = [f"**{k}** — {defs_dict[k]}" for k in keys if k in defs_dict]
    body = "\n".join(lines)
    return f"{header}\n{body}" if header else body


def glossary_field(defs_dict, keys=None, name="ℹ️ Plain English"):
    return {"name": name, "value": glossary(defs_dict, keys)[:1024], "inline": False}
