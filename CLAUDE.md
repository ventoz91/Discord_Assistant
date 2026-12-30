# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Running the Bot

```bash
source .venv/bin/activate
python main.py
```

## Environment Configuration

All configuration lives in **`.env`** at the project root. All values are read at call time (not module load), so changes take effect on the next request without restarting — with one exception: `OPENAI_API_KEY` is bound into an OpenAI client on first use (both the explicit `client` in `AIfunc/responses.py` and the SDK's own lazily-cached default client behind `chatbotfunc/utils.py`'s `async_chat_completion`), so rotating it requires a restart. **In Docker** (the live deployment), `.env` reaches the container via `env_file` only when the container is *created* — any `.env` change needs `docker compose up -d` (not `docker compose restart`, which keeps the old values).

**Core**
- `DISCORD_TOKEN` — Discord bot token
- `OPENAI_API_KEY` — OpenAI API key
- `MODEL_CHAT` — OpenAI model for chat completions (e.g. `gpt-6-sol`). `/model` in Discord can override it at runtime (`data/model_settings.json`, read via `chatbotfunc/model_settings.get_chat_model()`); background jobs keep their own `*_MODEL` settings and don't follow a switch.
- `IMAGE_MODEL` — image model for generate/transform (default: `gpt-image-2.5-flare`), also overridable via `/model`. Models OpenAI has shut down (`_RETIRED_MODELS`) are ignored here.
- `USAGE_RETENTION_DAYS` — days of per-feature token/cost history kept in `data/usage.json` for `/usage` (default: 90).
- `REASONING_EFFORT` — `reasoning_effort` applied to every chat call by `async_chat_completion` unless the caller passes its own (default: `none`). GPT-6 models default to medium reasoning, which Chat Completions rejects alongside function tools and whose hidden tokens would eat the small `max_completion_tokens` caps. `off` omits the param (for non-reasoning models like `gpt-4o`). All chat calls — including the simulator and Satisfactory announcer — go through this wrapper.
- `CHANNEL_IDS` — Comma-separated Discord channel IDs the bot listens to
- `BOT_OWNER_IDS` — Comma-separated Discord user IDs allowed to ask the bot to restart itself in chat (the `restart_bot` AI tool)
- `MAX_TOKENS` — Max completion tokens for responses (default: 500)
- `TEMPERATURE` — Response creativity, 0.0–2.0 (default: 1.5)
- `IMAGE_SIZE` — Default image dimensions for generation: `1024x1024` / `1536x1024` / `1024x1536` / `auto` (default: `1024x1024`). Overridable via `/model`; a single request can still pick a shape (`/generate aspect:`, `!generate --landscape`, or the AI tool's `aspect` arg). Transforms ignore it and keep the source image's orientation (`model_settings.aspect_for`).
- `IMAGE_QUALITY` — `low` / `medium` / `high` (default: `medium`). Overridable via `/model`, which deliberately offers only low/medium (high is ~4× medium's cost); `high` is still reachable via `.env`.
- `ANALYZE_MAX_TOKENS` — Token cap for image analysis (default: 500)
- `VIDEO_FRAMES` — Frames sampled evenly across a shared video for vision analysis (default: 5). Set to 1 for first-frame only (cheapest).
- `REACTION_RESPONSES` — `true` / `false` — emoji reaction responses (default: `true`)
- `LOG_LEVEL` — File log level: `DEBUG` / `INFO` / `WARNING` / `ERROR` (default: `WARNING`). Console always shows INFO+.
- `MAX_AGENT_TURNS` — Max follow-up rounds in the agentic tool loop (default: 4). The model may chain auto-resolved tools (search → refine → search) up to this many extra LLM calls; the final round withholds auto tools to force an answer.
- `REMINDER_CHECK_SECONDS` — Poll interval for due reminders (default: 30). Reminders stored in `data/reminders.json` (gitignored).
- `MORNING_PAPER_CHANNEL_IDS` — Comma-separated channels that get a daily in-character recap. Unset = feature disabled.
- `MORNING_PAPER_HOUR` — Server-local hour at/after which the daily edition posts (default: 9).
- `MORNING_PAPER_MIN_MESSAGES` — Skip the day's edition below this many messages in 24h (default: 15).
- `MORNING_PAPER_MAX_INPUT_CHARS` / `MORNING_PAPER_MAX_TOKENS` — Input/output caps for the recap LLM call (defaults: 12000 / 600). State in `data/morning_paper_state.json` prevents double-posting.

**SafeArr review report**
- `SAFEARR_URL` — SafeArr base URL (e.g. `http://10.13.37.100:8383`). Unset = feature disabled.
- `SAFEARR_REPORT_CHANNEL_ID` — Channel that gets the daily "N downloads waiting for review" post. Unset = disabled.
- `SAFEARR_REPORT_HOUR` — Server-local hour at/after which it posts (default: 9). Skips all-clear days; `data/safearr_report_state.json` prevents double posts.
- `SAFEARR_ALERT_MINUTES` — How often to check for files newly stuck in intake and alert once per file (default: 5). State in `data/safearr_alert_state.json`.

**RAG Memory**
- `HISTORYLENGTH` — Recent Discord messages fetched directly per response (default: 30)
- `RAG_MESSAGE_CONTEXT` — Older messages retrieved from ChromaDB per response (default: 50; live: 20). Restricted to entries older than the history window. In practice the distance threshold drops most candidates (measured 2026-09-25 over 660 replies: median 0, p90 14).
- `RAG_DOC_CONTEXT` — Document chunks retrieved per response (default: 5)
- `MESSAGE_TTL_DAYS` — Days before a chat message is excluded from retrieval (default: 30). Documents never expire.
- `DISTANCE_THRESHOLD` — Cosine distance cutoff for retrieval (default: 0.8). Results above this are dropped.
- `RAG_DECAY_HALFLIFE_DAYS` — Recency decay half-life for message scoring (default: 14). A message this many days old needs to be twice as similar to survive the threshold. Set to 0 to disable. Documents are never decayed.
- `MAX_CONTEXT_TOKENS` — Optional hard token budget (chars÷4 estimate). Trims RAG messages from the tail, then docs, if exceeded; history is never trimmed. Unset by default (live: 6000 — measured median ~2.9k, p90 ~6.4k, max ~15.5k).

**User Profiles**
- `USER_PROFILE_EXTRACTION` — `true` / `false` (default: `true`). Profiles stored in `data/user_profiles.json` (gitignored).
- `USER_PROFILE_MAX_FACTS` — Max facts stored per user (default: 20). Oldest dropped at cap.
- `USER_PROFILE_INJECT_MAX` — Max facts injected per call (default: 10). Most recent preferred.
- `USER_PROFILE_MODEL` — Model for extraction (default: `MODEL_CHAT`; live: `gpt-6-luna`, verified equal quality to gpt-6-sol on real prompts). Runs after every reply, so this is the biggest background cost.
- `USER_PROFILE_EXTRACT_TOKENS` — Max tokens for the extraction response (default: 200).
- `USER_PROFILE_MSG_CHARS` — Max chars of user/bot message fed to extraction (default: 500).

**Debates & Running Jokes**
- `DEBATE_TRACKING` — `true` / `false` (default: `true`). Entries stored in `data/debates.json` (gitignored).
- `DEBATE_SCAN_INTERVAL_HOURS` — How often the background scanner reviews recent channel history (default: 12).
- `DEBATE_SCAN_MIN_MESSAGES` — Minimum new messages since the last scan to bother running extraction (default: 20).
- `DEBATE_SCAN_MAX_INPUT_CHARS` — Max chars of recent chat fed to the extraction LLM call (default: 12000).
- `DEBATE_SCAN_MAX_TOKENS` — Max tokens for the extraction response (default: 600).
- `DEBATE_MAX_PER_CHANNEL` — Cap on tracked entries per channel; oldest resolved (then oldest unresolved) dropped first (default: 15).
- `DEBATE_INJECT_MAX` — Max entries injected into the system prompt per call (default: 3).
- `DEBATE_SURFACE_COOLDOWN_DAYS` — Minimum days between surfacing the same entry, so Ralph doesn't repeat callbacks (default: 3).
- `DEBATE_MODEL` — Model for extraction (default: `MODEL_CHAT`; live: `gpt-6-luna`).

**Auto-Summarization**
- `SUMMARY_ENABLED` — `true` / `false` (default: `true`)
- `SUMMARY_INTERVAL_HOURS` — Scan interval in hours (default: 24)
- `SUMMARY_MIN_NEW_MESSAGES` — Minimum expiring messages to trigger summarization (default: 10). Below this, skip unless forced.
- `SUMMARY_FORCE_AFTER_DAYS` — Force a summary after this many days without one, regardless of count (default: 5).
- `SUMMARY_DAYS_BEFORE_EXPIRY` — Summarize messages this many days before their TTL (default: 5).
- `SUMMARY_MODEL` — Model for summarization (default: `MODEL_CHAT`; live: `gpt-6-luna`).
- `SUMMARY_MAX_TOKENS` — Max tokens in summary output (default: 500).
- `SUMMARY_MAX_INPUT_CHARS` — Max chars of chat fed to summarizer (default: 12000).

**External Services**
- `TAVILY_API_KEY` — Tavily API key for the AI web search tool and `!image`

**Game Servers**
- `MINECRAFT_VANILLA_CONNECT_URL` / `MINECRAFT_MODDED_CONNECT_URL` — free-text connection addresses shown as "Connect: ..." in the Minecraft panel's Vanilla/Modded fields (e.g. a domain, IP:port, whatever players should type in)
- `SATISFACTORY_CONNECT_URL` — free-text connection address shown as a "Connect" field in the Satisfactory panel
- `MINECRAFT_VANILLA_DIR` / `MINECRAFT_VANILLA_RCON_HOST` / `MINECRAFT_VANILLA_RCON_PORT` / `MINECRAFT_VANILLA_RCON_PASSWORD`
- `MINECRAFT_VANILLA_SSH_HOST` — remote host for vanilla start via SSH+Docker (required for start to work)
- `MINECRAFT_VANILLA_SSH_USER` — optional SSH username; defaults to current user
- `MINECRAFT_VANILLA_COMPOSE_DIR` — path to docker-compose on remote host (default: `/home/data`)
- `MINECRAFT_PROXY_SERVICE` — compose service of the Velocity proxy in front of vanilla/creative (default: `mc-proxy`). The proxy is the only thing publishing the player port, so `MinecraftServer.start()` brings it up after the backend (its `depends_on` also starts the other backend). RCON-based "online" status bypasses the proxy, so a down proxy isn't visible there. Empty disables.
- `MINECRAFT_MODDED_SSH_HOST` / `MINECRAFT_MODDED_SSH_USER` / `MINECRAFT_MODDED_SERVICE` (default `minecraft-modded`) — modded runs as a systemd *user* unit on the desktop PC (10.13.37.150), started over SSH (`systemctl --user start`); the key there is scoped by `deploy/bot-ssh-gate-systemd.sh`.
- `MINECRAFT_MODDED_RCON_HOST` / `MINECRAFT_MODDED_RCON_PORT` / `MINECRAFT_MODDED_RCON_PASSWORD` — status and stop (stop falls back to `systemctl --user stop` if RCON is unreachable)
- `MINECRAFT_CREATIVE_SSH_HOST` — remote host for creative server event watcher via SSH+Docker
- `MINECRAFT_CREATIVE_SSH_USER` — optional SSH username for creative server
- `MINECRAFT_CREATIVE_CONTAINER` — Docker container name for creative server (default: `minecraft`)
- `MINECRAFT_CREATIVE_RCON_HOST` / `MINECRAFT_CREATIVE_RCON_PORT` / `MINECRAFT_CREATIVE_RCON_PASSWORD` — RCON settings for creative server
- `MINECRAFT_CREATIVE_CONNECT_URL` — free-text connection address shown in the creative server panel
- `MINECRAFT_CREATIVE_EVENTS_CHANNEL_ID` — Discord channel ID for creative server event announcements
- `SATISFACTORY_SSH_HOST` — required; remote host to SSH into for start/stop
- `SATISFACTORY_SSH_USER` — optional SSH username
- `SATISFACTORY_COMPOSE_DIR` — path to docker-compose on remote host (default: `/home/data`)
- `SATISFACTORY_API_HOST` — host for HTTPS API calls (default: `SATISFACTORY_SSH_HOST`)
- `SATISFACTORY_API_PORT` — API port (default: `7777`)
- `MINECRAFT_EVENTS_ENABLED` / `SATISFACTORY_EVENTS_ENABLED` — `true` / `false` (default: `true`). Kill switches for the Minecraft event watchers (vanilla + creative) and the Satisfactory milestone monitor. Checked every cycle, so toggling takes effect within ~5 minutes without a restart. Both watchers also idle quietly (5-minute poll) while their server is offline instead of hammering reconnects.
- `EMUCOACH_SSH_HOST` — Windows 11 VM hosting the EmuCoach WoW repack; requires OpenSSH Server with key auth (required for EmuCoach commands)
- `EMUCOACH_SSH_USER` — optional SSH username
- `EMUCOACH_DIR` — repack root on the VM (default: `C:\GameServers\CATASILVER`)
- `EMUCOACH_DB_START` / `EMUCOACH_AUTH_START` / `EMUCOACH_WORLD_START` — start targets relative to `EMUCOACH_DIR` (defaults: `Database\start_mysql.bat`, `Repack\authserver.exe`, `Repack\worldserver.exe`). `.bat`/`.cmd` files are wrapped in `cmd /c`.
- `EMUCOACH_DB_WAIT` — seconds between database start and auth/world launch (default: 10)
- `EMUCOACH_CONNECT_URL` — free-text connection address shown in EmuCoach status messages
- `PALWORLD_SSH_HOST` / `PALWORLD_SSH_USER` / `PALWORLD_COMPOSE_DIR` — SSH+Docker control for Palworld (same shape as Satisfactory); `PALWORLD_CONNECT_URL` — free-text connect address
- `DRAGONWILDS_SSH_HOST` / `DRAGONWILDS_SSH_USER` / `DRAGONWILDS_COMPOSE_DIR` — SSH+Docker control for RuneScape: Dragonwilds on GameDocker (default compose dir `/home/data`, same shape as Palworld); `DRAGONWILDS_CONNECT_URL` — free-text connect address. No pull_and_redeploy support — the compose service uses `build:` (custom image), not a pulled one, and the container's entrypoint runs DepotDownloader on every start, so a plain restart already updates the game.
- `DRAGONWILDS_CHANNEL_ID` — channel where the persistent Dragonwilds status panel (`DragonwildsPanel`, `persistent=True`) is posted on `on_ready` and kept auto-refreshed; also where prefix/slash start/stop commands (not the panel's own buttons, which already update visibly in that channel) announce. Leave unset to disable both.
- `FACTORIO_SSH_HOST` / `FACTORIO_SSH_USER` / `FACTORIO_COMPOSE_DIR` / `FACTORIO_CONNECT_URL` — SSH+Docker control for Factorio on GameDocker (service + container `factorio`, default compose dir `/home/data`). No persistent panel/channel and no redeploy (pinned image tag). Commands: `!start_factorio`/`!stop_factorio`/`!factorio_status` + `/factorio start|stop|status`; also a row on the web panel dashboard.

**Web Admin Panel (`webpanel/`)** — see README's "Web Panel" section for setup/usage
- `WEBPANEL_SECRET_KEY` — signs panel session cookies (required; app raises at startup if unset)
- `WEBPANEL_USERNAME` / `WEBPANEL_PASSWORD_HASH` — single admin login; hash via `webpanel.auth.hash_password()` (stdlib `hashlib.scrypt`, no extra dependency)
- `WEBPANEL_PORT` — port the panel listens on inside the container (default: 8000)
- `WEBPANEL_URL` — free-text URL shown by the `/panel` Discord command
- `PANEL_EVENTS_CHANNEL_ID` — fallback Discord channel for panel action notifications on servers without a dedicated `*_EVENTS_CHANNEL_ID`
- `DEPLOY_TARGET_HOST` / `DEPLOY_TARGET_USER` — single host for the "Deploy new server" template flow (Phase 3); `DEPLOY_BASE_DIR` — base directory for per-instance compose files (default: `/home/data/gameservers/deployed`)

**Personalities (legacy — migration only)**
- `PERSONALITY=<descriptor>` — Read once on first run to populate `data/personalities.json`. After migration, ignored.
- `ACTIVE_PERSONALITY=<descriptor>` — Read once on first run. After migration, ignored.

## Personality System

`BASE_SYSTEM_PROMPT` in `AIfunc/responses.py` is the shared system prompt. It establishes: Discord platform context, no hollow filler openers, code block formatting, RAG context handling (treat as background knowledge, never announce), history handling (focus on recent, use history as context), stay-in-character, and uncertainty handling.

**Storage:** personalities live in `data/personalities.json` as a list of plain text descriptor strings plus an `"active"` key. `PersonalityManager` reads/writes only this file. On first run it auto-migrates `PERSONALITY=` and `ACTIVE_PERSONALITY=` entries from `.env` — existing personalities are preserved, `.env` entries are then ignored.

`bot.chatgpt_behaviour` holds the active descriptor. It is injected at `{personality}` in `BASE_SYSTEM_PROMPT` at call time in `generate_gpt_response` and `analyze_image`. Descriptors should be short — the base prompt handles all boilerplate.

Per-channel pins override the global personality. `channel_behaviour = get_channel_personality(channel_id) or bot.chatgpt_behaviour` is resolved in `_handle_message` and `_handle_reaction`. Pins are cached in memory on `PersonalityManager` (invalidated on write) and persisted to `data/channel_personalities.json`.

## RAG Memory System

Per-channel ChromaDB collections in `data/chroma/`. Singleton client (`_get_client()` in `memory.py`) shared across all calls.

**Two document types per collection:**
- `message` — stored Discord message (`role: content`); image analysis results stored as tagged entries
- `document` — chunk from `!learn` text or uploaded file; never expires (`expires_at=0`)

**Chunk size:** 1000 chars, 150-char overlap — the embedding model only reads 256 tokens, so larger chunks can't be fully searched. Documents stored before this change keep their old 3000-char chunks until re-learned.

**Storage quality filter (`_should_store`):** user messages under 8 chars, pure emoji/URL content, and known filler phrases are discarded. Bot replies under 40 chars are also discarded. Longer bot responses always stored.

**Context threading:** `store_message()` accepts an optional `context_snippet` (≤200 chars of the preceding message), stored in metadata. Retrieved entries display it as `[re: ...]` prefix so the model understands what prompted each memory.

**Retrieval with decay:** `retrieve()` fetches `k×3` candidates, applies exponential recency decay to message-type entries (`effective_dist = dist / 2^(-age_days/halflife)`), filters by `DISTANCE_THRESHOLD`, re-sorts by adjusted distance, returns top k. Documents are never decayed.

**History/RAG deduplication:** RAG message retrieval uses `before_ts=history_cutoff_ts`, restricting results to entries older than the oldest message in the direct history window. The two context blocks carry disjoint sets.

**Message expiry:** tagged with `expires_at = now + MESSAGE_TTL_DAYS * 86400`. Retrieval skips expired entries. Auto-summarization condenses expiring messages into permanent documents before they lapse.

**Auto-summarization:** `summarizer_loop` (started in `on_ready`) wakes every `SUMMARY_INTERVAL_HOURS`. For each channel it fetches messages older than `(TTL - SUMMARY_DAYS_BEFORE_EXPIRY)` days. Skip if count < `SUMMARY_MIN_NEW_MESSAGES` AND last summary < `SUMMARY_FORCE_AFTER_DAYS` days ago; otherwise summarize, store as permanent document, delete originals.

**User profiles:** `get_user_context()` reads `data/user_profiles.json` and returns a formatted string of the user's most recent facts. Injected as `USER PROFILE:` section in the system prompt before RAG context. After each text exchange, `extract_and_update()` fires as a background `asyncio.create_task` to extract and merge new facts without blocking the response.

**Debates & running jokes:** `debate_scanner_loop` (started in `on_ready`) wakes every `DEBATE_SCAN_INTERVAL_HOURS`, pulls each channel's history since the last scan straight from Discord, and sends it to an LLM that returns `new`/`update`/`resolve` actions against the tracked list in `data/debates.json`. `get_debate_context()` formats unresolved entries that haven't been surfaced within `DEBATE_SURFACE_COOLDOWN_DAYS` and injects them as an `ONGOING THREADS YOU REMEMBER:` section (after `USER PROFILE`, before RAG context) — the model is told to bring one up only if it genuinely fits, never to force it. After a response is sent, `mark_surfaced()` fuzzy-matches topic words against the response text and stamps `last_surfaced_ts` to prevent immediate repeats.

**Supported file types:** `.txt .py .md .js .ts .jsx .tsx .json .csv .yaml .yml .html .css .sh .toml .ini .cfg .pdf`

## Architecture Overview

`main.py`: initialises `bridge.Bot`, sets shared state, calls `bot.load_extension()` for all cogs, then runs the bot and the `webpanel/` FastAPI app concurrently in one asyncio loop (`chatbotfunc/lifecycle.run_together`, inside `async with bot:`) instead of the older single blocking `bot.run(token)`. The web panel needs no separate process/deployment: it shares `.env`, the bot's scoped SSH key (`./ssh`), and can post to Discord via `app.state.bot`.

**Tests:** `tests/` (pytest + pytest-asyncio, `asyncio_mode = auto`). Pure-logic coverage of history building, storage filters, retrieval decay, chat helpers, the agentic tool loop (scripted fake model), the `REASONING_EFFORT` wrapper, reminders, profile and debate extraction (structured-output parsing, truncation handling), morning-paper scheduling, `MinecraftServer` start/proxy handling and modded-via-systemd, `/model` overrides and picker, usage/cost recording, the blank-reply guard, both SSH gates (`tests/test_ssh_gate_systemd.py` too) (`tests/test_ssh_gate.py` runs `deploy/bot-ssh-gate.sh` with stubbed docker/ss against commands generated from the real `DockerComposeGameServer`, plus injection/traversal attempts), and the web panel (`DockerComposeGameServer`, `webpanel/store.py`, `webpanel/auth.py` incl. login lockout, template rendering/validation regexes, and full request/response flows via FastAPI's `TestClient` with all SSH/network calls monkeypatched) — no Discord/network/Chroma/SSH needed. Run with `python -m pytest -q`. Dev deps in `requirements-dev.txt`; runtime deps in `requirements.txt` are fully pinned.

**Startup idempotency:** `on_ready` re-fires on gateway re-identify; `ChatCog._background_started` guards the background loops (summarizer, debate scanner, morning paper) and the watcher/monitor `start()` methods also self-guard, so reconnects never duplicate tasks.

### Cog Layout

- **`cogs/chat.py`** — `ChatCog`: queue-based message handling; `_enqueue()` pushes zero-arg callables onto per-channel `asyncio.Queue`; `_process_queue` drains sequentially. `on_message` and `on_reaction_add` both enqueue. `_handle_message` and `_handle_reaction` share the same flow: resolve personality, fetch history (with recency cutoff), retrieve RAG (decay-aware, history-deduplicated), fetch user profile, call `generate_gpt_response` with full tool set, handle tool calls, store response, fire background profile extraction. `on_ready` starts `summarizer_loop` task. Defines `_GENERATE_TOOL`, `_TRANSFORM_TOOL`, `_SEARCH_TOOL`, `_SUGGEST_TOOL`, `_RESTART_TOOL`.

Both text and reaction paths share `_run_llm_flow` (RAG retrieval + token budgeting, context assembly, generation, tool-call handling, chunked send, storage, `mark_surfaced`, background profile extraction); the wrappers differ only in prompt construction, restart availability, and profile extraction. Tool schemas and executors live in **`cogs/chat_tools.py`**. Sticker-only messages and lone custom emoji (`<:name:id>`) are vision-analyzed via their CDN artwork. `generate_gpt_response` runs an agentic loop: auto-resolvable tools (search, suggest) execute and feed back for up to `MAX_AGENT_TURNS` follow-up rounds so the model can chain calls.

`_RESTART_TOOL` (`restart_bot`) lets the model restart the bot process when a user explicitly and politely asks it to (text path only). The executor checks `message.author.id` against `BOT_OWNER_IDS`; non-owners get an in-character refusal. On approval, the bot sends a goodbye message, then calls `os.execv(sys.executable, [sys.executable] + sys.argv)` to re-exec the process in place — this also picks up any code changes since the last start. `bot.close()` is deliberately skipped: it raced with background tasks (Minecraft/Satisfactory monitors) hitting the now-closed HTTP session, crashing `bot.run()` with a "Session is closed" traceback before `os.execv` could run. Sockets are non-inheritable (CLOEXEC) by default, so `os.execv` cleans up the gateway connection without that step.
- **`cogs/images.py`** — `generate`, `transform`, `image` commands. `generate` and `transform` have separate prefix and slash implementations (see Slash vs Prefix).
- **`cogs/personality.py`** — `!new`, `!change`, `!list`, `!pin`, `!unpin` prefix commands and `/personality` slash group (new/change/list/remove/pin/unpin).
- **`cogs/games.py`** — `game` (Tic-Tac-Toe), `snake`, `adventure` commands.
- **`cogs/servers.py`** — `minecraft`/`satisfactory` bridge commands; EmuCoach `/emucoach start|stop|status` slash group; Dragonwilds prefix (`!start_dragonwilds`/`!stop_dragonwilds`/`!dragonwilds_status`) + `/dragonwilds start|stop|status` slash group, same shape as EmuCoach (no bare `/dragonwilds` command — would collide with the subcommand group); `panel` bridge command (posts `WEBPANEL_URL`, ephemeral). Also owns an `on_ready` listener (separate from `ChatCog`'s — discord.py dispatches to every cog's listener) that posts/refreshes a persistent `DragonwildsPanel` in `DRAGONWILDS_CHANNEL_ID` if set: registers the view via `bot.add_view()` so its buttons survive restarts, and finds any existing panel message by scanning the channel's recent history for the bot's own embed (matched by title) rather than persisting a message ID to disk.
- **`cogs/models.py`** — `model` bridge command (`ModelView`: one `discord.ui.Select` each for chat model, image model, image size and image quality, options from the curated lists in `chatbotfunc/model_settings.py` plus a "Default" that clears the override; a pick edits the embed in place and posts a public switch notice) and `usage` bridge command (`build_usage_embed`: today/7d/30d spend + 30-day by-feature and by-model breakdowns from `chatbotfunc/usage.summarize`).
- **`cogs/fun.py`** — `commands` and `help` bridge commands (both post the same formatted text list); `sandwich` bridge command; `simulate` has separate prefix (`*args`) and slash (explicit typed params) implementations.
- **`cogs/rag.py`** — `learn` (prefix + slash, file attachment support), `memory`, `missed`, `cleardocs`, `summarize`, `tldr`, `whoami`, `forget` (bridge commands), `clearall` (prefix only, requires Manage Messages).

### Slash vs Prefix

Most commands use `@bridge.bridge_command()`. Exceptions:
- **`generate`**: prefix takes an optional leading `--landscape`/`--portrait`/`--square` flag; slash has an explicit `aspect` choice option
- **`transform`**: prefix reads `ctx.message.attachments`; slash takes an optional `discord.Attachment`. Both share `_transform_impl` and fall back to the channel's last image
- **`simulate`**: prefix uses `*args`; slash has explicit typed `topic`, `p1`, `p2` params
- **`learn`**: prefix reads `ctx.message.attachments`; slash takes explicit `discord.Attachment` option

### Support Modules

- **`AIfunc/responses.py`** — `BASE_SYSTEM_PROMPT`; `generate_gpt_response(message_history, personality, rag_context, user_context, debate_context, tools, auto_resolve)` — returns `(content, tool_calls)` tuple when tools provided; `analyze_image(base64, instructions, history, personality, user_context)`; `generate_image()`; `transform_image()`. `user_context` injected as `USER PROFILE:` section, `debate_context` as `ONGOING THREADS YOU REMEMBER:` section, both before RAG context in system prompt.
- **`AIfunc/simulate.py`** — `ConversationSimulator`.
- **`chatbotfunc/logger.py`** — `setup_logging()`: console at INFO, `RotatingFileHandler` to `data/bot.log` (5 MB × 3 backups) at `LOG_LEVEL`.
- **`chatbotfunc/utils.py`** — `fetch_message_history(channel, bot, exclude_message_id, return_cutoff)` — optionally excludes one message ID and returns the oldest in-window timestamp as a recency cutoff. Human messages are prefixed with the author's display name (`Knova: ...`) so the model can track speakers in group chats; attachment/sticker-only messages appear as placeholders (`[shared image: cat.png]`, `[sticker: wave]`) via `describe_extras()` instead of being dropped. `IMAGE_EXTENSIONS` / `VIDEO_EXTENSIONS` tuples shared with the vision path in `chat.py`. `async_chat_completion()`; `split_message()`; `format_error_message()`; `encode_discord_image()` (async, aiohttp; PIL converts everything — including animated GIF first frames — to JPEG); `encode_video_frames()` (ffprobe duration + `VIDEO_FRAMES` ffmpeg seeks in parallel, evenly spread start→~95%, each frame → base64 JPEG; falls back to first frame if duration unprobeable, empty list on total failure); `SUPPORTED_DOC_EXTENSIONS` frozenset.
- **`chatbotfunc/personalitymanager.py`** — `PersonalityManager(env_path)`: `data/personalities.json` is the source of truth; auto-migrates from `.env` on first run; `get_active()` / `set_active()`; `get_channel_personality()` / `set_channel_personality()` / `clear_channel_personality()` with in-memory pin cache (invalidated on write).
- **`chatbotfunc/profiles.py`** — `get_user_context(user_id, display_name) -> str | None`: reads `data/user_profiles.json`, returns formatted fact string for system prompt injection. `extract_and_update(user_id, display_name, user_msg, bot_msg, model)`: async background task; sends extraction prompt to LLM with a strict JSON-schema `response_format` (`{"facts": [...]}`), merges new facts into profile file; truncated (`finish_reason=length`) responses are logged and dropped.
- **`chatbotfunc/image_source.py`** — the only place that decides what a transform edits: `read_attachment()` for an attached image, else `last_channel_image(channel)`, which scans the last 200 messages for the newest usable image from anyone. Stateless on purpose; don't add per-user or model-chosen sources. In chat, a captioned image attachment is offered `transform_image` through `analyze_image(tools=...)`.
- **`chatbotfunc/lifecycle.py`** — `run_together(bot, token, server)`: runs bot + web panel and closes both on SIGTERM/SIGINT. `PanelServer` stops uvicorn from claiming those signals.
- **`chatbotfunc/jsonstore.py`** — `write_json(path, data)`: atomic write; use it for every `data/*.json` store.
- **`chatbotfunc/reminders.py`** — reminder store (`data/reminders.json`), `parse_duration`/`format_duration`, `reminder_loop(bot)`: polls every `REMINDER_CHECK_SECONDS`, delivers due reminders in the channel personality (plain fallback on LLM failure), owns lateness if delivered >2 min late. Commands in `cogs/reminders.py`.
- **`chatbotfunc/morning_paper.py`** — `morning_paper_loop(bot)`: daily in-character recap per channel in `MORNING_PAPER_CHANNEL_IDS`; last-24h history + ongoing-threads context → LLM; skips quiet days; `data/morning_paper_state.json` prevents double posts.
- **`chatbotfunc/safearr_report.py`** — `safearr_report_loop(bot)`: once a day reads SafeArr `GET /api/pending` and posts the review backlog per show, stuck files, broken hardlinks and adopt candidates to `SAFEARR_REPORT_CHANNEL_ID`; nothing on all-clear days. `safearr_alert_loop(bot)`: every `SAFEARR_ALERT_MINUTES`, one message per newly stuck file. `format_report()` / `new_stuck_alerts()` are the pure parts. Never posts screenshots.
- **`chatbotfunc/summarizer.py`** — `summarizer_loop(model)`: background coroutine; `summarize_channel(channel_id, model)`: fetches expiring messages, applies skip/force logic using `data/summarizer_state.json`, calls LLM, stores permanent summary document, deletes originals.
- **`chatbotfunc/model_settings.py`** — `CHAT_CHOICES` / `IMAGE_CHOICES` (curated; each verified live against the bot's call shapes — gpt-6-astra is excluded because it rejects `reasoning_effort="none"`), `SIZE_CHOICES` (image size, a third override kind `"size"`; every image model verified at every size, generate + edit, 2026-09-25), `ASPECTS` (square/landscape/portrait → size, for per-request shapes), `aspect_for(w, h)`, `QUALITY_CHOICES` (low/medium only, kind `"quality"`). `get_chat_model()` / `get_image_model()` / `get_image_size()` / `get_image_quality()` (override → `.env` → built-in default; stale overrides for de-listed values are ignored), `set_model(kind, value|None, set_by)`.
- **`chatbotfunc/usage.py`** — `record_chat(model, usage, feature)` is called by `async_chat_completion` for every chat call (callers pass `usage_tag=`: chat, vision, profiles, debates, summaries, morning_paper, reminders, summarize, missed, simulate, announcements; untagged → other); `record_image` by `generate_image`/`transform_image`. Per-day/feature/model totals in `data/usage.json`; costs from the `CHAT_PRICES`/`IMAGE_PRICES` list-price tables (update when prices change). `summarize(days)` feeds `/usage`. Tests isolate its store via an autouse fixture in `tests/conftest.py`.
- **`chatbotfunc/debates.py`** — `debate_scanner_loop(bot, model)`: background coroutine; `scan_channel(bot, channel_id, model)`: pulls channel history since the last scan directly from Discord, sends it plus the existing tracked list to an LLM extraction prompt, applies returned `new`/`update`/`resolve` actions (strict JSON-schema `response_format`, `{"actions": [...]}` with unused fields null) to `data/debates.json`, caps entries per channel. A truncated response leaves `last_scan_ts` unadvanced so the next scan retries the window. `get_debate_context(channel_id) -> str | None`: formats unresolved entries not surfaced within the cooldown window for system-prompt injection. `mark_surfaced(channel_id, response_text)`: fuzzy-matches topic words against a sent response and stamps `last_surfaced_ts` so the same callback isn't repeated immediately.
- **`ragfunc/memory.py`** — `ChannelMemory` (ChromaDB wrapper, singleton client via `_get_client()`): `store_message(role, content, message_id, context_snippet, author)` (author display name prefixed onto user content after the quality filters), `store_document(text, source)`, `retrieve(query, k, doc_type, before_ts)` (decay + threshold filter), `get_expiring(before_ts)`, `delete_by_ids(ids)`, `clear_documents()`, `clear_all()`; module-level `list_channel_ids()`; async helpers for all methods.
- **`gamefunc/adventure.py`** — `AdventureGame`: 55×23 grid dungeon, 8-dir movement, viewport renderer (33×15). Win: pick up the Golden Crown.
- **`gamefunc/adventure_panel.py`** — `AdventureView`: 3×3 D-pad, Pick Up / Inventory / Look / Quit. Direction buttons disable at walls. Embed refreshes in place.
- **`gamefunc/snake_panel.py`** — `SnakeView`: D-pad buttons, score tracking, embed-in-place.
- **`gamefunc/minecraft.py`** — Thread-safe async RCON using `socket.settimeout()` (avoids `signal.alarm()` crash outside main thread). `MinecraftServer` handles vanilla/creative (SSH+Docker via `DockerComposeGameServer`, one instance per type built in `__init__` from `MINECRAFT_{TYPE}_*` env vars) and modded (`RemoteUserService` from `gamefunc/user_service.py` — a systemd user unit on the desktop PC; no proxy, no redeploy). `pull_and_redeploy(server_type)` — vanilla/creative only. `start()` also starts the proxy (`MINECRAFT_PROXY_SERVICE`); `stop()` (RCON `stop`) leaves it running. Modded `stop()` = RCON `stop` (saves the world), wait for RCON to go down, then `systemctl --user stop` — a mod thread keeps the JVM alive after the save otherwise. Verified end to end 2026-09-25: ready in ~30s, stop ~10s. The PC must not route LAN replies through WireGuard (see README Scoped SSH access).
- **`gamefunc/minecraft_panel.py`** — `MinecraftPanel`: live status embed (plus a Proxy field from `MinecraftServer.proxy_running()`, since RCON status bypasses the proxy), button enable/disable rules. Vanilla/modded only (creative isn't exposed here — see webpanel's dashboard instead).
- **`gamefunc/emucoach.py`** — `EmucoachServer`: starts/stops the EmuCoach WoW repack on a Windows VM over SSH. Spawns processes via WMI (`Win32_Process Create`, PowerShell `-EncodedCommand`) so they detach from the SSH session and survive disconnect. Start order: database → wait → authserver → worldserver, each skipped if its process already runs. Stop force-kills world/auth then mysqld. Status reports each component from the remote process list.
- **`gamefunc/minecraft_events.py`** — `MinecraftEventWatcher`: SSH + `docker logs -f` stream per server (vanilla/creative). While the container is down or `MINECRAFT_EVENTS_ENABLED=false`, idles on a 5-minute poll (`docker inspect` state check) instead of streaming; errors during the poll are silent (DEBUG).
- **`gamefunc/satisfactory_monitor.py`** — `SatisfactoryMonitor`: polls the Satisfactory API every 5 minutes for tech-tier milestones; skips cycles while `SATISFACTORY_EVENTS_ENABLED=false`.
- **`gamefunc/user_service.py`** — `RemoteUserService(host_env, user_env, unit_env, default_unit)`: `systemctl --user start|stop|is-active <unit>` over SSH, env read per call. Used for modded Minecraft on the desktop PC.
- **`gamefunc/compose_server.py`** — `DockerComposeGameServer`: shared SSH+`docker compose` control (`start`/`stop`/`pull_and_redeploy`/`down`/`is_running` via `docker inspect`/`write_file`/`run`). `host`/`user`/`compose_dir` accept either a plain string (fixed — used by webpanel-deployed instances) or a zero-arg callable (re-evaluated on every call — used by `SatisfactoryServer`/`PalworldServer`/`MinecraftServer` so `.env` changes take effect without a restart, matching the rest of the project). Used directly by `SatisfactoryServer.start/stop/pull_and_redeploy`, all of `PalworldServer`, `MinecraftServer`'s vanilla/creative types, and `webpanel/routes_deploy.py`'s deployed instances.
- **`gamefunc/palworld.py`** — `PalworldServer`: thin wrapper around `DockerComposeGameServer` (service `palworld`, container `palworld-server` — they differ in the compose file). No stateless status API configured today, so status is the container's actual running state, not a player count.
- **`gamefunc/dragonwilds.py`** — `DragonwildsServer`: same shape as `PalworldServer` (service and container are both `dragonwilds`, no status API). No `pull_and_redeploy` — see env var docs above for why.
- **`gamefunc/dragonwilds_panel.py`** — `DragonwildsPanel(discord.ui.View)`: single-row start/stop/refresh panel (one server, unlike `MinecraftPanel`'s vanilla/modded split). `persistent=True` sets `timeout=None` for the auto-posted channel panel; `persistent=False` (unused today, available if a manual on-demand panel command is ever added) matches the 1-hour timeout the other panels use.
- **`gamefunc/factorio.py`** — `FactorioServer`: same shape as `DragonwildsServer` (service and container both `factorio`, no status API, no `pull_and_redeploy` because the image tag is pinned). Server-side unattended safety (auto_pause, peaceful, no expansion, time evolution 0) lives in the host config, not the bot.
- **`deploy/bot-ssh-gate.sh`** — `authorized_keys` forced command installed on Linux game hosts. Only runs the exact remote-command shapes the bot sends (`DockerComposeGameServer`'s compose/inspect/write/rm, the Minecraft watcher's `docker logs -f`, the deploy flow's `ss -tuln`), restricted to allowlisted compose dirs and `DEPLOY_BASE_DIR/<instance>`; everything else is refused and logged. **Any new remote command shape must be added here too** — `tests/test_ssh_gate.py` generates commands from the real `DockerComposeGameServer`, so a drift there fails the test. The container mounts a bot-only `./ssh` (gitignored), not `~/.ssh`; setup in README "Scoped SSH access".
- **`deploy/bot-ssh-gate-systemd.sh`** — companion gate for the desktop PC (installed at `~/.local/bin/bot-ssh-gate-systemd`, unit names as args in the `authorized_keys` line): only `systemctl --user start|stop|is-active <listed unit>`. `tests/test_ssh_gate_systemd.py` generates its allowed commands from the real `RemoteUserService`. Unit file: `deploy/minecraft-modded.service` (no `[Install]` — on-demand only; needs linger).
- **`scripts/prod-env.sh`** — `show|set|unset KEY[=VALUE]` against the deployed `.env` on local1 over SSH: timestamped backup, in-place replace (duplicates dropped), `docker compose up -d`, then prints the container's resulting values with secret-looking keys masked. Values travel base64-encoded to a fixed remote Python program, never through a remote shell. Use this (not ad-hoc ssh) for production config changes.
- **`funfunc/`** — `image_search.py` (Tavily images, `!image`), `web_search.py` (Tavily: `web_search` for the `google_search` AI tool, `fetch_page` for `!tldr` — pages are always fetched by Tavily, never by the bot, so links can't reach the LAN), `sandwich.py`.
- **`webpanel/`** — browser admin panel, runs in-process with the bot (see README "Web Panel" for setup/usage). `app.py` (FastAPI factory, session middleware), `auth.py` (single-admin login, `require_login` dependency, in-memory per-IP lockout after 5 failed logins in 15 min), `routes_servers.py` (dashboard for fixed servers, wraps the same `gamefunc/` classes cogs use; Minecraft rows append the proxy's online state; Modded and Dragonwilds rows have no redeploy), `routes_deploy.py` (template catalog, deploy/manage/delete instances), `templates_catalog.py` (curated templates + `render_compose_yaml`), `store.py` (`data/deployed_servers.json`), `templates/`+`static/` (Jinja2 + htmx, no JS build step).

### Shared State

All mutable state on the bot object, accessible from any Cog via `self.bot`:

- `bot.chatgpt_behaviour` — active personality descriptor string
- `bot.active_games` — `dict[channel_id, bool]` gates message handling during games
- `bot.personality_manager` — `PersonalityManager` instance

### Message Flow

`on_message` in `ChatCog`:
1. Early return if author is any bot, message starts with `!`, or channel has active game
2. `_enqueue(channel_id, lambda: _handle_message(message))` — pushes callable onto per-channel queue; starts worker task if none running
3. Worker drains queue sequentially via `await coro_fn()` — one at a time per channel

`_handle_message`:
1. Resolve `channel_behaviour` = channel pin or `bot.chatgpt_behaviour`
2. Evaluate `should_respond` once (used for all three attachment/text paths)
3. Image path (`_analyze_and_reply`): attachments are detected by MIME `content_type` (falling back to `IMAGE_EXTENSIONS` / `VIDEO_EXTENSIONS` filename match); video attachments are analyzed via `VIDEO_FRAMES` ffmpeg-sampled frames sent together to the vision call (`analyze_image` accepts a single base64 string or a list); lone-URL messages (GIF picker → Tenor/Giphy) are vision-analyzed via their embed's preview image (`_embed_image_source`, which waits 2s and re-fetches once if Discord hasn't unfurled the embed yet). Sends response, stores user + analysis to RAG with message IDs, returns. If the media can't be fetched/decoded, falls through to the text path.
4. Document attachment path: download, `async_store_document`, break
5. Text path — `should_respond` gate:
   a. Fetch `message_history` with `return_cutoff=True` to get `history_cutoff_ts`
   b. Store user message to RAG with `context_snippet` = last assistant reply
   c. Retrieve `rag_docs` (no time filter) + `rag_msgs` (`before_ts=history_cutoff_ts`, decay-aware)
   d. Apply `MAX_CONTEXT_TOKENS` trim if set (tail of `rag_msgs` first, then `rag_docs`)
   e. Log estimated token count at DEBUG
   f. Fetch user profile: `get_user_context(author.id, author.display_name)` and ongoing-threads context: `get_debate_context(channel.id)`
   g. Build tools list: `[_GENERATE_TOOL, _TRANSFORM_TOOL, _SEARCH_TOOL, _SUGGEST_TOOL]`
   h. Call `generate_gpt_response(history, personality, rag_context, user_context, debate_context, tools, auto_resolve={google_search, suggest_activity})`
   i. `google_search` and `suggest_activity` auto-resolved internally; only image tool calls returned
   j. Handle `generate_image` / `transform_image` tool calls, post as `discord.File`. Transforms take the channel's newest image (`last_channel_image`)
   k. Send text response in chunks, store to RAG with `context_snippet=message.content[:200]`, then `mark_surfaced(channel.id, gpt_response)` to stamp any referenced threads
   l. `asyncio.create_task(extract_and_update(...))` — background profile extraction, never blocks

`on_reaction_add` (humans only, `CHANNEL_IDS` channels only): enqueues `_handle_reaction` through the same queue. `_handle_reaction` mirrors the text path (history cutoff, decay RAG, user profile, full tool set) and stores its response to RAG.

### Bot Commands Reference

| Prefix | Slash | Description |
|---|---|---|
| `!generate [--landscape\|--portrait\|--square] <prompt>` | `/generate [aspect]` | Generate an image (current image model and default size — `/model`) |
| `!transform <instructions>` | `/transform` | Edit the attached image, or the last image in the channel if none is attached |
| `!image <query>` | `/image` | Search and display an image with AI description |
| `!change [n]` | `/personality change` | Switch to personality #n or random |
| `!new <descriptor>` | `/personality new` | Add a new personality descriptor |
| `!list` | `/personality list` | List available personalities |
| — | `/personality remove` | Remove a personality by index |
| `!pin [n]` | `/personality pin [n]` | Pin personality #n to this channel |
| `!unpin` | `/personality unpin` | Remove channel personality pin |
| `!simulate [p1] [p2] <topic>` | `/simulate` | Simulate conversation between two personalities |
| `!game X\|O` | `/game` | Play Tic-Tac-Toe |
| `!snake` | `/snake` | Play Snake |
| `!adventure` | `/adventure` | ASCII dungeon (QUD-style grid, 8-directional) |
| `!minecraft` | `/minecraft` | Minecraft server management panel |
| `!satisfactory` | `/satisfactory` | Satisfactory server management panel (SSH+Docker start/stop, HTTPS API status) |
| `!status` | `/status` | Live embed showing all game servers at a glance |
| `!start_emucoach` / `!stop_emucoach` / `!emucoach_status` | `/emucoach start\|stop\|status` | Manage EmuCoach WoW repack on the Windows VM (SSH) |
| `!start_dragonwilds` / `!stop_dragonwilds` / `!dragonwilds_status` | `/dragonwilds start\|stop\|status` | Manage RuneScape: Dragonwilds on GameDocker (SSH+Docker); persistent status panel auto-posted in `DRAGONWILDS_CHANNEL_ID` |
| — | `/panel` | Post the web admin panel URL (`WEBPANEL_URL`), ephemeral |
| `!commands` / `!help` | `/commands` / `/help` | Show all bot commands (formatted text list) |
| `!model` | `/model` | See/switch chat model, image model, image size and quality (dropdowns, bot-wide) |
| `!usage` | `/usage` | Estimated OpenAI spend: today / 7d / 30d, by feature and model |
| `!sandwich` | `/sandwich` | Generate a random sandwich with AI image |
| `!remind <dur> <text>` | `/remind` | Set a reminder (s/m/h/d/w, compounds like `1h30m`); delivered in character |
| `!reminders` | `/reminders` | List your pending reminders |
| `!unremind <id>` | `/unremind` | Cancel one of your reminders |
| `!whoami` | `/whoami` | See the profile facts stored about you |
| `!forget <n\|all>` | `/forget` | Delete one stored fact about you, or all of them |
| `!learn [text]` | `/learn` | Store text or file in RAG memory |
| `!memory` | `/memory` | Show memory stats for this channel |
| `!missed` | `/missed` | Catch up on what happened since you were last here |
| `!summarize` | `/summarize` | TL;DR of recent conversation |
| `!tldr [url]` | `/tldr` | Summarize a web page in character; with no link, the last one someone posted in the channel |
| `!cleardocs` | `/cleardocs` | Clear stored documents (keeps message history) |
| `!clearall` | — | Wipe all memory for this channel (Manage Messages required) |
