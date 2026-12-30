"""Which image a transform works on: the one attached to the request, else the
newest image in the channel. Read straight from Discord history, so there is
no stored state to go stale and it works across restarts."""

import io
import logging

import aiohttp
from PIL import Image

from chatbotfunc.utils import IMAGE_EXTENSIONS

logger = logging.getLogger("bot.images")

SCAN_LIMIT = 200  # messages to look back through
NO_IMAGE_MESSAGE = "I couldn't find a recent image in this channel. Attach one, or generate one first."


def is_image(attachment) -> bool:
    ctype = attachment.content_type or ""
    return ctype.startswith("image/") or attachment.filename.lower().endswith(IMAGE_EXTENSIONS)


def _usable(raw: bytes | None) -> bool:
    if not raw:
        return False
    try:
        Image.open(io.BytesIO(raw))
        return True
    except Exception:
        return False


async def read_attachment(attachment) -> bytes | None:
    """The attachment's bytes, or None if it can't be fetched or isn't an
    image PIL can open."""
    try:
        raw = await attachment.read()
    except Exception as exc:
        logger.warning("couldn't download %s: %s", attachment.filename, exc)
        return None
    return raw if _usable(raw) else None


async def _read_embed(embed) -> bytes | None:
    # Direct image links (what !image posts) unfurl as type "image". GIF-picker
    # links are "gifv" and are deliberately not candidates.
    if embed.type != "image":
        return None
    proxy = embed.thumbnail or embed.image
    url = (getattr(proxy, "proxy_url", None) or getattr(proxy, "url", None)) if proxy else None
    if not url:
        return None
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as session:
            async with session.get(url) as resp:
                raw = await resp.read() if resp.status == 200 else None
    except Exception as exc:
        logger.warning("couldn't download linked image: %s", exc)
        return None
    return raw if _usable(raw) else None


async def last_channel_image(channel) -> bytes | None:
    """The newest usable image in the channel, whoever posted it."""
    async for message in channel.history(limit=SCAN_LIMIT):
        for attachment in message.attachments:
            if is_image(attachment):
                raw = await read_attachment(attachment)
                if raw:
                    return raw
        for embed in message.embeds:
            raw = await _read_embed(embed)
            if raw:
                return raw
    return None
