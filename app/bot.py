from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path

import discord
from discord.ext import commands
from aiohttp import web

from store import Store, KEYS

store = Store(Path(os.getenv("GENNI_DB", "/app/data/genni-bot.db")))
for key, value in store.get_settings().items():
    if value or store.has_setting(key):
        os.environ[key] = value
store.import_status_config(os.getenv("STATUS_CONFIG", "/app/data/status_config.json"))

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

LOGGER = logging.getLogger("genni-bot")



class GenniBot(commands.Bot):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        intents.message_content = True

        self.discord_connected = False
        self.store = store

        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=intents,
        )

    async def setup_hook(self) -> None:
        await self.load_extension("cogs.auto_delete")
        try:
            await self.load_extension("cogs.server_status")
        except commands.ExtensionError:
            LOGGER.exception("Service status is unavailable; correct its configuration in the dashboard and restart")

        guild_id = os.getenv("DISCORD_GUILD_ID")

        if guild_id:
            guild = discord.Object(id=int(guild_id))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
            LOGGER.info("Synced commands to development guild %s", guild_id)
        else:
            await self.tree.sync()
            LOGGER.info("Synced commands globally")

    async def on_disconnect(self) -> None:
        self.discord_connected = False

    async def on_resumed(self) -> None:
        self.discord_connected = True

    async def on_ready(self) -> None:
        self.discord_connected = True
        if self.user is None:
            return

        LOGGER.info(
            "Connected as %s (%s), serving %s guild(s)",
            self.user,
            self.user.id,
            len(self.guilds),
        )


bot = GenniBot()


async def health_live(request: web.Request) -> web.Response:
    return web.Response(text="alive")


async def health_discord(request: web.Request) -> web.Response:
    if bot.discord_connected:
        return web.Response(text="connected")
    return web.Response(status=503, text="disconnected")


async def main() -> None:
    from dashboard import register_dashboard

    app = web.Application(client_max_size=1500000)
    register_dashboard(app, bot, store, KEYS)
    app.router.add_get("/live", health_live)
    app.router.add_get("/discord", health_discord)
    runner = web.AppRunner(app)
    await runner.setup()
    try:
        await web.TCPSite(runner, "0.0.0.0", 80).start()
        try:
            token = store.token()
        except (OSError, UnicodeError, ValueError):
            LOGGER.error("Cannot read Discord token secret file; check that it is nonempty and readable by UID 1001")
            await asyncio.Event().wait()
            return
        if token:
            try:
                async with bot:
                    await bot.start(token)
            except discord.LoginFailure:
                LOGGER.error("Discord login failed; update the configured token and restart")
                await asyncio.Event().wait()
        else:
            LOGGER.info("Set a Discord token in the secret file or dashboard and restart to connect")
            await asyncio.Event().wait()
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        LOGGER.info("Shutdown requested")
