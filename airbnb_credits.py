"""Higgsfield credit tracking for the Airbnb studio.

Two jobs:

  1. ESTIMATE (before approval, no spend) — multiply the planned clip count by
     the cached per-clip cost so the approval card can show "this will cost ~N
     credits, you have M, you'll have ~M-N left" and warn/block if it can't fit.

  2. LEDGER (during/after render) — the worker snapshots the live balance from
     the Higgsfield MCP `show_plans_and_credits` tool before and after each job
     (and `transactions` as the source of truth), and we record the true spend
     per video so #credit-ledger shows real history.

The per-clip cost and live balance both come from the Higgsfield MCP, which only
the worker session can reach. So this module *stores* values that the worker
pushes in (set_clip_cost / snapshot / record_spend) and falls back to a
conservative default for estimates until the first real refresh.

State: airbnb_credits.json
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from discord_lib import embed, load_json, post_webhook, save_json

CREDITS_FILE = "airbnb_credits.json"

# Conservative fallback for a single image-to-video clip until the worker
# refreshes it from Higgsfield `presets_show` / `models_explore`. Image-to-video
# pricing varies by model/length, so estimates also carry a ±range.
DEFAULT_CLIP_COST = 10.0
ESTIMATE_SPREAD = 0.25  # ±25% band around the point estimate

GOLD = 0xC9A46B  # STR brand gold
RED = 0xD72638


# ── state ──

def _state():
    return load_json(CREDITS_FILE) or {}


def _save(state):
    save_json(CREDITS_FILE, state)


def cached_clip_cost():
    """Per-clip credit cost (last value the worker pushed, else the default)."""
    return float(_state().get("clip_cost", DEFAULT_CLIP_COST))


def set_clip_cost(value):
    """Worker pushes the live per-clip cost read from the Higgsfield MCP."""
    state = _state()
    state["clip_cost"] = float(value)
    state["clip_cost_updated"] = datetime.now().isoformat(timespec="seconds")
    _save(state)
    return state["clip_cost"]


def balance_value():
    """Last known Higgsfield credit balance (None until first snapshot)."""
    bal = _state().get("balance")
    return float(bal["credits"]) if bal and bal.get("credits") is not None else None


def snapshot(credits, plan=None):
    """Record the live balance read from `show_plans_and_credits`."""
    state = _state()
    state["balance"] = {
        "credits": float(credits),
        "plan": plan,
        "at": datetime.now().isoformat(timespec="seconds"),
    }
    _save(state)
    return state["balance"]


# ── estimate ──

def estimate(clip_count, clip_cost=None):
    """Return an estimate dict for a job of `clip_count` clips."""
    cost = float(clip_cost if clip_cost is not None else cached_clip_cost())
    total = clip_count * cost
    return {
        "clips": clip_count,
        "per_clip": round(cost, 1),
        "total": round(total, 1),
        "low": round(total * (1 - ESTIMATE_SPREAD), 1),
        "high": round(total * (1 + ESTIMATE_SPREAD), 1),
    }


def affordable(est, balance=None):
    """True if the *high* end of the estimate fits the known balance.

    Unknown balance → True (don't block when we've never snapshotted yet).
    """
    bal = balance if balance is not None else balance_value()
    if bal is None:
        return True
    return est["high"] <= bal


def estimate_line(est, balance=None):
    """One-line human summary for the approval card."""
    bal = balance if balance is not None else balance_value()
    projected = f" · ~{round(bal - est['total'], 1)} left" if bal is not None else ""
    bal_txt = f" · balance {round(bal, 1)}" if bal is not None else " · balance unknown"
    warn = "" if affordable(est, bal) else "  ⚠️ may exceed balance"
    return (f"~{est['total']} credits ({est['low']}–{est['high']}) "
            f"for {est['clips']} clips @ {est['per_clip']}{bal_txt}{projected}{warn}")


# ── ledger ──

def record_spend(job_id, house, clip_count, estimated, before, after):
    """Append a real spend entry (before/after balances from the MCP)."""
    spent = None
    if before is not None and after is not None:
        spent = round(float(before) - float(after), 1)
    state = _state()
    entry = {
        "job_id": job_id,
        "house": house,
        "clips": clip_count,
        "estimated": estimated,
        "before": before,
        "after": after,
        "spent": spent,
        "at": datetime.now().isoformat(timespec="seconds"),
    }
    state.setdefault("ledger", []).append(entry)
    if after is not None:
        state["balance"] = {"credits": float(after), "plan": _state().get("balance", {}).get("plan"),
                            "at": entry["at"]}
    _save(state)
    return entry


def ledger():
    return _state().get("ledger", [])


# ── embeds / posting ──

def ledger_embed(limit=10):
    entries = ledger()[-limit:][::-1]
    bal = balance_value()
    lines = []
    for e in entries:
        spent = f"{e['spent']}" if e.get("spent") is not None else "?"
        est = e.get("estimated", "?")
        lines.append(f"`{e['at'][5:16]}` **{e['house']}** · spent **{spent}** "
                     f"(est {est}) · `{e['job_id']}`")
    desc = "\n".join(lines) or "No videos rendered yet."
    bal_txt = f"**{round(bal, 1)} credits**" if bal is not None else "unknown (run a render to snapshot)"
    return embed(
        title="💳 Higgsfield Credit Ledger",
        description=desc,
        fields=[{"name": "Current balance", "value": bal_txt, "inline": False},
                {"name": "Per-clip cost", "value": f"{cached_clip_cost()} credits (cached)", "inline": False}],
        color=GOLD,
        footer="Limitless · Higgsfield Airbnb · credits",
        timestamp=True,
    )


def post_ledger():
    url = (load_json("webhooks.json") or {}).get("airbnb")
    if not url:
        return None
    return post_webhook(url, embeds=[ledger_embed()])


def low_balance_warning():
    """Post a warning to #credit-ledger if the balance can't cover ~2 clips."""
    bal = balance_value()
    if bal is None or bal >= cached_clip_cost() * 2:
        return None
    url = (load_json("webhooks.json") or {}).get("airbnb")
    if not url:
        return None
    return post_webhook(url, embeds=[embed(
        title="⚠️ Higgsfield credits low",
        description=f"Balance is **{round(bal, 1)} credits** — top up before the next render.",
        color=RED,
        footer="Limitless · Higgsfield Airbnb · credits",
    )])


def main(argv=None):
    parser = argparse.ArgumentParser(description="Higgsfield Airbnb credit tracker.")
    parser.add_argument("--ledger", action="store_true", help="Print the spend ledger.")
    parser.add_argument("--estimate", type=int, metavar="CLIPS", help="Estimate cost for N clips.")
    parser.add_argument("--set-cost", type=float, metavar="CREDITS", help="Set the cached per-clip cost.")
    parser.add_argument("--snapshot", type=float, metavar="CREDITS", help="Record current balance.")
    args = parser.parse_args(argv)

    if args.set_cost is not None:
        print(f"clip cost set to {set_clip_cost(args.set_cost)}")
        return
    if args.snapshot is not None:
        print(f"balance snapshot: {snapshot(args.snapshot)}")
        return
    if args.estimate is not None:
        print(estimate_line(estimate(args.estimate)))
        return

    bal = balance_value()
    print(f"Balance: {bal if bal is not None else 'unknown'}   "
          f"clip cost: {cached_clip_cost()}")
    for e in ledger()[-10:]:
        print(f"  {e['at']}  {e['house']:<10} spent={e.get('spent')}  est={e.get('estimated')}")


if __name__ == "__main__":
    main()
