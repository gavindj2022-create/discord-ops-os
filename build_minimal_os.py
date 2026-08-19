"""Reversible live migration to the five-lane Limitless Discord OS.

Dry run:
    python build_minimal_os.py

Apply:
    python build_minimal_os.py --apply

Verify:
    python build_minimal_os.py --check

Restore:
    python build_minimal_os.py --restore backups/minimal_os_<timestamp>.json

No channel is deleted.  The builder derives its plan from live Discord, reuses
five history-bearing survivor channels, archives only allowlisted founder
surfaces, preserves team/client/plumbing channels, and snapshots every touched
Discord record plus local routing state before mutation.
"""

from __future__ import annotations

import argparse
import json
import re
import time
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any

from discord_lib import api, load_json, save_json
from minimal_os_routes import CANONICAL_CHANNELS, WEBHOOK_ROUTES


HERE = Path(__file__).parent
VAULT_ROOT = HERE.parent.parent
PUBLIC_BACKUP_DIR = HERE / "backups"
SECRET_BACKUP_DIR = (
    VAULT_ROOT / "passwords and keys" / "_secrets" / "limitless_discord_backups"
)

OS_CATEGORY_NAME = "⚡ limitless os"
ARCHIVE_CATEGORY_NAMES = {"🗄 archive", "archive"}

SURVIVORS = {
    "command": {
        "source_key": "founder-command",
        "name": "command",
        "topic": "Think, chat, command, approve, and receive Alfred job results. Images or build:/forge: start the Forge.",
    },
    "daily": {
        "source_key": "personal-brief",
        "name": "daily",
        "topic": "Silent chronological operating feed: briefs, launchpad, project/outbound summaries, health, mail, and EOD review.",
    },
    "money": {
        "source_key": "money",
        "name": "money",
        "topic": "Markets, watchlist, trade signals and logs, finance records, P&L, month close, and net worth.",
    },
    "capture": {
        "source_key": "ideas-inbox",
        "name": "capture",
        "topic": "Mobile inbox for notes, leads, client context, and ideas. Prefix idea: to plan or build:/forge: to start intake.",
    },
    "alerts": {
        "source_key": "maintenance-emergency",
        "name": "alerts",
        "topic": "High-signal only: agent down, watchdog, urgent mail, maintenance emergencies, and budget circuit breakers.",
    },
}

PRESERVED_CATEGORY_KEYS = {"dev_team", "sales_team", "course"}
PRESERVED_CHANNEL_KEYS = {
    "clients",
    "project-feed",
    "outbound",
    "logs",
    "private-logs",
    "olivia-signals",
}
PLUMBING_CHANNEL_KEYS = {"logs", "private-logs", "olivia-signals"}

PREFERRED_WEBHOOK_KEYS = {
    "command": None,
    "daily": "personal_brief",
    "money": None,
    "capture": None,
    "alerts": "maint_emergency",
}


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Build or restore the reversible five-lane Limitless Discord OS."
    )
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--apply", action="store_true", help="Apply the live migration.")
    action.add_argument(
        "--restore",
        nargs="?",
        const="latest",
        metavar="MANIFEST",
        help="Restore from a manifest. Omit the path to use the latest manifest.",
    )
    action.add_argument("--check", action="store_true", help="Verify the live minimal OS.")
    return parser.parse_args(argv)


def _atomic_write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{time.time_ns()}.tmp")
    try:
        temp.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def _by_id(rows):
    return {str(row["id"]): row for row in rows if row.get("id")}


def _category_id(ids_data, live_by_id, key, fallback_names=()):
    configured = str((ids_data.get("categories") or {}).get(key) or "")
    if configured and configured in live_by_id and live_by_id[configured].get("type") == 4:
        return configured
    wanted = set(fallback_names)
    for row in live_by_id.values():
        if row.get("type") == 4 and row.get("name") in wanted:
            return str(row["id"])
    return ""


def resolve_guild_id(config, ids_data):
    guild_id = str(config.get("guild_id") or ids_data.get("guild") or "")
    if guild_id:
        return guild_id
    guilds = api("GET", "/users/@me/guilds") or []
    if not guilds:
        raise SystemExit("The bot is not in a Discord server.")
    return str(guilds[0]["id"])


def _channel_id(ids_data, key):
    return str((ids_data.get("channels") or {}).get(key) or "")


def _before(row):
    return {
        "id": str(row["id"]),
        "type": row.get("type"),
        "name": row.get("name"),
        "parent_id": str(row.get("parent_id") or ""),
        "position": row.get("position"),
        "topic": row.get("topic"),
        "permission_overwrites": deepcopy(row.get("permission_overwrites") or []),
        "nsfw": bool(row.get("nsfw", False)),
        "rate_limit_per_user": int(row.get("rate_limit_per_user") or 0),
    }


def build_plan(ids_data, live_rows):
    """Build a deterministic allowlisted plan from current live Discord state."""
    live_by_id = _by_id(live_rows)
    text_rows = [row for row in live_rows if row.get("type") == 0]
    category_rows = [row for row in live_rows if row.get("type") == 4]

    archive_id = _category_id(
        ids_data,
        live_by_id,
        "archive",
        fallback_names=ARCHIVE_CATEGORY_NAMES,
    )
    if not archive_id:
        raise RuntimeError("No live archive category was found.")

    os_category_id = _category_id(
        ids_data,
        live_by_id,
        "minimal_os",
        fallback_names={OS_CATEGORY_NAME},
    ) or _category_id(ids_data, live_by_id, "alfred_command")
    if not os_category_id:
        raise RuntimeError("No reusable Alfred command category was found.")

    system_category_id = _category_id(ids_data, live_by_id, "system")
    if not system_category_id:
        raise RuntimeError("No system category was found for hidden plumbing.")

    survivor_ids = {}
    for lane, spec in SURVIVORS.items():
        candidate = _channel_id(ids_data, lane) or _channel_id(ids_data, spec["source_key"])
        row = live_by_id.get(candidate)
        if not row or row.get("type") != 0:
            raise RuntimeError(
                f"Missing survivor for {lane}: ids.json key {spec['source_key']!r}"
            )
        survivor_ids[lane] = str(row["id"])
    if len(set(survivor_ids.values())) != len(SURVIVORS):
        raise RuntimeError("Each canonical lane must resolve to a different Discord channel.")

    preserved_category_ids = {
        str((ids_data.get("categories") or {}).get(key) or "")
        for key in PRESERVED_CATEGORY_KEYS
    } - {""}
    preserved_channel_ids = {
        _channel_id(ids_data, key) for key in PRESERVED_CHANNEL_KEYS
    } - {""}

    actions = []
    category = live_by_id[os_category_id]
    if category.get("name") != OS_CATEGORY_NAME or category.get("position") != 0:
        actions.append({
            "kind": "category",
            "reason": "reuse the Alfred command shell as the single founder OS category",
            "before": _before(category),
            "after": {"name": OS_CATEGORY_NAME, "position": 0},
        })

    for position, lane in enumerate(CANONICAL_CHANNELS):
        row = live_by_id[survivor_ids[lane]]
        spec = SURVIVORS[lane]
        after = {
            "name": spec["name"],
            "parent_id": os_category_id,
            "position": position,
            "topic": spec["topic"][:1024],
        }
        if any(str(row.get(key) or "") != str(value or "") for key, value in after.items()):
            actions.append({
                "kind": "survivor",
                "lane": lane,
                "reason": f"make #{lane} a canonical working lane",
                "before": _before(row),
                "after": after,
            })

    olivia_signal_id = _channel_id(ids_data, "olivia-signals")
    if olivia_signal_id and olivia_signal_id in live_by_id:
        row = live_by_id[olivia_signal_id]
        if str(row.get("parent_id") or "") != system_category_id:
            actions.append({
                "kind": "plumbing",
                "reason": "keep iPhone telemetry out of the founder-facing category without changing its ID or webhook",
                "before": _before(row),
                "after": {"parent_id": system_category_id},
            })

    for row in text_rows:
        channel_id = str(row["id"])
        parent_id = str(row.get("parent_id") or "")
        if channel_id in survivor_ids.values():
            continue
        if channel_id in preserved_channel_ids:
            continue
        if parent_id in preserved_category_ids:
            continue
        if parent_id == archive_id:
            continue
        actions.append({
            "kind": "archive",
            "reason": "founder surface collapsed into the five canonical lanes",
            "before": _before(row),
            "after": {"parent_id": archive_id},
        })

    touched_ids = [item["before"]["id"] for item in actions]
    if len(touched_ids) != len(set(touched_ids)):
        raise RuntimeError("Migration plan attempted to touch one Discord object twice.")
    illegally_touched = {
        item["before"]["id"]
        for item in actions
        if item["kind"] != "plumbing"
    } & preserved_channel_ids
    if illegally_touched:
        raise RuntimeError("Migration plan attempted to touch a preserved channel.")
    if any(
        item["before"].get("parent_id") in preserved_category_ids
        for item in actions
        if item["kind"] != "category"
    ):
        raise RuntimeError("Migration plan attempted to touch a preserved team category.")

    archive = live_by_id[archive_id]
    return {
        "schema_version": 1,
        "guild_id": str(ids_data.get("guild") or ""),
        "os_category_id": os_category_id,
        "archive_category_id": archive_id,
        "system_category_id": system_category_id,
        "survivors": survivor_ids,
        "preserved_category_ids": sorted(preserved_category_ids),
        "preserved_channel_ids": sorted(preserved_channel_ids),
        "archive_before": _before(archive),
        "actions": actions,
    }


def print_plan(plan):
    print("Limitless Minimal OS dry run")
    print(f"  canonical lanes: {', '.join(CANONICAL_CHANNELS)}")
    print(f"  planned Discord changes: {len(plan['actions'])}")
    for item in plan["actions"]:
        before = item["before"]
        after = item["after"]
        if item["kind"] == "category":
            print(f"  category {before['name']} -> {after['name']}")
        elif item["kind"] == "survivor":
            print(
                f"  survivor #{before['name']} -> #{after['name']} "
                f"(lane={item['lane']})"
            )
        elif item["kind"] == "plumbing":
            print(f"  plumbing #{before['name']} -> system")
        else:
            print(f"  archive #{before['name']}")
    print(
        f"  preserved channels: {len(plan['preserved_channel_ids'])}; "
        f"preserved team categories: {len(plan['preserved_category_ids'])}"
    )


def _webhook_id(url):
    match = re.search(r"/api/webhooks/(\d+)/", str(url or ""))
    return match.group(1) if match else ""


def ensure_lane_webhook(lane, channel_id, current_hooks):
    """Return (url, created_webhook_id_or_empty) for one canonical lane."""
    rows = api("GET", f"/channels/{channel_id}/webhooks") or []
    by_id = {str(row.get("id")): row for row in rows}
    preferred_key = PREFERRED_WEBHOOK_KEYS.get(lane)
    preferred_url = current_hooks.get(preferred_key) if preferred_key else None
    preferred_id = _webhook_id(preferred_url)
    if preferred_id and preferred_id in by_id:
        return preferred_url, ""

    wanted_name = f"Limitless OS · {lane}"
    existing = next(
        (
            row for row in rows
            if row.get("name") == wanted_name and row.get("token")
        ),
        None,
    )
    created = ""
    if not existing:
        existing = api(
            "POST",
            f"/channels/{channel_id}/webhooks",
            json={"name": wanted_name},
        )
        created = str(existing["id"])
    url = (
        f"https://discord.com/api/webhooks/{existing['id']}/{existing['token']}"
    )
    return url, created


def create_backup(plan, ids_data, hooks, dashboard_state):
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    PUBLIC_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    SECRET_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    public_path = PUBLIC_BACKUP_DIR / f"minimal_os_{stamp}.json"
    secret_path = SECRET_BACKUP_DIR / f"minimal_os_{stamp}.json"
    secret = {
        "schema_version": 1,
        "ids_json": ids_data,
        "webhooks_json": hooks,
        "dashboard_state_json": dashboard_state,
    }
    _atomic_write(secret_path, secret)
    manifest = {
        **plan,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "secret_backup_path": str(secret_path),
        "created_webhook_ids": [],
        "status": "prepared",
    }
    _atomic_write(public_path, manifest)
    return public_path, manifest


def apply_plan(plan, manifest_path, manifest, ids_data, hooks):
    try:
        for item in plan["actions"]:
            payload = dict(item["after"])
            api("PATCH", f"/channels/{item['before']['id']}", json=payload)
            print(f"  applied {item['kind']}: {item['before']['name']}")
            time.sleep(0.15)

        lane_hooks = {}
        for lane in CANONICAL_CHANNELS:
            url, created_id = ensure_lane_webhook(
                lane,
                plan["survivors"][lane],
                hooks,
            )
            lane_hooks[lane] = url
            if created_id:
                manifest["created_webhook_ids"].append(created_id)
                _atomic_write(manifest_path, manifest)
            print(f"  webhook ready: {lane}")

        updated_hooks = deepcopy(hooks)
        updated_hooks.update(lane_hooks)
        for legacy_key, lane in WEBHOOK_ROUTES.items():
            updated_hooks[legacy_key] = lane_hooks[lane]

        updated_ids = deepcopy(ids_data)
        updated_ids.setdefault("channels", {}).update(plan["survivors"])
        updated_ids.setdefault("categories", {})["minimal_os"] = plan["os_category_id"]
        updated_ids["minimal_os"] = {
            "enabled": True,
            "schema_version": 1,
            "activated_at": datetime.now().isoformat(timespec="seconds"),
            "manifest_path": str(manifest_path),
            "survivors": deepcopy(plan["survivors"]),
        }

        save_json("webhooks.json", updated_hooks)
        save_json("dashboard_state.json", {})
        save_json("ids.json", updated_ids)
        manifest["status"] = "applied"
        manifest["applied_at"] = datetime.now().isoformat(timespec="seconds")
        _atomic_write(manifest_path, manifest)
        print(f"\nApplied. Restore manifest: {manifest_path}")
    except Exception:
        manifest["status"] = "apply_failed"
        manifest["failed_at"] = datetime.now().isoformat(timespec="seconds")
        _atomic_write(manifest_path, manifest)
        print(f"\nApply failed. Restore with: python build_minimal_os.py --restore \"{manifest_path}\"")
        raise


def _restore_payload(before):
    payload = {
        "name": before["name"],
        "position": before["position"],
        "permission_overwrites": before["permission_overwrites"],
    }
    if before.get("parent_id"):
        payload["parent_id"] = before["parent_id"]
    if before.get("topic") is not None:
        payload["topic"] = before["topic"]
    if before.get("type") == 0 and "nsfw" in before:
        payload["nsfw"] = before["nsfw"]
    if before.get("type") == 0 and "rate_limit_per_user" in before:
        payload["rate_limit_per_user"] = before["rate_limit_per_user"]
    return payload


def latest_manifest():
    manifests = sorted(PUBLIC_BACKUP_DIR.glob("minimal_os_*.json"))
    if not manifests:
        raise SystemExit("No minimal OS restore manifests were found.")
    return manifests[-1]


def restore(manifest_arg):
    manifest_path = latest_manifest() if manifest_arg == "latest" else Path(manifest_arg)
    if not manifest_path.is_absolute():
        manifest_path = (HERE / manifest_path).resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    secret_path = Path(manifest["secret_backup_path"])
    secret = json.loads(secret_path.read_text(encoding="utf-8"))

    for item in reversed(manifest.get("actions", [])):
        before = item["before"]
        api("PATCH", f"/channels/{before['id']}", json=_restore_payload(before))
        print(f"  restored {before['name']}")
        time.sleep(0.15)

    for webhook_id in manifest.get("created_webhook_ids", []):
        try:
            api("DELETE", f"/webhooks/{webhook_id}")
            print(f"  removed migration webhook {webhook_id}")
        except RuntimeError as exc:
            print(f"  webhook cleanup skipped: {exc}")

    save_json("ids.json", secret["ids_json"])
    save_json("webhooks.json", secret["webhooks_json"])
    save_json("dashboard_state.json", secret["dashboard_state_json"])
    manifest["status"] = "restored"
    manifest["restored_at"] = datetime.now().isoformat(timespec="seconds")
    _atomic_write(manifest_path, manifest)
    print(f"\nRestore complete: {manifest_path}")


def check_live(ids_data, hooks, live_rows):
    live_by_id = _by_id(live_rows)
    state = ids_data.get("minimal_os") or {}
    errors = []
    if not state.get("enabled"):
        errors.append("ids.json minimal_os flag is not enabled")

    os_category_id = str((ids_data.get("categories") or {}).get("minimal_os") or "")
    os_category = live_by_id.get(os_category_id)
    if not os_category or os_category.get("name") != OS_CATEGORY_NAME:
        errors.append("minimal OS category is missing or misnamed")

    for lane in CANONICAL_CHANNELS:
        channel_id = _channel_id(ids_data, lane)
        row = live_by_id.get(channel_id)
        if not row:
            errors.append(f"#{lane} is missing")
            continue
        if row.get("name") != lane:
            errors.append(f"#{lane} has live name {row.get('name')!r}")
        if str(row.get("parent_id") or "") != os_category_id:
            errors.append(f"#{lane} is outside the minimal OS category")
        url = hooks.get(lane)
        webhook_id = _webhook_id(url)
        if not webhook_id:
            errors.append(f"#{lane} has no canonical webhook")
            continue
        try:
            webhook = api("GET", f"/webhooks/{webhook_id}")
        except RuntimeError as exc:
            errors.append(f"#{lane} webhook lookup failed: {exc}")
            continue
        if str(webhook.get("channel_id") or "") != channel_id:
            errors.append(f"#{lane} webhook points at the wrong channel")

    for legacy_key, lane in WEBHOOK_ROUTES.items():
        if hooks.get(legacy_key) != hooks.get(lane):
            errors.append(f"webhook alias {legacy_key} does not point to #{lane}")

    if errors:
        print("CHECK FAILED")
        for error in errors:
            print(f"  - {error}")
        raise SystemExit(1)
    print("CHECK OK: five canonical lanes, category placement, and webhook aliases verified.")


def main(argv=None):
    args = parse_args(argv)
    if args.restore:
        restore(args.restore)
        return

    config = load_json("config.json")
    ids_data = load_json("ids.json")
    hooks = load_json("webhooks.json")
    guild_id = resolve_guild_id(config, ids_data)
    live_rows = api("GET", f"/guilds/{guild_id}/channels") or []

    if args.check:
        check_live(ids_data, hooks, live_rows)
        return

    plan = build_plan(ids_data, live_rows)
    plan["guild_id"] = guild_id
    print_plan(plan)
    if not args.apply:
        print("\nDry run only. Use --apply after reviewing this exact live plan.")
        return

    dashboard_state = load_json("dashboard_state.json")
    manifest_path, manifest = create_backup(
        plan,
        ids_data,
        hooks,
        dashboard_state,
    )
    print(f"\nBackup manifest written: {manifest_path}")
    print(f"Secret routing backup written outside the project tree: {manifest['secret_backup_path']}")
    apply_plan(plan, manifest_path, manifest, ids_data, hooks)


if __name__ == "__main__":
    main()
