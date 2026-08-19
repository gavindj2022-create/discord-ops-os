"""Declarative structure for the Limitless Discord server.

This module is intentionally side-effect free so tests and migration scripts can
share the same channel, permission, and command definitions.
"""

from copy import deepcopy


# Discord permission bits.
ADMIN = 1 << 3
VIEW = 1 << 10
SEND = 1 << 11
MANAGE_MESSAGES = 1 << 13
CREATE_PUB_THREADS = 1 << 35
CREATE_PRIV_THREADS = 1 << 36
SEND_IN_THREADS = 1 << 38

FOUNDER_CATEGORY_NAME = "- founder os -"
FOUNDER_CATEGORY_KEY = "founder_os"

FOUNDER_ALLOW = (
    VIEW
    | SEND
    | CREATE_PUB_THREADS
    | CREATE_PRIV_THREADS
    | SEND_IN_THREADS
)
BOT_ALLOW = FOUNDER_ALLOW | MANAGE_MESSAGES
EVERYONE_DENY = FOUNDER_ALLOW

FOUNDER_CHANNELS = [
    {
        "name": "founder-command",
        "topic": "Founder-only command room for Alfred, decisions, and private ops.",
        "visibility": "founder",
        "mode": "chat",
        "webhook_key": None,
    },
    {
        "name": "alpha-chat",
        "topic": "Founder-only phone-to-PC Alfred chat for vault questions, local OS handoffs, and approved actions.",
        "visibility": "founder",
        "mode": "chat",
        "webhook_key": None,
    },
    {
        "name": "personal-brief",
        "topic": "Founder-only daily brief from Work OS, Olivia, reminders, and projects.",
        "visibility": "founder",
        "mode": "feed",
        "webhook_key": "personal_brief",
    },
    {
        "name": "market-brief",
        "topic": "Founder-only trading, stocks, crypto, ES futures, and watchlist intelligence.",
        "visibility": "founder",
        "mode": "feed",
        "webhook_key": "market_brief",
    },
    {
        "name": "watchlist",
        "topic": "Founder-only stock, crypto, and market watchlist notes.",
        "visibility": "founder",
        "mode": "chat",
        "webhook_key": None,
    },
    {
        "name": "trade-log",
        "topic": "Founder-only trade entries, setups, risk notes, and post-trade review.",
        "visibility": "founder",
        "mode": "chat",
        "webhook_key": None,
    },
    {
        "name": "money",
        "topic": "Founder-only revenue, expenses, profit, runway, and opportunity tracking.",
        "visibility": "founder",
        "mode": "chat",
        "webhook_key": None,
    },
    {
        "name": "health",
        "topic": "Founder-only gym, nutrition, recovery, weight, and conditioning logs.",
        "visibility": "founder",
        "mode": "chat",
        "webhook_key": None,
    },
    {
        "name": "ai-training",
        "topic": "Founder-only AI mastery, learning reps, token/cost tracking, and leverage notes.",
        "visibility": "founder",
        "mode": "chat",
        "webhook_key": None,
    },
    {
        "name": "daily-notes",
        "topic": "Founder-only daily capture, decisions, lessons, and end-of-day notes.",
        "visibility": "founder",
        "mode": "chat",
        "webhook_key": None,
    },
    {
        "name": "ideas-inbox",
        "topic": "Founder-only raw ideas, sparks, offer thoughts, and build candidates.",
        "visibility": "founder",
        "mode": "chat",
        "webhook_key": None,
    },
    {
        "name": "private-logs",
        "topic": "Founder-only private automation, vault, and Alfred system events.",
        "visibility": "founder",
        "mode": "feed",
        "webhook_key": "private_logs",
    },
]

MEDIA_CATEGORY_NAME = "- media studio -"
MEDIA_CATEGORY_KEY = "media_studio"

# Founder-only faceless-content engine: daily research → approve → generate.
MEDIA_CHANNELS = [
    {
        "name": "media-brief",
        "topic": "Founder-only daily faceless-content production brief: niche pick, hooks, script, scene prompts, thumbnail.",
        "visibility": "founder",
        "mode": "feed",
        "webhook_key": "media_brief",
    },
    {
        "name": "video-queue",
        "topic": "Founder-only Higgsfield generation queue: approved jobs, live status, and finished video drops.",
        "visibility": "founder",
        "mode": "feed",
        "webhook_key": "video_queue",
    },
    {
        "name": "content-pipeline",
        "topic": "Founder-only content kanban: idea → scripted → generating → ready → published (live board).",
        "visibility": "founder",
        "mode": "feed",
        "webhook_key": "content_pipeline",
    },
    {
        "name": "published",
        "topic": "Founder-only published videos: live YouTube/TikTok/Instagram links and performance stats.",
        "visibility": "founder",
        "mode": "feed",
        "webhook_key": "published",
    },
    {
        "name": "media-ideas",
        "topic": "Founder-only raw content ideas, hooks, and faceless-channel candidates.",
        "visibility": "founder",
        "mode": "chat",
        "webhook_key": None,
    },
]

AIRBNB_CATEGORY_NAME = "🎥 higgsfield airbnb"
AIRBNB_CATEGORY_KEY = "higgsfield_airbnb"

# Single founder-only channel that runs the ENTIRE Higgsfield Airbnb operation:
# dashboard + house picker + shot-list approval + live credit counter + finished
# films + credit ledger all flow through this one channel (kept deliberately
# consolidated — one channel, not five). All posts use the one "airbnb" webhook;
# button cards are posted by the bot to AIRBNB_CHANNEL by name.
AIRBNB_CHANNEL_NAME = "🎥-airbnb-studio"
AIRBNB_WEBHOOK_KEY = "airbnb"

AIRBNB_CHANNELS = [
    {
        "name": AIRBNB_CHANNEL_NAME,
        "topic": "Founder-only Higgsfield Airbnb studio: pick a house → approve shot list + credit estimate → live render → finished tour + reel. /airbnb",
        "visibility": "founder",
        "mode": "feed",
        "webhook_key": AIRBNB_WEBHOOK_KEY,
    },
]

# Channels from the earlier 5-channel layout, removed during consolidation.
AIRBNB_OBSOLETE_CHANNELS = [
    "🏠-house-select", "🎬-shot-room", "📊-render-room",
    "🎞️-finished-films", "💳-credit-ledger",
]
AIRBNB_OBSOLETE_WEBHOOK_KEYS = [
    "airbnb_house_select", "airbnb_shot_room", "airbnb_render",
    "airbnb_finished", "airbnb_ledger",
]

FINANCE_CATEGORY_NAME = "💰 finance"
FINANCE_CATEGORY_KEY = "finance"

# Founder-only books layer: ingestion log, statements, month-end close, net worth.
FINANCE_CHANNELS = [
    {
        "name": "books-inbox",
        "topic": "Founder-only finance ingestion log: dropped exports, parsed rows, and uncategorized flags. Drop CSV/PDF in Finance/_inbox/<entity>/.",
        "visibility": "founder",
        "mode": "feed",
        "webhook_key": "books_inbox",
    },
    {
        "name": "statements",
        "topic": "Founder-only P&L and cash-flow statements across agency, STR, trading, and personal. /pnl /cashflow",
        "visibility": "founder",
        "mode": "feed",
        "webhook_key": "statements",
    },
    {
        "name": "month-close",
        "topic": "Founder-only month-end close checklist: ingest → categorize → statements → review → lock. /close",
        "visibility": "founder",
        "mode": "feed",
        "webhook_key": "month_close",
    },
    {
        "name": "net-worth",
        "topic": "Founder-only four-venture net-worth roll-up: trading value + agency cash + personal cash + STR income. /networth",
        "visibility": "founder",
        "mode": "feed",
        "webhook_key": "net_worth",
    },
]

# ── 🛠️ backbone — the 24/7 Life Organizer (Alfred Backbone) ──
BACKBONE_CATEGORY_NAME = "🛠️ backbone"
BACKBONE_CATEGORY_KEY = "backbone"

# Founder-only organizer layer: morning resume + schedule, routine approvals,
# emergencies (fleet-down / risky ops), and the organize action log.
BACKBONE_CHANNELS = [
    {
        "name": "daily-launchpad",
        "topic": "Founder-only morning launchpad: where you left off (Claude + Codex), today's time-blocks, and what's due. /launchpad /schedule-day",
        "visibility": "founder",
        "mode": "feed",
        "webhook_key": "launchpad",
    },
    {
        "name": "maintenance-queue",
        "topic": "Founder-only routine organize approvals: archive clutter, tidy stale notes. Tap ✅/❌ — runs on your PC. /queue /undo",
        "visibility": "founder",
        "mode": "feed",
        "webhook_key": "maint_queue",
    },
    {
        "name": "maintenance-emergency",
        "topic": "Founder-only emergencies: an agent went down or a risky action needs you. Buttons here act on your computer. ",
        "visibility": "founder",
        "mode": "feed",
        "webhook_key": "maint_emergency",
    },
    {
        "name": "organize-log",
        "topic": "Founder-only log of every organize action the Backbone took (auto + approved), with what can be undone. /undo",
        "visibility": "founder",
        "mode": "feed",
        "webhook_key": "organize_log",
    },
]


# ── 📧 mail — Icarus inbox auto-labeler (Gmail → Gav's folders) ──
MAIL_CATEGORY_NAME = "📧 mail"
MAIL_CATEGORY_KEY = "mail"

# Founder-only mail intelligence layer: what got auto-sorted, what's urgent, and
# a running log. Fed by ICARUS (30-min loop) via the mail_* webhooks; the bot
# posts tap-to-relabel cards into #mail-urgent.
MAIL_CHANNELS = [
    {
        "name": "inbox-digest",
        "topic": "Founder-only inbox digest: how many emails were auto-sorted into each folder, and the highlights. Fed by Icarus. /mailbox /mailcheck",
        "visibility": "founder",
        "mode": "feed",
        "webhook_key": "mail_digest",
    },
    {
        "name": "mail-urgent",
        "topic": "Founder-only urgent / action-required emails with tap-to-relabel + open buttons. Icarus flags these 🔴. /relabel",
        "visibility": "founder",
        "mode": "feed",
        "webhook_key": "mail_urgent",
    },
    {
        "name": "mail-log",
        "topic": "Founder-only per-run log of the Icarus labeler: counts, misses, and errors.",
        "visibility": "founder",
        "mode": "feed",
        "webhook_key": "mail_log",
    },
]


OPERATING_HUB_CATEGORIES = [
    {"key": "start", "name": "🚀 start here", "visibility": "public", "aliases": ["─ start ─"]},
    {
        "key": "alfred_command",
        "name": "🧠 alfred command",
        "visibility": "founder",
        "aliases": ["─ command center ─"],
    },
    {"key": "capture", "name": "📥 capture", "visibility": "founder", "aliases": ["─ projects ─"]},
    {"key": "work", "name": "💼 work", "visibility": "founder", "aliases": ["─ pipeline ─"]},
    {
        "key": "money_markets",
        "name": "📈 money + markets",
        "visibility": "founder",
        "aliases": [FOUNDER_CATEGORY_NAME],
    },
    {"key": "personal_os", "name": "🧬 personal os", "visibility": "founder", "aliases": []},
    {
        "key": "media_studio",
        "name": "🎬 media studio",
        "visibility": "founder",
        "aliases": [MEDIA_CATEGORY_NAME],
    },
    {
        "key": AIRBNB_CATEGORY_KEY,
        "name": AIRBNB_CATEGORY_NAME,
        "visibility": "founder",
        "aliases": [],
    },
    {"key": "system", "name": "⚙️ system", "visibility": "founder", "aliases": ["─ system ─"]},
    {"key": "archive", "name": "🗄 archive", "visibility": "archive", "aliases": ["─ team ─"]},
]

OPERATING_HUB_CHANNELS = [
    {
        "key": "welcome",
        "display_name": "👋-welcome",
        "category_key": "start",
        "topic": "Start here: how the Limitless Alfred/Olivia OS works.",
        "visibility": "public",
        "create_if_missing": False,
        "guide": {
            "title": "👋 Limitless OS Start",
            "body": "The map for the Discord OS: command, capture, work, markets, personal OS, media, system, and archive.",
        },
    },
    {
        "key": "announcements",
        "display_name": "📣-announcements",
        "category_key": "start",
        "topic": "High-signal announcements and operating changes.",
        "visibility": "public",
        "create_if_missing": False,
        "guide": {
            "title": "📣 Announcements",
            "body": "Use this for big changes only: launches, major workflow updates, and system-wide notices.",
        },
    },
    {
        "key": "alfred",
        "display_name": "🤖-alfred",
        "category_key": "alfred_command",
        "topic": "Primary Alfred chat: ask, plan, summarize, route, and save useful output.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "🤖 Alfred Control",
            "body": "Ask Alfred here. Use it as the front door for vault questions, operating decisions, build tasks, and summaries.",
        },
    },
    {
        "key": "founder-command",
        "display_name": "🧭-founder-command",
        "category_key": "alfred_command",
        "topic": "Founder command room for decisions, private ops, and approved actions.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "🧭 Founder Command",
            "body": "Use this for decisions, tradeoffs, sensitive ops, task routing, and final calls.",
        },
    },
    {
        "key": "alpha-chat",
        "display_name": "📱-alpha-chat",
        "category_key": "alfred_command",
        "topic": "Phone-to-PC Alfred chat for fast captures and local handoffs.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "📱 Alpha Chat",
            "body": "Use this for iPhone, Apple Watch, and quick mobile-to-desktop Alfred handoffs.",
        },
    },
    {
        "key": "olivia",
        "display_name": "🎙️-olivia",
        "category_key": "alfred_command",
        "topic": "Olivia command lane for voice automations, reminders, and assistant handoffs.",
        "visibility": "founder",
        "create_if_missing": True,
        "guide": {
            "title": "🎙️ Olivia",
            "body": "Use this as the visible Olivia lane: voice automation ideas, reminder handoffs, Siri/n8n bridge notes, and assistant status.",
        },
    },
    {
        "key": "the-council",
        "display_name": "⚖️-the-council",
        "category_key": "alfred_command",
        "topic": "The Council: your head agents (Alfred, OLIVIA, ICARUS, STEVE, BELLA) with full two-way control. /council",
        "visibility": "founder",
        "create_if_missing": True,
        "guide": {
            "title": "⚖️ The Council",
            "body": "Your head agents in one room. Run /council for the live roster, then tap a seat to start/stop it or fire its jobs (ICARUS inbox check, STEVE pipeline, BELLA status). Sub-agents are tools the heads command.",
        },
    },
    {
        "key": "dashboard",
        "display_name": "📊-dashboard",
        "category_key": "alfred_command",
        "topic": "Live operating dashboard: active projects, system state, and priorities.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "📊 Dashboard",
            "body": "Keep this as the high-level status board for active projects, system health, and current priorities.",
        },
    },
    {
        "key": "personal-brief",
        "display_name": "☀️-personal-brief",
        "category_key": "alfred_command",
        "topic": "Founder daily brief from Work OS, Olivia, reminders, and projects.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "☀️ Personal Brief",
            "body": "Morning operating brief: priorities, reminders, active work, and what needs attention.",
        },
    },
    {
        "key": "leads",
        "display_name": "🧲-leads",
        "category_key": "capture",
        "topic": "Lead capture and inbound opportunities.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "🧲 Leads",
            "body": "New leads, form submissions, referrals, and potential deal intake land here.",
        },
    },
    {
        "key": "ideas-inbox",
        "display_name": "💡-ideas-inbox",
        "category_key": "capture",
        "topic": "Raw ideas, sparks, offer thoughts, and build candidates.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "💡 Ideas Inbox",
            "body": "Drop raw ideas here. Alfred can later sort them into offers, projects, content, or experiments.",
        },
    },
    {
        "key": "daily-notes",
        "display_name": "📝-daily-notes",
        "category_key": "capture",
        "topic": "Daily capture, decisions, lessons, and end-of-day notes.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "📝 Daily Notes",
            "body": "Use this for daily logs, lessons, decisions, and anything Alfred should remember from the day.",
        },
    },
    {
        "key": "clients",
        "display_name": "👥-clients",
        "category_key": "work",
        "topic": "Client pipeline and active client threads.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "👥 Clients",
            "body": "Use one thread per client. Keep next action, owner, status, blockers, and links clear.",
        },
    },
    {
        "key": "project-feed",
        "display_name": "🛠️-project-feed",
        "category_key": "work",
        "topic": "Automated project status changes and build updates.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "🛠️ Project Feed",
            "body": "Automated project changes, build status, and cross-project updates belong here.",
        },
    },
    {
        "key": "outbound",
        "display_name": "📨-outbound",
        "category_key": "work",
        "topic": "Outbound campaigns, follow-ups, replies, and pipeline activity.",
        "visibility": "founder",
        "create_if_missing": False,
        "webhook_key": "outbound",
        "guide": {
            "title": "📨 Outbound",
            "body": "Cold email, follow-up, prospecting, replies, and sales campaign notes.",
        },
    },
    {
        "key": "forms",
        "display_name": "🧾-forms",
        "category_key": "work",
        "topic": "Limitless Forms product, backend status, and form workflow notes.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "🧾 Forms",
            "body": "Limitless Forms build notes, bugs, release checks, and backend/form workflow status.",
        },
    },
    {
        "key": "websites",
        "display_name": "🌐-websites",
        "category_key": "work",
        "topic": "Client websites, landing pages, and web delivery notes.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "🌐 Websites",
            "body": "Client websites, landing pages, redesigns, launch tasks, and performance notes.",
        },
    },
    {
        "key": "resources",
        "display_name": "📚-resources",
        "category_key": "work",
        "topic": "Useful links, SOPs, tools, and operating references.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "📚 Resources",
            "body": "Store links, SOPs, tool references, operating docs, and repeatable playbooks here.",
        },
    },
    {
        "key": "market-brief",
        "display_name": "📈-market-brief",
        "category_key": "money_markets",
        "topic": "Trading, stocks, crypto, ES futures, and watchlist intelligence.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "📈 Market Brief",
            "body": "Automated market context, portfolio signals, IPO watch, and news-to-watchlist summaries.",
        },
    },
    {
        "key": "watchlist",
        "display_name": "👀-watchlist",
        "category_key": "money_markets",
        "topic": "Stock, crypto, and market watchlist notes.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "👀 Watchlist",
            "body": "Track tickers, price levels, alerts, theses, catalysts, and names to review later.",
        },
    },
    {
        "key": "trade-log",
        "display_name": "📓-trade-log",
        "category_key": "money_markets",
        "topic": "Trade entries, setups, risk notes, and post-trade review.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "📓 Trade Log",
            "body": "Log setups, thesis, risk, entry, exit, emotion, and review notes.",
        },
    },
    {
        "key": "money",
        "display_name": "💵-money",
        "category_key": "money_markets",
        "topic": "Revenue, expenses, profit, runway, and opportunity tracking.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "💵 Money",
            "body": "Track revenue, expenses, offers, opportunities, runway thoughts, and financial decisions.",
        },
    },
    {
        "key": "health",
        "display_name": "🏋️-health",
        "category_key": "personal_os",
        "topic": "Gym, nutrition, recovery, weight, conditioning, and health logs.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "🏋️ Health",
            "body": "Log energy, sleep, workouts, nutrition, stress, recovery, and body metrics.",
        },
    },
    {
        "key": "ai-training",
        "display_name": "🎓-ai-training",
        "category_key": "personal_os",
        "topic": "AI mastery, learning reps, token/cost tracking, and leverage notes.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "🎓 AI Training",
            "body": "Capture AI workflows, prompt lessons, model notes, cost insights, and leverage ideas.",
        },
    },
    {
        "key": "media-brief",
        "display_name": "🎯-media-brief",
        "category_key": "media_studio",
        "topic": "Daily faceless-content production brief: niche, hooks, script, scenes, thumbnail.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "🎯 Media Brief",
            "body": "Daily content brief with niche, hook, script, scene prompts, thumbnail, and approval path.",
        },
    },
    {
        "key": "video-queue",
        "display_name": "🎞️-video-queue",
        "category_key": "media_studio",
        "topic": "Video generation queue: approved jobs, live status, and finished drops.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "🎞️ Video Queue",
            "body": "Approved video jobs, generation state, finished drops, and retry notes.",
        },
    },
    {
        "key": "content-pipeline",
        "display_name": "🧪-content-pipeline",
        "category_key": "media_studio",
        "topic": "Content kanban: idea to scripted to generating to ready to published.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "🧪 Content Pipeline",
            "body": "Live content board for idea, scripted, generating, ready, and published stages.",
        },
    },
    {
        "key": "published",
        "display_name": "🚀-published",
        "category_key": "media_studio",
        "topic": "Published videos, live links, and performance stats.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "🚀 Published",
            "body": "Drop live links here with platform, topic, date, and performance notes.",
        },
    },
    {
        "key": "media-ideas",
        "display_name": "🎬-media-ideas",
        "category_key": "media_studio",
        "topic": "Raw content ideas, hooks, and faceless-channel candidates.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "🎬 Media Ideas",
            "body": "Raw hooks, niche ideas, reference videos, angles, and channel candidates.",
        },
    },
    {
        "key": "logs",
        "display_name": "📡-logs",
        "category_key": "system",
        "topic": "Automation and system events.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "📡 Logs",
            "body": "Automation events, bot status, workflow changes, and system-level notifications.",
        },
    },
    {
        "key": "private-logs",
        "display_name": "🔐-private-logs",
        "category_key": "system",
        "topic": "Private automation, vault, Alfred, and Olivia system events.",
        "visibility": "founder",
        "create_if_missing": False,
        "guide": {
            "title": "🔐 Private Logs",
            "body": "Sensitive automation, vault, Alfred, Olivia, and founder-only system events.",
        },
    },
    {
        "key": "daily-brief",
        "display_name": "🗄-daily-brief",
        "category_key": "archive",
        "topic": "Archived duplicate daily brief lane. Use ☀️-personal-brief instead.",
        "visibility": "archive",
        "create_if_missing": False,
        "guide": {
            "title": "🗄 Archived: Daily Brief",
            "body": "This older public brief lane is archived. Use ☀️-personal-brief for the operating brief.",
        },
    },
    {
        "key": "general",
        "display_name": "🗄-general",
        "category_key": "archive",
        "topic": "Archived low-signal general chat.",
        "visibility": "archive",
        "create_if_missing": False,
        "guide": {
            "title": "🗄 Archived: General",
            "body": "General chat is archived to keep the OS focused. Use 🤖-alfred or 🧭-founder-command instead.",
        },
    },
    {
        "key": "wins",
        "display_name": "🗄-wins",
        "category_key": "archive",
        "topic": "Archived wins lane. Capture wins in daily notes or announcements.",
        "visibility": "archive",
        "create_if_missing": False,
        "guide": {
            "title": "🗄 Archived: Wins",
            "body": "Wins are archived here. Use 📝-daily-notes for personal wins or 📣-announcements for big ones.",
        },
    },
    {
        "key": "ideas",
        "display_name": "🗄-ideas",
        "category_key": "archive",
        "topic": "Archived duplicate idea lane. Use 💡-ideas-inbox instead.",
        "visibility": "archive",
        "create_if_missing": False,
        "guide": {
            "title": "🗄 Archived: Ideas",
            "body": "This duplicate idea room is archived. Use 💡-ideas-inbox for raw capture.",
        },
    },
]

APPLICATION_COMMANDS = [
    {"name": "missiondeck", "description": "Post the 🎛️ Mission Deck: one-tap AI missions.", "scope": "founder"},
    {"name": "dispatch", "description": "Send a prompt to any AI provider as a background job.", "scope": "founder"},
    {"name": "jobs", "description": "Show running + recent AI jobs.", "scope": "founder"},
    {"name": "capture", "description": "Quick-capture a note to your phone-notes inbox.", "scope": "founder"},
    {"name": "findrepo", "description": "Find + safety-vet GitHub repos for a topic, with a visual card.", "scope": "founder"},
    {"name": "repowatch", "description": "Add or remove a standing RepoFinder watchlist topic.", "scope": "founder"},
    {"name": "repolib", "description": "Show your recently vetted repos + the vault library path.", "scope": "founder"},
    {"name": "brief", "description": "Show the founder personal brief.", "scope": "founder"},
    {"name": "status", "description": "Show project and Work OS status.", "scope": "founder"},
    {"name": "market", "description": "Show trading and market notes.", "scope": "founder"},
    {"name": "news", "description": "Show the founder signal brief from world/news feeds.", "scope": "founder"},
    {"name": "marketbrief", "description": "Post the full interactive pro market brief (6 paged tabs).", "scope": "founder"},
    {"name": "tree", "description": "Portfolio Tree: holdings branched into related tickers + news.", "scope": "founder"},
    {"name": "indicators", "description": "Pro indicators: fear/greed, VIX, yield curve, DXY, commodities, breadth.", "scope": "founder"},
    {"name": "macro", "description": "Macro dashboard: GDP, GDPNow, CPI, unemployment, Fed funds, M2.", "scope": "founder"},
    {"name": "bubble", "description": "AI bubble watch: Buffett indicator, concentration, semis heat, froth score.", "scope": "founder"},
    {"name": "geo", "description": "Geopolitics: conflicts, nuclear, sanctions, energy + World Monitor map.", "scope": "founder"},
    {"name": "council", "description": "Open The Council — head agents with full two-way control.", "scope": "founder"},
    {"name": "agent", "description": "Open one head agent's control panel.", "scope": "founder"},
    {"name": "ask", "description": "Ask Alfred inside the Founder OS.", "scope": "founder"},
    {"name": "vault", "description": "Ask Alfred a private vault question.", "scope": "founder"},
    {"name": "reminder", "description": "Add a founder reminder to the vault.", "scope": "founder"},
    {"name": "note", "description": "Save a private note into the Founder OS vault area.", "scope": "founder"},
    {"name": "idea", "description": "Capture an idea into the Founder OS idea inbox.", "scope": "founder"},
    {"name": "trade", "description": "Log a trade or setup into the Founder OS trade journal.", "scope": "founder"},
    {"name": "money", "description": "Log revenue, expenses, or financial opportunities.", "scope": "founder"},
    {"name": "health", "description": "Open a health check-in flow.", "scope": "founder"},
    {"name": "done", "description": "Mark a task, project, or reminder complete.", "scope": "founder"},
    {"name": "dump", "description": "Parse a natural founder data dump into logs and chart state.", "scope": "founder"},
    {"name": "chart", "description": "Show a compact Founder OS chart summary.", "scope": "founder"},
    {"name": "signals", "description": "Show linked news, stock, and IPO signals.", "scope": "founder"},
    {"name": "ipo", "description": "Show the private IPO monitor watchlist.", "scope": "founder"},
    {"name": "clients", "description": "Show StudioBee, Example Client, and SDR/STR pipeline cards.", "scope": "founder"},
    {"name": "buttons", "description": "Explain Alfred's interactive buttons.", "scope": "founder"},
    {"name": "schedule", "description": "Show the Founder OS automation schedule.", "scope": "founder"},
    {"name": "media", "description": "Show the content pipeline board.", "scope": "founder"},
    {"name": "script", "description": "Generate a faceless-content production brief now.", "scope": "founder"},
    {"name": "generate", "description": "Queue a brief for Higgsfield video generation.", "scope": "founder"},
    {"name": "publish", "description": "Mark a video published with its live link.", "scope": "founder"},
    {"name": "media-stats", "description": "Show published-video performance stats.", "scope": "founder"},
    {"name": "alert", "description": "Set or list portfolio price/percent alerts.", "scope": "founder"},
    {"name": "airbnb", "description": "Plan a cinematic Higgsfield walkthrough for an STR Airbnb house.", "scope": "founder"},
    {"name": "airbnb-credits", "description": "Show the Higgsfield Airbnb credit ledger and balance.", "scope": "founder"},
    {"name": "airbnb-dashboard", "description": "Post the Higgsfield Airbnb operations dashboard.", "scope": "founder"},
    {"name": "outbound", "description": "Show the outbound engine dashboard.", "scope": "founder"},
    {"name": "outbound-status", "description": "Show outbound agent-team heartbeats.", "scope": "founder"},
    {"name": "outbound-kill", "description": "Pause, resume, or toggle the WF1 sender staging flag.", "scope": "founder"},
    {"name": "reply", "description": "List WF2 replies awaiting human review.", "scope": "founder"},
    {"name": "outbound-help", "description": "Post/pin the outbound control legend and live links.", "scope": "founder"},
    {"name": "outbound-troubleshoot", "description": "Run outbound config and staging diagnostics.", "scope": "founder"},
    {"name": "launchpad", "description": "Post the morning launchpad: where you left off + today's plan.", "scope": "founder"},
    {"name": "organize-now", "description": "Run a Backbone organize pass now and post any approval cards.", "scope": "founder"},
    {"name": "queue", "description": "Show pending Backbone approval actions.", "scope": "founder"},
    {"name": "undo", "description": "Undo the last Backbone organize action(s).", "scope": "founder"},
    {"name": "schedule-day", "description": "Rebuild today's time-blocked schedule from your recent work.", "scope": "founder"},
    {"name": "organizer-status", "description": "Show Backbone organizer status: findings, queue, last pass.", "scope": "founder"},
    {"name": "fleet", "description": "Show the agent fleet status and surface any crashes.", "scope": "founder"},
    # 📞 sales team — Steve's sales brain (sales_commands.py), usable by @Sales Team
    {"name": "precall", "description": "Your 60-second pre-dial pack: checklist, opener, flow, objections.", "scope": "sales"},
    {"name": "logcall", "description": "Log a sales call outcome into Steve's tracker.", "scope": "sales"},
    {"name": "scorecard", "description": "Show the sales scorecard / leaderboard.", "scope": "sales"},
    {"name": "coach", "description": "Steve coaches you: paste what the prospect said.", "scope": "sales"},
    {"name": "bookdemo", "description": "Log a booked demo and get the booking link to send.", "scope": "sales"},
    {"name": "demoroom", "description": "Generate a minimalist call and setup room for a prospect.", "scope": "sales"},
    {"name": "leads", "description": "Get the newest ranked call sheets.", "scope": "sales"},
    {"name": "playbook", "description": "Get the sales playbook for a niche.", "scope": "sales"},
]


def founder_only_overwrites(guild_id, founder_role_id, bot_role_id=None):
    """Return category/channel overwrites that hide content from non-founders."""
    overwrites = [
        {"id": str(guild_id), "type": 0, "deny": str(EVERYONE_DENY)},
        {"id": str(founder_role_id), "type": 0, "allow": str(FOUNDER_ALLOW)},
    ]
    if bot_role_id:
        overwrites.append({"id": str(bot_role_id), "type": 0, "allow": str(BOT_ALLOW)})
    return overwrites


# ---------------------------------------------------------------------------
# Team hub — role-gated Dev Team / Sales Team areas (hidden from @everyone,
# visible to Founder + the matching team role). Built by build_team_section.py.

TEAM_ROLES = {
    "dev": {"name": "Dev Team", "color": 0x5865F2},
    "sales": {"name": "Sales Team", "color": 0x57F287},
}

TEAM_MEMBER_ALLOW = FOUNDER_ALLOW  # same bits: view, send, threads
TEAM_READONLY_ALLOW = VIEW
TEAM_READONLY_DENY = SEND | CREATE_PUB_THREADS | CREATE_PRIV_THREADS | SEND_IN_THREADS

DEV_CATEGORY_NAME = "💻 dev team"
DEV_CATEGORY_KEY = "dev_team"
DEV_CHANNELS = [
    {
        "name": "dev-onboarding",
        "topic": "Start here, new dev. Pinned: first-week checklist + the Dev Handbook. Read-only.",
        "team": "dev", "mode": "readonly", "webhook_key": None,
    },
    {
        "name": "dev-handbook",
        "topic": "The Dev Handbook, module by module — the whole Limitless AI system, basics to expert. Read-only.",
        "team": "dev", "mode": "readonly", "webhook_key": None,
    },
    {
        "name": "dev-standup",
        "topic": "Daily check-in: what you shipped, what you're on, what's blocking you.",
        "team": "dev", "mode": "chat", "webhook_key": None,
    },
    {
        "name": "dev-work",
        "topic": "Active dev work: tasks, branches, reviews, deploy notes.",
        "team": "dev", "mode": "chat", "webhook_key": None,
    },
    {
        "name": "dev-help",
        "topic": "Stuck? Ask here. Alfred and Gav both watch this channel.",
        "team": "dev", "mode": "chat", "webhook_key": None,
    },
]

SALES_CATEGORY_NAME = "📞 sales team"
SALES_CATEGORY_KEY = "sales_team"
SALES_CHANNELS = [
    {
        "name": "sales-onboarding",
        "topic": "Start here, new closer. Pinned: first-week checklist + the Sales Handbook. Read-only.",
        "team": "sales", "mode": "readonly", "webhook_key": None,
    },
    {
        "name": "sales-handbook",
        "topic": "The Sales Handbook: every offer, pricing, scripts, objections, and the pilot-to-paid playbook. Read-only.",
        "team": "sales", "mode": "readonly", "webhook_key": None,
    },
    {
        "name": "sales-pipeline",
        "topic": "Live pipeline: who you're talking to, what stage, what's next.",
        "team": "sales", "mode": "chat", "webhook_key": None,
    },
    {
        "name": "sales-wins",
        "topic": "Closed deals and good calls. Brag here.",
        "team": "sales", "mode": "chat", "webhook_key": None,
    },
    {
        "name": "sales-help",
        "topic": "Pricing questions, objection help, deal strategy. Alfred and Gav both watch this channel.",
        "team": "sales", "mode": "chat", "webhook_key": None,
    },
    {
        "name": "sales",
        "topic": "Sales HQ: /logcall · /scorecard · /coach · /bookdemo. Steve posts the Monday scorecard here.",
        "team": "sales", "mode": "chat", "webhook_key": None,
    },
    {
        "name": "sales-leads",
        "topic": "Fresh ranked call sheets from Steve's lead machine. /leads pulls the newest.",
        "team": "sales", "mode": "chat", "webhook_key": None,
    },
]


def team_overwrites(guild_id, founder_role_id, team_role_id, bot_role_id=None,
                    read_only=False):
    """Overwrites for a team channel: hidden from @everyone, full access for
    Founder (+Bot), and view(+send unless read_only) for the team role."""
    team_entry = {"id": str(team_role_id), "type": 0,
                  "allow": str(TEAM_READONLY_ALLOW if read_only else TEAM_MEMBER_ALLOW)}
    if read_only:
        team_entry["deny"] = str(TEAM_READONLY_DENY)
    overwrites = [
        {"id": str(guild_id), "type": 0, "deny": str(EVERYONE_DENY)},
        {"id": str(founder_role_id), "type": 0, "allow": str(FOUNDER_ALLOW)},
        team_entry,
    ]
    if bot_role_id:
        overwrites.append({"id": str(bot_role_id), "type": 0, "allow": str(BOT_ALLOW)})
    return overwrites


def command_scopes():
    """Map of slash-command name -> access scope ('founder', 'dev', 'sales',
    'team', 'public'). Unknown commands should be treated as founder-only."""
    return {cmd["name"]: cmd.get("scope", "founder") for cmd in APPLICATION_COMMANDS}


# ---------------------------------------------------------------------------
# Course hub — public-facing community for limitless-course quiz takers.
# Role granted via the invite link on course completion. Built by
# build_course_section.py.

COURSE_ROLE = {"name": "Course Member", "color": 0xC297FF}

COURSE_CATEGORY_NAME = "🎓 course"
COURSE_CATEGORY_KEY = "course"
COURSE_CHANNELS = [
    {
        "name": "course-community",
        "topic": "Course members: share wins, builds, and questions from your AI setup course.",
        "mode": "chat",
        "webhook_key": None,
    },
    {
        "name": "course-help",
        "topic": "Stuck on a module? Ask here. Limitless watches this channel.",
        "mode": "chat",
        "webhook_key": None,
    },
]


def channel_specs_by_name():
    return {channel["name"]: dict(channel) for channel in FOUNDER_CHANNELS}


def operating_hub_category_specs_by_key():
    return {category["key"]: dict(category) for category in OPERATING_HUB_CATEGORIES}


def operating_hub_channel_specs_by_key():
    return {channel["key"]: dict(channel) for channel in OPERATING_HUB_CHANNELS}


def merge_ids(existing, updates):
    """Deep-merge ids.json-style dictionaries without mutating the input."""
    merged = deepcopy(existing or {})
    for key, value in (updates or {}).items():
        if isinstance(value, dict):
            merged.setdefault(key, {})
            merged[key].update(value)
        else:
            merged[key] = value
    return merged


def guard_wipe(wipe_server):
    if not wipe_server:
        raise SystemExit(
            "Refusing to wipe channels without --wipe-server. "
            "Use build_personal_section.py --apply for safe migrations."
        )
