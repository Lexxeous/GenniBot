from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path

import discord
from discord.ext import commands

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

LOGGER = logging.getLogger("genni-bot")


def read_secret(path: str) -> str:
    secret_path = Path(path)

    try:
        value = secret_path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise RuntimeError(
            f"Unable to read Discord token from {secret_path}"
        ) from exc

    if not value:
        raise RuntimeError(f"Discord token file is empty: {secret_path}")

    return value


class GenniBot(commands.Bot):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        intents.message_content = True

        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=intents,
        )

    async def setup_hook(self) -> None:
        await self.load_extension("cogs.auto_delete")
        await self.load_extension("cogs.server_status")

        guild_id = os.getenv("DISCORD_GUILD_ID")

        if guild_id:
            guild = discord.Object(id=int(guild_id))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
            LOGGER.info("Synced commands to development guild %s", guild_id)
        else:
            await self.tree.sync()
            LOGGER.info("Synced commands globally")

    async def on_ready(self) -> None:
        if self.user is None:
            return

        LOGGER.info(
            "Connected as %s (%s), serving %s guild(s)",
            self.user,
            self.user.id,
            len(self.guilds),
        )


bot = GenniBot()

async def main() -> None:
    token_file = os.getenv(
        "DISCORD_TOKEN_FILE",
        "/run/secrets/discord_token",
    )
    token = read_secret(token_file)

    async with bot:
        await bot.start(token)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        LOGGER.info("Shutdown requested")