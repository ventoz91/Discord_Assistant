"""Shutdown, crash-safe stores, summary batching, and who the bot answers."""

import asyncio
import json
import os
import signal
import types

import pytest

import chatbotfunc.reminders as rem
from chatbotfunc.jsonstore import write_json
from chatbotfunc.lifecycle import run_together
from chatbotfunc.summarizer import _batches


def test_failed_write_keeps_previous_file(tmp_path):
    path = str(tmp_path / "s.json")
    write_json(path, {"a": 1})
    with pytest.raises(TypeError):
        write_json(path, {"a": object()})
    assert json.load(open(path)) == {"a": 1}
    assert os.listdir(tmp_path) == ["s.json"]


class FakeBot:
    def __init__(self):
        self.closed = asyncio.Event()

    async def start(self, token):
        await self.closed.wait()

    async def close(self):
        self.closed.set()


class FakeServer:
    should_exit = False

    async def serve(self):
        while not self.should_exit:
            await asyncio.sleep(0.01)


async def test_sigterm_closes_bot_and_panel():
    bot, server = FakeBot(), FakeServer()
    asyncio.get_running_loop().call_later(0.05, os.kill, os.getpid(), signal.SIGTERM)
    await asyncio.wait_for(run_together(bot, "t", server), 5)
    assert bot.closed.is_set() and server.should_exit


async def test_errors_while_shutting_down_are_not_a_crash():
    bot, server = FakeBot(), FakeServer()

    async def start(token):
        await bot.closed.wait()
        raise RuntimeError("Session is closed")
    bot.start = start
    asyncio.get_running_loop().call_later(0.05, os.kill, os.getpid(), signal.SIGTERM)
    await asyncio.wait_for(run_together(bot, "t", server), 5)


async def test_bot_crash_stops_the_process_with_its_error():
    bot, server = FakeBot(), FakeServer()

    async def boom(token):
        raise ValueError("bad token")
    bot.start = boom
    with pytest.raises(ValueError):
        await asyncio.wait_for(run_together(bot, "t", server), 5)


def test_batches_cover_every_message():
    ids, docs = [str(i) for i in range(50)], ["x" * 100] * 50
    batches = list(_batches(ids, docs, 1000))
    assert [i for b, _ in batches for i in b] == ids
    assert all(len("\n".join(d)) <= 1000 for _, d in batches)


@pytest.fixture
def reminder_store(tmp_path, monkeypatch):
    monkeypatch.setattr(rem, "_REMINDERS_PATH", str(tmp_path / "r.json"))


def _bot(send):
    channel = types.SimpleNamespace(id=1, send=send)
    return types.SimpleNamespace(
        get_channel=lambda i: channel, chatgpt_behaviour="x",
        personality_manager=types.SimpleNamespace(get_channel_personality=lambda i: None))


async def test_reminder_text_survives_openai_failure(reminder_store, monkeypatch):
    import AIfunc.responses as responses

    async def down(**k): raise RuntimeError("api down")
    monkeypatch.setattr(responses, "async_chat_completion", down)
    sent = []

    async def send(t): sent.append(t)
    r = rem.add_reminder(1, 5, "K", 1, "take out the oven tray")
    assert await rem._deliver(_bot(send), r)
    assert "take out the oven tray" in sent[0] and "api down" not in sent[0]


def test_unsent_reminder_is_retried_then_dropped(reminder_store, monkeypatch):
    clock = [1_000_000]
    monkeypatch.setattr(rem.time, "time", lambda: clock[0])
    rem.add_reminder(1, 5, "K", 1, "t")
    clock[0] += 1
    tries = 0
    while True:
        due = rem.pop_due()
        tries += 1
        assert len(due) == 1
        if not rem.requeue(due[0]):
            break
        assert rem.pop_due() == []  # waits before retrying
        clock[0] += rem._RETRY_SECONDS
    assert tries == rem._MAX_ATTEMPTS and rem.list_reminders() == []


def test_concurrent_reminders_all_kept(reminder_store):
    import threading
    threads = [threading.Thread(target=lambda: [rem.add_reminder(1, 1, "u", 99, "t") for _ in range(20)])
               for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len({r["id"] for r in rem.list_reminders()}) == 80


async def test_ignores_other_bots_and_reactions_outside_channels(monkeypatch):
    import cogs.chat as chat
    monkeypatch.setenv("CHANNEL_IDS", "1, 2")
    me = types.SimpleNamespace(bot=True)
    cog = chat.ChatCog(types.SimpleNamespace(user=me, command_prefix="!", active_games={}))
    queued = []
    monkeypatch.setattr(cog, "_enqueue", lambda cid, fn: queued.append(cid))

    def message(cid, is_bot):
        return types.SimpleNamespace(author=types.SimpleNamespace(bot=is_bot), content="hi",
                                     channel=types.SimpleNamespace(id=cid))
    await cog.on_message(message(1, True))
    assert queued == []
    await cog.on_message(message(1, False))

    def reaction(cid):
        return types.SimpleNamespace(message=types.SimpleNamespace(
            author=me, channel=types.SimpleNamespace(id=cid)))
    human = types.SimpleNamespace(bot=False)
    await cog.on_reaction_add(reaction(99), human)
    await cog.on_reaction_add(reaction(2), human)
    assert queued == [1, 2]
