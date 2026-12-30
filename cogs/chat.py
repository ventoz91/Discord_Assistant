import discord
from discord.ext import commands
import contextlib
import logging
import os
import re
import sys
import time
import io
import asyncio
import aiohttp
from chatbotfunc.utils import fetch_message_history, split_message, format_error_message, encode_discord_image, encode_video_frames, SUPPORTED_DOC_EXTENSIONS, VIDEO_EXTENSIONS

logger = logging.getLogger("bot.chat")


# Discord API degradation tracking: typing failures are the canary (first API
# call per message). While a channel has a failure within the window, replies
# are preceded by a small notice, at most once per cooldown.
_API_DEGRADED_WINDOW = 600
_API_WARN_COOLDOWN = 1800
_api_failure_ts: dict[int, float] = {}
_api_warned_ts: dict[int, float] = {}


@contextlib.asynccontextmanager
async def _safe_typing(channel):
    """Best-effort typing indicator: a Discord API failure on this cosmetic
    call must never abort the actual response (see 2026-07-17 outage)."""
    typing_cm = channel.typing()
    try:
        await typing_cm.__aenter__()
    except Exception as exc:
        _api_failure_ts[channel.id] = time.time()
        logger.warning("typing indicator failed in channel %s: %s", channel.id, exc)
        yield
        return
    try:
        yield
    finally:
        with contextlib.suppress(Exception):
            await typing_cm.__aexit__(None, None, None)


async def _maybe_send_degradation_notice(channel):
    """Post a one-line API degradation notice if this channel saw a recent
    Discord API failure and hasn't been warned within the cooldown. A failed
    notice send must never affect the reply that follows."""
    now = time.time()
    if now - _api_failure_ts.get(channel.id, 0) > _API_DEGRADED_WINDOW:
        return
    if now - _api_warned_ts.get(channel.id, 0) < _API_WARN_COOLDOWN:
        return
    try:
        await channel.send(
            "-# ⚠️ Discord's API is having issues right now — replies may be slow, duplicated, or occasionally missing."
        )
        _api_warned_ts[channel.id] = now
    except Exception as exc:
        logger.debug("degradation notice send failed in channel %s: %s", channel.id, exc)
from AIfunc.responses import analyze_image, generate_gpt_response, generate_image, transform_image
from ragfunc.memory import async_store_message, async_retrieve, async_store_document
from cogs.chat_tools import (
    GENERATE_TOOL as _GENERATE_TOOL, TRANSFORM_TOOL as _TRANSFORM_TOOL,
    SEARCH_TOOL as _SEARCH_TOOL, SUGGEST_TOOL as _SUGGEST_TOOL, RESTART_TOOL as _RESTART_TOOL,
    execute_search as _execute_search, make_suggest_executor as _make_suggest_executor,
    is_bot_owner as _is_bot_owner, tool_args as _tool_args,
)
from chatbotfunc.profiles import get_user_context, extract_and_update
from chatbotfunc.image_source import NO_IMAGE_MESSAGE, is_image, last_channel_image, read_attachment
from chatbotfunc.model_settings import ASPECTS
from chatbotfunc.summarizer import summarizer_loop
from chatbotfunc.debates import get_debate_context, mark_surfaced, debate_scanner_loop
from chatbotfunc.morning_paper import morning_paper_loop
from chatbotfunc.safearr_report import safearr_alert_loop, safearr_report_loop
from gamefunc.minecraft_events import MinecraftEventWatcher
from gamefunc.satisfactory_monitor import SatisfactoryMonitor

RATE_LIMIT = 0.5


def _is_lone_url(content: str) -> bool:
    return bool(re.fullmatch(r"https?://\S+", (content or "").strip()))


def _channel_id(env_var: str) -> int | None:
    v = os.getenv(env_var, '').strip()
    return int(v) if v else None

def _allowed_channels() -> set[int]:
    return {int(cid) for cid in os.getenv("CHANNEL_IDS", "").split(",") if cid.strip()}


class ChatCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._channel_queues: dict[int, asyncio.Queue] = {}
        self._channel_workers: dict[int, asyncio.Task] = {}
        self._background_started = False

    async def _analyze_and_reply(self, message, image_url, label, channel_behaviour, url_only_message=False, kind="image",
                                 attachment=None) -> bool:
        """Vision-analyze an image (or a video's first frame) and send the
        response. Returns True when a reply was sent; False (fall through to
        the text path) if the media couldn't be fetched/decoded.

        attachment: the attached image, if that's what this is. With a caption
        it can be transformed ("make this a cat") instead of just commented on."""
        async with _safe_typing(message.channel):
            logger.info("processing %s: %s", kind, label)
            if kind == "video":
                frames = await encode_video_frames(image_url)
                base64_image = frames or None
                default_prompt = (
                    f"Someone just posted a short video in the chat — these are {len(frames)} frames "
                    "sampled in order from start to end. Work out what happens in it, then react in "
                    "character as part of the conversation. Don't narrate it frame by frame or "
                    "inventory its contents — respond the way a person in the chat would, mentioning "
                    "only what your reaction needs."
                ) if len(frames) > 1 else (
                    "Someone just posted a short video in the chat — this is its first frame. React "
                    "to it in character as part of the conversation, not with a description."
                )
            else:
                base64_image = await encode_discord_image(image_url)
                default_prompt = (
                    "Someone just posted this image in the chat with no comment. React to it in "
                    "character as part of the conversation — don't describe or inventory it; respond "
                    "the way a person in the chat would, mentioning only what your reaction needs."
                )
            if not base64_image:
                return False
            # A bare GIF/embed URL isn't an instruction — use the default prompt
            user_caption = message.content if message.content and not url_only_message else None
            instructions = user_caption or default_prompt
            message_history = await fetch_message_history(message.channel, self.bot)
            tool_calls = []
            if attachment is not None and user_caption:
                response_text, tool_calls = await analyze_image(
                    base64_image, instructions, message_history, channel_behaviour, tools=[_TRANSFORM_TOOL]
                )
            else:
                response_text = await analyze_image(
                    base64_image, instructions, message_history, channel_behaviour
                )
            response_text = (response_text or "").strip()
            await _maybe_send_degradation_notice(message.channel)
            for tc in tool_calls:
                if tc.function.name == "transform_image":
                    await self._transform_and_post(
                        message.channel, _tool_args(tc).get("instructions") or user_caption,
                        await read_attachment(attachment),
                    )
            fallback = "" if tool_calls else "Sorry, I couldn't analyze the image."
            sent_analysis = None
            for chunk in split_message(response_text or fallback):
                sent = await message.channel.send(chunk)
                sent_analysis = sent_analysis or sent
            if response_text or tool_calls:
                await async_store_message(message.channel.id, "user", f"[shared {kind}: {label}] {user_caption or ''}".strip(), message.id,
                                          author=message.author.display_name)
            if response_text:
                await async_store_message(message.channel.id, "assistant", f"[{kind} analysis: {label}] {response_text}", sent_analysis.id)
            return True

    async def _transform_and_post(self, channel, instructions: str, image_bytes: bytes | None):
        """Transform image_bytes and post the result, or say why it didn't work."""
        if not image_bytes:
            await channel.send(NO_IMAGE_MESSAGE)
            return
        result = await transform_image(image_bytes, instructions)
        if not isinstance(result, bytes):
            await channel.send((result or "Something went wrong transforming that image. Try again?")[:2000])
            return
        caption = f"Transformed: {instructions[:300]}" + ("…" if len(instructions) > 300 else "")
        img_msg = await channel.send(caption, file=discord.File(io.BytesIO(result), filename="transformed.png"))
        await async_store_message(channel.id, "assistant", f"[transformed image: {instructions}]", img_msg.id)

    async def _embed_image_source(self, message):
        """Return (image_url, label) from the message's first image-bearing
        embed, or (None, None). Discord unfurls URL embeds asynchronously via
        MESSAGE_UPDATE, so if none are present yet, wait briefly and re-fetch."""
        embeds = message.embeds
        if not embeds:
            await asyncio.sleep(2)
            try:
                refreshed = await message.channel.fetch_message(message.id)
                embeds = refreshed.embeds
            except Exception as exc:
                logger.debug("embed re-fetch failed for %s: %s", message.id, exc)
                return None, None
        for embed in embeds:
            for proxy in (getattr(embed, "image", None), getattr(embed, "thumbnail", None)):
                url = getattr(proxy, "url", None)
                if url and isinstance(url, str):
                    return url, (getattr(embed, "url", None) or url)
        return None, None

    def _should_respond(self, message) -> bool:
        if message.author == self.bot.user:
            return False
        if self.bot.user in message.mentions:
            return True
        if message.channel.id not in _allowed_channels():
            return False
        human_mentions = [u for u in message.mentions if not u.bot]
        return len(human_mentions) == 0

    @staticmethod
    async def _download_file_as_text(url: str, filename: str) -> str | None:
        async with aiohttp.ClientSession() as session:
            async with session.get(url) as response:
                if response.status != 200:
                    logger.error("file download failed: HTTP %d", response.status)
                    return None
                raw = await response.read()
        if filename.lower().endswith('.pdf'):
            try:
                import io
                from pypdf import PdfReader
                reader = PdfReader(io.BytesIO(raw))
                pages = [page.extract_text() or "" for page in reader.pages]
                return "\n\n".join(p for p in pages if p.strip()) or None
            except Exception:
                logger.exception("PDF extraction error")
                return None
        try:
            return raw.decode('utf-8', errors='replace')
        except Exception:
            return None

    @commands.Cog.listener()
    async def on_ready(self):
        logger.info("Logged in as %s | personality: %s", self.bot.user.name, self.bot.chatgpt_behaviour)
        # on_ready re-fires on every gateway re-identify (e.g. after an outage);
        # background loops must only be started once per process or reconnects
        # spawn duplicates (double event announcements, doubled scan costs).
        if self._background_started:
            logger.info("on_ready re-fired — background tasks already running, skipping start")
            return
        self._background_started = True
        asyncio.create_task(summarizer_loop(os.getenv("MODEL_CHAT", "")))
        asyncio.create_task(debate_scanner_loop(self.bot, os.getenv("MODEL_CHAT", "")))
        asyncio.create_task(morning_paper_loop(self.bot))
        asyncio.create_task(safearr_report_loop(self.bot))
        asyncio.create_task(safearr_alert_loop(self.bot))

        mc_channel = _channel_id('MINECRAFT_EVENTS_CHANNEL_ID')
        if mc_channel:
            self._mc_watcher = MinecraftEventWatcher('VANILLA')
            self._mc_watcher.start(self.bot, mc_channel)
        mc_creative_channel = _channel_id('MINECRAFT_CREATIVE_EVENTS_CHANNEL_ID')
        if mc_creative_channel:
            self._mc_creative_watcher = MinecraftEventWatcher('CREATIVE')
            self._mc_creative_watcher.start(self.bot, mc_creative_channel)
        sf_channel = _channel_id('SATISFACTORY_EVENTS_CHANNEL_ID')
        if sf_channel:
            self._sf_monitor = SatisfactoryMonitor()
            self._sf_monitor.start(self.bot, sf_channel)

    def _enqueue(self, channel_id: int, coro_fn):
        """Push a zero-arg async callable onto the per-channel queue and ensure a worker is running."""
        if channel_id not in self._channel_queues:
            self._channel_queues[channel_id] = asyncio.Queue()
        self._channel_queues[channel_id].put_nowait(coro_fn)
        worker = self._channel_workers.get(channel_id)
        if worker is None or worker.done():
            self._channel_workers[channel_id] = asyncio.create_task(
                self._process_queue(channel_id)
            )

    async def _process_queue(self, channel_id: int):
        queue = self._channel_queues[channel_id]
        while not queue.empty():
            coro_fn = await queue.get()
            try:
                await coro_fn()
            except Exception:
                logger.exception("queue error in channel %d", channel_id)
            finally:
                queue.task_done()

    @commands.Cog.listener()
    async def on_reaction_add(self, reaction, user):
        if os.getenv("REACTION_RESPONSES", "true").lower() != "true":
            return
        if reaction.message.author != self.bot.user or user.bot:
            return
        channel = reaction.message.channel
        if channel.id not in _allowed_channels():
            return
        self._enqueue(channel.id, lambda: self._handle_reaction(reaction, user))

    async def _handle_reaction(self, reaction, user):
        channel = reaction.message.channel
        channel_behaviour = (
            self.bot.personality_manager.get_channel_personality(channel.id)
            or self.bot.chatgpt_behaviour
        )
        message_history, history_cutoff_ts = await fetch_message_history(channel, self.bot, return_cutoff=True)
        if not any(m["role"] == "assistant" for m in message_history):
            return

        emoji_name = reaction.emoji.name if hasattr(reaction.emoji, "name") else str(reaction.emoji)
        prompt = f"{user.display_name} reacted to your last message with {emoji_name}. Respond in character."

        try:
            await self._run_llm_flow(
                channel, user,
                query=emoji_name,
                prompt_content=prompt,
                message_history=message_history,
                history_cutoff_ts=history_cutoff_ts,
                channel_behaviour=channel_behaviour,
                context_snippet=prompt[:200],
            )
        except Exception:
            logger.exception("_handle_reaction failed")
            await channel.send(format_error_message(Exception("reaction handler error")))

    async def _run_llm_flow(self, channel, author, *, query, prompt_content, message_history,
                            history_cutoff_ts, channel_behaviour, context_snippet,
                            allow_restart=False, extract_profile_from=None):
        """Shared response flow for the text and reaction paths: RAG retrieval
        with token budgeting, context assembly, generation, tool-call handling,
        chunked sending, storage, and background profile extraction.

        allow_restart: offer the restart_bot tool (text path only).
        extract_profile_from: user text to feed background profile extraction;
        None disables it (reactions carry no profile signal)."""
        async with _safe_typing(channel):
            rag_docs = await async_retrieve(channel.id, query, k=int(os.getenv("RAG_DOC_CONTEXT", "5")), doc_type="document")
            rag_msgs = await async_retrieve(channel.id, query, k=int(os.getenv("RAG_MESSAGE_CONTEXT", 50)), doc_type="message", before_ts=history_cutoff_ts)

            # Token budget: trim RAG messages (least-relevant last) if the
            # estimated payload exceeds MAX_CONTEXT_TOKENS. Docs are trimmed
            # after messages if still over. Estimate: chars / 4 ≈ tokens.
            max_ctx = os.getenv("MAX_CONTEXT_TOKENS")
            if max_ctx:
                max_ctx = int(max_ctx)
                from AIfunc.responses import BASE_SYSTEM_PROMPT
                fixed_chars = (
                    len(BASE_SYSTEM_PROMPT) +
                    sum(len(m.get("content") or "") for m in message_history) +
                    len(prompt_content)
                )
                budget_chars = max_ctx * 4 - fixed_chars
                # Trim RAG messages from the tail (lowest relevance after decay sort)
                while rag_msgs and sum(len(s) for s in rag_docs + rag_msgs) > budget_chars:
                    rag_msgs.pop()
                # If still over, trim docs from the tail
                while rag_docs and sum(len(s) for s in rag_docs + rag_msgs) > budget_chars:
                    rag_docs.pop()

            rag_context = rag_docs + rag_msgs or None

            est_tokens = (
                sum(len(s) for s in (rag_docs + rag_msgs)) +
                sum(len(m.get("content") or "") for m in message_history) +
                len(prompt_content)
            ) // 4
            logger.debug(
                "context: %d history msgs, %d rag_msgs, %d rag_docs, ~%d tokens",
                len(message_history), len(rag_msgs), len(rag_docs), est_tokens
            )

            message_history.append({"role": "user", "content": prompt_content})

            user_ctx = await asyncio.to_thread(get_user_context, author.id, author.display_name)
            debate_ctx = await asyncio.to_thread(get_debate_context, channel.id)

            tools = [_GENERATE_TOOL, _TRANSFORM_TOOL, _SEARCH_TOOL, _SUGGEST_TOOL]
            if allow_restart:
                tools.append(_RESTART_TOOL)

            gpt_response, tool_calls = await generate_gpt_response(
                message_history, channel_behaviour, rag_context=rag_context, tools=tools,
                user_context=user_ctx, debate_context=debate_ctx,
                auto_resolve={
                    "google_search": _execute_search,
                    "suggest_activity": _make_suggest_executor(channel.id),
                }
            )
            # A whitespace-only reply is no reply: split_message() returns []
            # for it, and Discord rejects blank messages.
            gpt_response = (gpt_response or "").strip()

            restart_requested = False
            for tc in tool_calls:
                if tc.function.name == "generate_image":
                    args = _tool_args(tc)
                    prompt = args.get("prompt")
                    if not prompt:
                        await channel.send("I fumbled that image request. Ask me again?")
                        continue
                    image_result = await generate_image(prompt, size=ASPECTS.get(args.get("aspect")))
                    if isinstance(image_result, bytes):
                        file = discord.File(io.BytesIO(image_result), filename="generated.png")
                        caption = f"Generated: {prompt[:300]}" + ("…" if len(prompt) > 300 else "")
                        img_msg = await channel.send(caption, file=file)
                        await async_store_message(channel.id, "assistant", f"[generated image for prompt: {prompt}]", img_msg.id)
                    else:
                        await channel.send((image_result or "Something went wrong generating that image. Try again?")[:2000])

                elif tc.function.name == "transform_image":
                    instructions = _tool_args(tc).get("instructions") or query
                    await self._transform_and_post(channel, instructions, await last_channel_image(channel))

                elif tc.function.name == "restart_bot":
                    if allow_restart and _is_bot_owner(author.id):
                        restart_requested = True
                    else:
                        await channel.send("I'd love to, but only my owner can ask me to do that.")

            if gpt_response:
                await _maybe_send_degradation_notice(channel)
                chunks = split_message(gpt_response)
                sent = await channel.send(chunks[0])
                await asyncio.sleep(RATE_LIMIT)
                await async_store_message(channel.id, "assistant", gpt_response, sent.id,
                                         context_snippet=context_snippet)
                await asyncio.to_thread(mark_surfaced, channel.id, gpt_response)
                for chunk in chunks[1:]:
                    await channel.send(chunk)
                    await asyncio.sleep(RATE_LIMIT)
                if extract_profile_from:
                    asyncio.create_task(extract_and_update(
                        author.id, author.display_name,
                        extract_profile_from, gpt_response, os.getenv("MODEL_CHAT", "")
                    ))

            if restart_requested:
                if not gpt_response:
                    await channel.send("Be right back!")
                await asyncio.sleep(RATE_LIMIT)
                logger.info("restart_bot requested by %s (%d)", author.display_name, author.id)
                os.execv(sys.executable, [sys.executable] + sys.argv)

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot:  # itself included; replying to other bots can loop
            return
        if message.content.startswith(self.bot.command_prefix):
            return
        if self.bot.active_games.get(message.channel.id, False):
            return
        self._enqueue(message.channel.id, lambda: self._handle_message(message))

    async def _handle_message(self, message):
        channel_behaviour = (
            self.bot.personality_manager.get_channel_personality(message.channel.id)
            or self.bot.chatgpt_behaviour
        )

        should_respond = self._should_respond(message)

        image_processed = False
        if message.attachments and should_respond:
            for attachment in message.attachments:
                # content_type is Discord's real MIME type — GIF-picker sends
                # and oddly named files often don't match by extension alone.
                ctype = attachment.content_type or ""
                fname = attachment.filename.lower()
                if is_image(attachment):
                    image_processed = await self._analyze_and_reply(
                        message, attachment.url, attachment.filename, channel_behaviour, attachment=attachment
                    )
                    break
                if ctype.startswith("video/") or fname.endswith(VIDEO_EXTENSIONS):
                    image_processed = await self._analyze_and_reply(
                        message, attachment.url, attachment.filename, channel_behaviour, kind="video"
                    )
                    break

        # GIF-picker messages are often just a Tenor/Giphy URL that Discord
        # unfurls into an embed — no attachment. Analyze the embed's preview
        # image so the message isn't treated as blank text.
        if not image_processed and should_respond and not message.attachments and _is_lone_url(message.content):
            embed_url, label = await self._embed_image_source(message)
            if embed_url:
                image_processed = await self._analyze_and_reply(
                    message, embed_url, label, channel_behaviour, url_only_message=True
                )

        # Sticker-only messages: stickers have image URLs (Lottie ones don't
        # decode — _analyze_and_reply falls through gracefully if PIL fails).
        if not image_processed and should_respond and message.stickers and not message.attachments:
            sticker = message.stickers[0]
            image_processed = await self._analyze_and_reply(
                message, sticker.url, f"sticker: {sticker.name}", channel_behaviour, url_only_message=True
            )

        # A message that is nothing but one custom emoji — fetch it from the
        # CDN and react to the actual artwork instead of the :name: markup.
        if not image_processed and should_respond and not message.attachments:
            emoji_match = re.fullmatch(r"<(a?):(\w+):(\d+)>", (message.content or "").strip())
            if emoji_match:
                animated, name, emoji_id = emoji_match.groups()
                ext = "gif" if animated else "png"
                image_processed = await self._analyze_and_reply(
                    message, f"https://cdn.discordapp.com/emojis/{emoji_id}.{ext}",
                    f"custom emoji: {name}", channel_behaviour, url_only_message=True
                )

        if image_processed:
            return

        if message.attachments and should_respond:
            for attachment in message.attachments:
                fname = attachment.filename.lower()
                if any(fname.endswith(ext) for ext in SUPPORTED_DOC_EXTENSIONS):
                    text_file_content = await self._download_file_as_text(attachment.url, attachment.filename)
                    if text_file_content:
                        await async_store_document(message.channel.id, text_file_content, source=attachment.filename)
                        logger.info("stored %s in RAG memory", attachment.filename)
                    break

        if should_respond:
            # Fetch history once — needed for the context snippet before storing
            # and for building the LLM payload below.
            message_history, history_cutoff_ts = await fetch_message_history(
                message.channel, self.bot, exclude_message_id=message.id, return_cutoff=True
            )

            # Context snippet: last assistant reply anchors retrieved user messages
            # so the model sees what was being discussed when they were written.
            last_assistant = next(
                (m["content"] for m in reversed(message_history) if m["role"] == "assistant"), None
            )
            await async_store_message(message.channel.id, "user", message.content, message.id,
                                      context_snippet=last_assistant, author=message.author.display_name)

            await self._run_llm_flow(
                message.channel, message.author,
                query=message.content or "",
                prompt_content=f"{message.author.display_name}: {message.content}",
                message_history=message_history,
                history_cutoff_ts=history_cutoff_ts,
                channel_behaviour=channel_behaviour,
                context_snippet=(message.content or "")[:200],
                allow_restart=True,
                extract_profile_from=message.content,
            )

    @commands.Cog.listener()
    async def on_command_error(self, ctx, error):
        if isinstance(error, commands.CommandNotFound):
            await ctx.send(f"`!{ctx.invoked_with}` is not a recognised command.")
        elif isinstance(error, commands.MissingPermissions):
            await ctx.send("You don't have permission to do that.")
        elif isinstance(error, (commands.MissingRequiredArgument, commands.BadArgument)):
            await ctx.send(f"Usage: `{ctx.prefix}{ctx.command} {ctx.command.signature}`" if ctx.command else str(error))
        else:
            logger.exception("unhandled command error in !%s", ctx.command, exc_info=error)
            await ctx.send("Something went wrong running that command.")


def setup(bot):
    bot.add_cog(ChatCog(bot))
