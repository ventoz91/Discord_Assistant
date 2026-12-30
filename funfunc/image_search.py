import logging
import os
import random

import aiohttp

from funfunc.web_search import TAVILY_URL

logger = logging.getLogger("bot.image_search")


async def find_image(query: str) -> str | None:
    """URL of a random image matching query (Tavily), or None."""
    api_key = os.getenv("TAVILY_API_KEY", "")
    if not api_key:
        logger.warning("image search needs TAVILY_API_KEY")
        return None
    payload = {"query": query, "include_images": True, "max_results": 5, "search_depth": "basic"}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as session:
        async with session.post(TAVILY_URL, json=payload,
                                headers={"Authorization": f"Bearer {api_key}"}) as resp:
            resp.raise_for_status()
            images = (await resp.json()).get("images") or []
    urls = [i.get("url") if isinstance(i, dict) else i for i in images]
    urls = [u for u in urls if u]
    return random.choice(urls) if urls else None
