"""Runs the bot and the web panel together and shuts both down on SIGTERM/SIGINT."""

import asyncio
import contextlib
import logging
import signal

import uvicorn

logger = logging.getLogger("bot.lifecycle")


class PanelServer(uvicorn.Server):
    """uvicorn normally takes over SIGTERM/SIGINT for itself, so `docker stop`
    ended the panel but never reached the bot. run_together() owns signals."""

    @contextlib.contextmanager
    def capture_signals(self):
        yield


async def run_together(bot, token: str, server: uvicorn.Server) -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)

    bot_task = asyncio.create_task(bot.start(token))
    panel_task = asyncio.create_task(server.serve())
    stop_task = asyncio.create_task(stop.wait())
    try:
        # Either side ending (crash included) takes the process down, so
        # Docker's restart policy brings back a complete bot.
        await asyncio.wait({bot_task, panel_task, stop_task}, return_when=asyncio.FIRST_COMPLETED)
        if stop.is_set():
            logger.info("shutdown signal received, closing")
    finally:
        stop_task.cancel()
        server.should_exit = True
        await bot.close()
        results = await asyncio.gather(bot_task, panel_task, return_exceptions=True)
    for result in results:
        if isinstance(result, BaseException) and not isinstance(result, asyncio.CancelledError):
            raise result
