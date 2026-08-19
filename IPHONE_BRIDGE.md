# Limitless Founder OS iPhone Bridge

This connects Alfred Discord reminders to phone notifications and Apple-side apps.

## Flow

1. Gav creates a reminder in Discord with `/reminder` or the Reminder button.
2. Alfred saves it locally in `Reminders.md`.
3. Alfred creates an `.ics` file when a due time exists.
4. Alfred sends the payload to n8n if `N8N_IPHONE_BRIDGE_WEBHOOK` is configured.
5. n8n pushes the alert to iPhone and optionally forwards it to an iOS Shortcut.
6. The iOS Shortcut creates the real Apple Reminder or Calendar event.

If the n8n webhook is not configured, Alfred queues payloads at:

`Private/Limitless Founder OS/iPhone Bridge/queue.jsonl`

## n8n Import

Import:

`AGENTS/limitless_discord/n8n_limitless_founder_iphone_bridge.json`

Webhook path:

`/webhook/limitless-founder-iphone`

Set this on the PC before starting Alfred:

`N8N_IPHONE_BRIDGE_WEBHOOK=https://YOUR_N8N_DOMAIN/webhook/limitless-founder-iphone`

## n8n Environment Variables

- `PUSHOVER_APP_TOKEN` - optional iPhone push provider.
- `PUSHOVER_USER_KEY` - optional iPhone push recipient.
- `IOS_SHORTCUT_WEBHOOK_URL` - optional Pushcut/Shortcut bridge endpoint.
- `DISCORD_FOUNDER_WEBHOOK_URL` - optional callback into a private Founder OS Discord channel.

## iOS Shortcut Contract

The Shortcut/Pushcut endpoint receives JSON:

```json
{
  "action": "add_reminder",
  "title": "Call ExampleGym",
  "notes": "Call ExampleGym",
  "due": "2026-06-13 09:30",
  "source": "limitless-discord",
  "priority": "high",
  "list": "Limitless",
  "calendar": "Limitless",
  "extra": {}
}
```

Suggested iOS Shortcut:

1. Receive JSON from Pushcut/webhook.
2. Get `title`, `notes`, and `due`.
3. Add New Reminder to list `Limitless`.
4. If `due` exists, set reminder due date.
5. If `calendar` exists and due exists, Add New Event to calendar `Limitless`.
6. Show notification: `Added to Limitless`.

## Security Rule

Do not expose arbitrary PC shell execution through Discord. Alfred can read the vault, save notes, create reminders, trigger approved local scripts, and queue n8n handoffs. Raw command execution should require a separate explicit approval layer.
