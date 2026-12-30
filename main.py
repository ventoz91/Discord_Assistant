import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from dotenv import load_dotenv
import discord
import uvicorn
from discord.ext import bridge
from chatbotfunc.lifecycle import PanelServer, run_together
from chatbotfunc.logger import setup_logging
from chatbotfunc.personalitymanager import PersonalityManager
from webpanel.app import create_app

load_dotenv()
setup_logging()

intents = discord.Intents.default()
intents.messages = True
intents.message_content = True
bot = bridge.Bot(command_prefix='!', intents=intents, help_command=None)

# Shared state accessible by all Cogs via self.bot
bot.active_games = {}
bot.personality_manager = PersonalityManager(env_path=".env")
bot.chatgpt_behaviour = bot.personality_manager.get_active()

for extension in [
    'cogs.chat',
    'cogs.images',
    'cogs.personality',
    'cogs.games',
    'cogs.servers',
    'cogs.fun',
    'cogs.rag',
    'cogs.reminders',
    'cogs.models',
]:
    bot.load_extension(extension)

discord_token = os.getenv("DISCORD_TOKEN")
if not discord_token:
    raise ValueError("DISCORD_TOKEN not set in environment.")


async def main():
    # Runs the bot and the web panel (webpanel/) concurrently in one process —
    # same event loop, same .env, same gamefunc/ instances — so the panel can
    # post directly to Discord channels and needs no separate deployment.
    # OpenAI, SSH, RCON and ChromaDB calls all run in the default thread pool,
    # which is only cpu_count+4 threads: a few unreachable game servers could
    # otherwise hold up chat replies on a small VM.
    asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(max_workers=32))
    app = create_app(bot=bot)
    config = uvicorn.Config(
        app, host="0.0.0.0", port=int(os.getenv("WEBPANEL_PORT", "8000")), log_level="warning",
    )
    server = PanelServer(config)
    async with bot:
        await run_together(bot, discord_token, server)


asyncio.run(main())
