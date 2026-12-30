"""Transforms use the attached image, else the newest image in the channel."""

import io
import types

import pytest
from PIL import Image

import cogs.chat as chat
import cogs.images as images
from chatbotfunc.image_source import NO_IMAGE_MESSAGE, last_channel_image


def png(color="red", size=(8, 8)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


class Att:
    def __init__(self, raw, filename="a.png", content_type="image/png"):
        self.raw, self.filename, self.content_type, self.url = raw, filename, content_type, "u"

    async def read(self):
        if self.raw is None:
            raise RuntimeError("404")
        return self.raw


def msg(*atts, embeds=()):
    return types.SimpleNamespace(attachments=list(atts), embeds=list(embeds))


class Chan:
    id = 42

    def __init__(self, *newest_first):
        self.messages, self.sent = newest_first, []

    async def history(self, limit):
        for m in self.messages[:limit]:
            yield m

    async def send(self, content=None, file=None):
        self.sent.append((content, file))
        return types.SimpleNamespace(id=len(self.sent))


async def test_newest_image_wins_whoever_posted_it():
    new, old = png("blue"), png("red")
    assert await last_channel_image(Chan(msg(), msg(Att(new)), msg(Att(old)))) == new


async def test_skips_non_images_broken_files_and_gif_links():
    good = png()
    gifv = types.SimpleNamespace(type="gifv", thumbnail=types.SimpleNamespace(url="x"), image=None)
    chan = Chan(
        msg(embeds=[gifv]),
        msg(Att(b"hi", "notes.txt", "text/plain")),
        msg(Att(b"not really a png")),
        msg(Att(None)),
        msg(Att(good)),
    )
    assert await last_channel_image(chan) == good


async def test_none_when_channel_has_no_images():
    assert await last_channel_image(Chan(msg(), msg())) is None


@pytest.fixture
def transforms(monkeypatch):
    calls = []

    async def fake(image_bytes, instructions):
        calls.append((image_bytes, instructions))
        return b"result"

    async def noop(*a, **k):
        return None

    monkeypatch.setattr(chat, "transform_image", fake)
    monkeypatch.setattr(images, "transform_image", fake)
    monkeypatch.setattr(chat, "async_store_message", noop)
    return calls


class Ctx:
    def __init__(self, channel):
        self.channel, self.replies = channel, []

    async def respond(self, content=None, file=None):
        self.replies.append((content, file))


async def test_command_uses_attachment_over_channel(transforms):
    attached, recent = png("green"), png("red")
    ctx = Ctx(Chan(msg(Att(recent))))
    await images.ImagesCog(None)._transform_impl(ctx, "add a hat", Att(attached))
    await images.ImagesCog(None)._transform_impl(ctx, "add a hat")
    assert [c[0] for c in transforms] == [attached, recent]


async def test_unreadable_attachment_is_an_error_not_a_different_image(transforms):
    ctx = Ctx(Chan(msg(Att(png()))))
    await images.ImagesCog(None)._transform_impl(ctx, "add a hat", Att(b"%PDF", "x.pdf", "application/pdf"))
    assert transforms == [] and "x.pdf" in ctx.replies[0][0]


async def test_command_says_so_when_there_is_no_image(transforms):
    ctx = Ctx(Chan())
    await images.ImagesCog(None)._transform_impl(ctx, "add a hat")
    assert ctx.replies[0][0] == NO_IMAGE_MESSAGE


async def test_captioned_attachment_in_chat_is_transformed(transforms, monkeypatch):
    offered = []

    async def vision(*a, tools=None, **k):
        offered.append(tools)
        call = types.SimpleNamespace(function=types.SimpleNamespace(
            name="transform_image", arguments='{"instructions": "make it a cat"}'))
        return ("", [call]) if tools else "nice"

    async def encoded(url): return "b64"
    async def history(*a, **k): return []
    monkeypatch.setattr(chat, "analyze_image", vision)
    monkeypatch.setattr(chat, "encode_discord_image", encoded)
    monkeypatch.setattr(chat, "fetch_message_history", history)

    import contextlib
    chan = Chan()
    chan.typing = contextlib.AsyncExitStack
    att = Att(png("green"))
    m = types.SimpleNamespace(id=1, channel=chan, content="make this a cat",
                              author=types.SimpleNamespace(display_name="K"))
    cog = chat.ChatCog(types.SimpleNamespace())
    assert await cog._analyze_and_reply(m, "u", "a.png", "x", attachment=att)
    assert transforms == [(att.raw, "make it a cat")]
    assert len(chan.sent) == 1 and chan.sent[0][1] is not None

    m.content = ""  # no caption: just a reaction, no transform offered
    await cog._analyze_and_reply(m, "u", "a.png", "x", attachment=att)
    assert offered[-1] is None and len(transforms) == 1


async def test_source_is_upright_and_capped():
    from AIfunc.responses import _prepare_source
    im = Image.new("RGB", (4000, 2000))
    exif = im.getexif()
    exif[0x0112] = 6  # camera held sideways
    buf = io.BytesIO()
    im.save(buf, "JPEG", exif=exif)
    _, size = _prepare_source(buf.getvalue())
    assert size == (1024, 2048)
