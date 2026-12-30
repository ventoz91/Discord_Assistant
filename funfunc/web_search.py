import logging
import os
import aiohttp

logger = logging.getLogger("bot.web_search")

TAVILY_URL = "https://api.tavily.com/search"
TAVILY_EXTRACT_URL = "https://api.tavily.com/extract"


async def web_search(query: str, num: int = 5) -> str:
    api_key = os.getenv("TAVILY_API_KEY", "")
    if not api_key:
        return "Web search is not configured (missing TAVILY_API_KEY)."

    payload = {
        "query": query,
        "max_results": num,
        "include_answer": True,
        "search_depth": "basic",
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(TAVILY_URL, json=payload, headers=headers) as resp:
                if resp.status != 200:
                    detail = await resp.text()
                    logger.error("Tavily search HTTP %d: %s", resp.status, detail)
                    return f"Search error: HTTP {resp.status}"
                data = await resp.json()
    except Exception as e:
        logger.exception("web_search failed")
        return f"Search error: {e}"

    parts = []
    answer = data.get("answer")
    if answer:
        parts.append(f"Quick answer: {answer}")

    for i, item in enumerate(data.get("results", []), 1):
        title = item.get("title", "")
        content = (item.get("content", "") or "").replace("\n", " ")
        url = item.get("url", "")
        parts.append(f"Result {i}: {title}\nURL: {url}\nSnippet: {content}")

    return "\n\n".join(parts) if parts else "No results found."


async def fetch_page(url: str) -> tuple[str, str] | None:
    """(title, text) of a web page, or None if it can't be read. Tavily does the
    fetching, so a posted link never makes the bot itself connect to it (Tavily
    rejects private/LAN addresses)."""
    api_key = os.getenv("TAVILY_API_KEY", "")
    if not api_key:
        logger.warning("fetching pages needs TAVILY_API_KEY")
        return None
    payload = {"urls": [url], "extract_depth": "basic", "format": "text"}
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=45)) as session:
            async with session.post(TAVILY_EXTRACT_URL, json=payload,
                                    headers={"Authorization": f"Bearer {api_key}"}) as resp:
                if resp.status != 200:
                    logger.warning("Tavily extract HTTP %d", resp.status)
                    return None
                results = (await resp.json()).get("results") or []
    except Exception:
        logger.exception("fetch_page failed")
        return None
    text = (results[0].get("raw_content") or "").strip() if results else ""
    return ((results[0].get("title") or "").strip(), text) if text else None
