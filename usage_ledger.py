"""Local provider usage ledger, budget gauges, and red-line circuit breaker."""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from brand_store import AtomicJSONStore


def _state() -> dict[str, Any]:
    return {"schema_version": 1, "budgets": {}, "events": []}


def _parse_stamp(value: str | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


class UsageLedger:
    def __init__(self, state_dir: str | Path | None = None) -> None:
        self.state_dir = state_dir
        self.store = AtomicJSONStore("usage_ledger", _state, state_dir)

    def set_budget(self, provider: str, daily_usd: float) -> dict[str, Any]:
        provider = str(provider).strip().lower()
        if not provider or daily_usd <= 0:
            raise ValueError("provider and a positive daily budget are required")

        def mutate(state: dict[str, Any]) -> None:
            state.setdefault("budgets", {})[provider] = round(float(daily_usd), 6)

        return self.store.update(mutate)

    def record(
        self,
        *,
        provider: str,
        model: str,
        consumer: str,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cost_usd: float = 0.0,
        event_id: str | None = None,
        created_at: str | None = None,
        metadata: dict[str, Any] | None = None,
        enforce: bool = True,
    ) -> dict[str, Any]:
        provider = str(provider).strip().lower()
        if not provider or not str(model).strip() or not str(consumer).strip():
            raise ValueError("provider, model, and consumer are required")
        if min(input_tokens, output_tokens, cost_usd) < 0:
            raise ValueError("usage values cannot be negative")
        stamp = _parse_stamp(created_at).isoformat(timespec="seconds")
        event_id = event_id or f"use_{uuid.uuid4().hex[:18]}"
        event = {
            "id": str(event_id),
            "provider": provider,
            "model": str(model).strip(),
            "consumer": str(consumer).strip(),
            "input_tokens": int(input_tokens),
            "output_tokens": int(output_tokens),
            "cost_usd": round(float(cost_usd), 6),
            "created_at": stamp,
            "metadata": dict(metadata or {}),
        }
        result: dict[str, Any] = {}

        def mutate(state: dict[str, Any]) -> None:
            prior = next((row for row in state.setdefault("events", []) if row.get("id") == event_id), None)
            if prior:
                result.update({"applied": False, "event": prior})
                return
            state["events"].append(event)
            cutoff = datetime.now(timezone.utc) - timedelta(days=90)
            state["events"] = [
                row
                for row in state["events"]
                if _parse_stamp(row.get("created_at")) >= cutoff
            ]
            result.update({"applied": True, "event": event})

        self.store.update(mutate)
        result["gauge"] = self.provider_gauge(provider, _parse_stamp(stamp).date())
        if enforce and result["gauge"].get("status") == "red":
            result["circuit_breaker"] = self.enforce_limits()
        return result

    def provider_gauge(self, provider: str, on_date: date | None = None) -> dict[str, Any]:
        provider = str(provider).strip().lower()
        on_date = on_date or datetime.now(timezone.utc).date()
        state = self.store.load()
        spent = sum(
            float(row.get("cost_usd", 0))
            for row in state.get("events", [])
            if row.get("provider") == provider
            and _parse_stamp(row.get("created_at")).date() == on_date
        )
        budget = state.get("budgets", {}).get(provider)
        if not budget:
            return {
                "provider": provider,
                "date": on_date.isoformat(),
                "spent_usd": round(spent, 6),
                "budget_usd": None,
                "percent": None,
                "status": "unbounded",
            }
        percent = spent / float(budget) * 100
        status = "red" if percent >= 100 else "amber" if percent >= 75 else "green"
        return {
            "provider": provider,
            "date": on_date.isoformat(),
            "spent_usd": round(spent, 6),
            "budget_usd": float(budget),
            "percent": round(percent, 1),
            "status": status,
        }

    def rollup(self, days: int = 7, through: date | None = None) -> dict[str, Any]:
        if days < 1 or days > 90:
            raise ValueError("rollup days must be between 1 and 90")
        through = through or datetime.now(timezone.utc).date()
        start = through - timedelta(days=days - 1)
        state = self.store.load()
        providers = set(state.get("budgets", {}))
        daily: dict[str, dict[str, float]] = {
            (start + timedelta(days=offset)).isoformat(): defaultdict(float)
            for offset in range(days)
        }
        consumers: defaultdict[str, float] = defaultdict(float)
        tokens: defaultdict[str, int] = defaultdict(int)
        for row in state.get("events", []):
            stamp = _parse_stamp(row.get("created_at"))
            if not start <= stamp.date() <= through:
                continue
            provider = row.get("provider", "unknown")
            providers.add(provider)
            cost = float(row.get("cost_usd", 0))
            daily[stamp.date().isoformat()][provider] += cost
            consumers[row.get("consumer", "unknown")] += cost
            tokens[provider] += int(row.get("input_tokens", 0)) + int(row.get("output_tokens", 0))
        return {
            "days": [
                {"date": day, "providers": {k: round(v, 6) for k, v in values.items()}}
                for day, values in daily.items()
            ],
            "gauges": [self.provider_gauge(provider, through) for provider in sorted(providers)],
            "tokens_by_provider": dict(tokens),
            "top_consumers": [
                {"consumer": name, "cost_usd": round(cost, 6)}
                for name, cost in sorted(consumers.items(), key=lambda row: row[1], reverse=True)[:3]
            ],
        }

    def enforce_limits(self) -> dict[str, Any]:
        """Pause non-critical content loops if any configured gauge is red."""
        state = self.store.load()
        gauges = [self.provider_gauge(provider) for provider in state.get("budgets", {})]
        red = [gauge for gauge in gauges if gauge["status"] == "red"]
        if not red:
            return {"paused": False, "red_providers": []}
        from brand_engine import load_pause, set_pause

        existing = load_pause(self.state_dir)
        if not (existing.get("paused") and existing.get("scope") == "all"):
            set_pause(
                True,
                "Usage budget red: " + ", ".join(gauge["provider"] for gauge in red),
                "content",
                self.state_dir,
            )
        return {"paused": True, "red_providers": [gauge["provider"] for gauge in red]}
