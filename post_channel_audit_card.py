"""Post the current channel-audit proposal without mentioning anyone."""

import channel_audit
from discord_lib import api, load_json
from minimal_os_routes import resolve_channel_key


def main() -> int:
    data = channel_audit.latest()
    if not data or data.get("status") != "proposed":
        print("NO_PENDING_AUDIT")
        return 0
    if data.get("proposal_message_id"):
        print("ALREADY_POSTED", data["id"])
        return 0
    ids_data = load_json("ids.json")
    destination = resolve_channel_key("olivia", ids_data)
    channel_id = str((ids_data.get("channels") or {}).get(destination) or "")
    if not channel_id:
        raise SystemExit(f"ids.json has no {destination} channel")
    audit_id = data["id"]
    payload = {
        "embeds": [channel_audit.proposal_embed(data)],
        "components": [{
            "type": 1,
            "components": [
                {"type": 2, "style": 3, "label": "Approve reversible archive",
                 "custom_id": f"audit:approve:{audit_id}"},
                {"type": 2, "style": 2, "label": "Keep channels",
                 "custom_id": f"audit:dismiss:{audit_id}"},
            ],
        }],
        "allowed_mentions": {"parse": []},
    }
    message = api("POST", f"/channels/{channel_id}/messages", json=payload)
    channel_audit.mark_proposal_posted(message["id"])
    print("POSTED", audit_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
