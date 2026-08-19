# Alfred Live Voice/Vision Deploy Runbook

## Snapshot

Before syncing files to the live bot folder, copy the current live versions of changed source files into a timestamped folder under `C:/Users/ninja/Gavs Brain/Gavs Brain/AGENTS/limitless_discord/_snapshots/`.

Do not copy `config.json`, `ids.json`, `webhooks.json`, `.env`, runtime state JSON, logs, audio, screenshots, or capture folders into Git.

Record the branch and commit before deployment:

```powershell
git status --short
git log --oneline -8
```

## Sync

Copy only tested source files from `C:/Users/ninja/OneDrive/Documents/CALL` to `C:/Users/ninja/Gavs Brain/Gavs Brain/AGENTS/limitless_discord`.

Do not copy config.json.
Do not copy ids.json.
Do not copy webhooks.json.
Do not copy runtime state JSON, logs, audio, screenshots, or capture folders.

## Dependencies

Install live dependencies into the live bot dependency target or documented Python environment. Verify `ffmpeg` is on PATH before voice playback testing.

Recommended install target for the current live folder:

```powershell
python -m pip install -r requirements.txt --target .deps --upgrade
```

## Smoke Test

1. Run `python -m pytest -q` in the mirrored repo.
2. Run `python -m py_compile alfred_security.py live_session.py voice_brain.py voice_live.py vision_eyes.py live_tracking.py alfred_bot.py`.
3. Start the bot in commands-only mode.
4. Verify `/watchtower`.
5. Verify `/join`, `/mute`, `/leave`, and `/killalfred` in the private guild.
6. Verify `/look` only on a harmless local screen.
7. Confirm session note, audit event, and HUD `discord_live` update.

## Rollback

Stop the live bot, restore files from the timestamped snapshot, remove newly added dependency files if they caused import/runtime issues, and restart the previous bot.

Keep the baseline Git commit `5145996` and the last passing feature commit as rollback references.
