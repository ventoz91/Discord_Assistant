import types

import pytest

import cogs.rag as rag


@pytest.mark.parametrize("text,expected", [
    ("https://a.com/x", "https://a.com/x"),
    ("look <https://a.com/x> lol", "https://a.com/x"),
    ("see https://a.com/x.", "https://a.com/x"),
    ("[this](https://a.com/x)", "https://a.com/x"),
    ("https://en.wikipedia.org/wiki/Foo_(bar)", "https://en.wikipedia.org/wiki/Foo_(bar)"),
    ("no link", None), ("", None), (None, None),
])
def test_find_url(text, expected):
    assert rag._find_url(text) == expected


def _msg(content, bot=False):
    return types.SimpleNamespace(content=content, author=types.SimpleNamespace(bot=bot))


class Ctx:
    def __init__(self, *newest_first):
        async def history(limit):
            for m in newest_first:
                yield m
        self.channel = types.SimpleNamespace(id=1, history=history)
        self.replies = []

    async def defer(self): pass
    async def respond(self, text): self.replies.append(text)


@pytest.fixture
def run(monkeypatch):
    fetched = []

    async def fetch(url):
        fetched.append(url)
        return None if "dead" in url else ("Title", "body text")

    async def llm(messages, personality, **kw):
        assert "body text" in messages[0]["content"] and personality == "pinned"
        return "the gist"
    monkeypatch.setattr(rag, "fetch_page", fetch)
    monkeypatch.setattr(rag, "generate_gpt_response", llm)
    cog = rag.RAGCog(types.SimpleNamespace(chatgpt_behaviour="x", personality_manager=types.SimpleNamespace(
        get_channel_personality=lambda cid: "pinned")))

    async def go(ctx, url=None):
        await rag.RAGCog.tldr.callback(cog, ctx, url=url) if hasattr(rag.RAGCog.tldr, "callback") \
            else await cog.tldr.ext_variant.callback(cog, ctx, url=url)
        return ctx.replies, fetched
    return go


async def test_given_link(run):
    replies, fetched = await run(Ctx(), "https://a.com/x")
    assert fetched == ["https://a.com/x"] and "the gist" in replies[0] and "Title" in replies[0]


async def test_no_link_uses_last_one_a_person_posted(run):
    _, fetched = await run(Ctx(_msg("https://bot.com", bot=True), _msg("hi"), _msg("https://new.com"), _msg("https://old.com")))
    assert fetched == ["https://new.com"]


async def test_failures_are_explained(run):
    assert "couldn't read" in (await run(Ctx(), "https://dead.com"))[0][0]
    assert "doesn't look like" in (await run(Ctx(), "banana"))[0][0]
    assert "No recent links" in (await run(Ctx()))[0][0]
