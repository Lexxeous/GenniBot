from __future__ import annotations

import asyncio
import logging
import os
from datetime import timedelta

import discord
from discord.ext import commands


LOGGER = logging.getLogger("genni-bot.auto-delete")


def parse_id_list(value: str | None) -> set[int]:
    if not value:
        return set()

    ids: set[int] = set()

    for raw_value in value.split(","):
        raw_value = raw_value.strip()

        if not raw_value:
            continue

        try:
            ids.add(int(raw_value))
        except ValueError as exc:
            raise RuntimeError(
                f"Invalid Discord channel or thread ID: {raw_value!r}"
            ) from exc

    return ids


class AutoDelete(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.last_pass = None
        self.next_pass = None
        self.counts = {}
        self.channel_names = {}
        self.pass_error = None
        self.pass_lock = asyncio.Lock()
        self.pass_task = None

        self.channel_ids = parse_id_list(
            os.getenv("AUTO_DELETE_CHANNEL_IDS")
        )
        self.bot_user_ids = parse_id_list(
            os.getenv("AUTO_DELETE_BOT_USER_IDS")
        )
        self.delay_seconds = int(
            os.getenv("AUTO_DELETE_DELAY_SECONDS", "900")
        )
        self.ignore_bots = (
            os.getenv("AUTO_DELETE_IGNORE_BOTS", "true").lower()
            == "true"
        )
        self.ignore_reactions = (
            os.getenv("AUTO_DELETE_IGNORE_REACTIONS", "false").lower()
            == "true"
        )

        if self.delay_seconds < 10:
            raise RuntimeError(
                "AUTO_DELETE_DELAY_SECONDS must be at least 10"
            )

    async def cleanup_pass(self):
        if not self.bot.is_ready():
            raise RuntimeError("Discord is not connected")
        async with self.pass_lock:
            self.pass_error = None
            counts = {}
            failures = []
            cutoff = discord.utils.utcnow() - timedelta(seconds=self.delay_seconds)
            for channel_id in self.channel_ids:
                try:
                    channel = self.bot.get_channel(channel_id) or await self.bot.fetch_channel(channel_id)
                    if not isinstance(channel, (discord.TextChannel, discord.Thread)):
                        raise ValueError("Not a text channel or thread")
                    count = 0
                    async for message in channel.history(limit=None):
                        count += 1
                        if message.created_at <= cutoff:
                            if message.pinned or (self.ignore_bots and message.author.bot and message.author.id not in self.bot_user_ids):
                                continue
                            if self.ignore_reactions and message.reactions:
                                continue
                            await self.wait_and_delete(message)
                    count = 0
                    async for _ in channel.history(limit=None):
                        count += 1
                    counts[str(channel_id)] = count
                    self.channel_names[str(channel_id)] = channel.name
                except (discord.HTTPException, ValueError) as exc:
                    LOGGER.warning("Cleanup failed for channel %s: %s", channel_id, exc)
                    failures.append(str(channel_id))
            self.counts = counts
            self.pass_error = ("Could not scan channels: " + ", ".join(failures)) if failures else None
            self.last_pass = discord.utils.utcnow()

    async def scheduled_passes(self):
        while not self.bot.is_closed():
            self.next_pass = discord.utils.utcnow() + timedelta(seconds=60)
            await asyncio.sleep(60)
            self.next_pass = None
            try:
                await self.cleanup_pass()
            except Exception:
                LOGGER.exception("Scheduled cleanup failed")

    def cog_unload(self):
        if self.pass_task:
            self.pass_task.cancel()

    def should_monitor(self, channel: discord.abc.GuildChannel) -> bool:
        if not self.channel_ids:
            return False

        if channel.id in self.channel_ids:
            return True

        if isinstance(channel, discord.Thread):
            return channel.parent_id in self.channel_ids

        return False

    async def wait_and_delete(self, message: discord.Message) -> None:
        age = discord.utils.utcnow() - message.created_at
        remaining = self.delay_seconds - age.total_seconds()

        if remaining > 0:
            await asyncio.sleep(remaining)

        try:
            refreshed = await message.channel.fetch_message(message.id)
        except discord.NotFound:
            return
        except discord.Forbidden:
            LOGGER.warning(
                "Cannot fetch message %s in channel %s",
                message.id,
                message.channel.id,
            )
            return
        except discord.HTTPException:
            LOGGER.exception("Failed to refresh message %s", message.id)
            return

        if refreshed.pinned:
            return

        if (self.ignore_bots
            and refreshed.author.bot
            and refreshed.author.id not in self.bot_user_ids
        ):
            return

        if self.ignore_reactions and refreshed.reactions:
            return

        try:
            await refreshed.delete()
            LOGGER.info(
                "Deleted message %s from channel %s",
                refreshed.id,
                refreshed.channel.id,
            )
        except discord.NotFound:
            pass
        except discord.Forbidden:
            LOGGER.warning(
                "Missing permission to delete message %s",
                refreshed.id,
            )
        except discord.HTTPException:
            LOGGER.exception("Failed to delete message %s", refreshed.id)
        except Exception:
            LOGGER.exception(
                "Unexpected error deleting message %s",
                refreshed.id,
            )

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None:
            return

        if not self.should_monitor(message.channel):
            return

        if message.pinned:
            return

        if (self.ignore_bots
            and message.author.bot
            and message.author.id not in self.bot_user_ids
        ):
            return

        asyncio.create_task(
            self.wait_and_delete(message),
            name=f"delete-message-{message.id}",
        )

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if self.pass_task is None or self.pass_task.done():
            self.pass_task = asyncio.create_task(self.scheduled_passes())
        if not self.channel_ids:
            LOGGER.warning(
                "AUTO_DELETE_CHANNEL_IDS is empty; "
                "automatic deletion is disabled"
            )
            return

        cutoff = discord.utils.utcnow() - timedelta(
            seconds=self.delay_seconds
        )

        for channel_id in self.channel_ids:
            channel = self.bot.get_channel(channel_id)

            if channel is None:
                try:
                    channel = await self.bot.fetch_channel(channel_id)
                except discord.HTTPException:
                    LOGGER.exception(
                        "Unable to fetch configured channel %s",
                        channel_id,
                    )
                    continue

            if not isinstance(
                channel,
                (
                    discord.TextChannel,
                    discord.Thread,
                ),
            ):
                LOGGER.warning(
                    "Configured ID %s is not a text channel or thread",
                    channel_id,
                )
                continue

            try:
                async for message in channel.history(
                    limit=100,
                    after=cutoff,
                    oldest_first=True,
                ):
                    if message.pinned:
                        continue

                    if (self.ignore_bots
                        and message.author.bot
                        and message.author.id not in self.bot_user_ids
                    ):
                        continue

                    asyncio.create_task(
                        self.wait_and_delete(message),
                        name=f"recover-message-{message.id}",
                    )
            except discord.Forbidden:
                LOGGER.warning(
                    "Missing Read Message History permission in %s",
                    channel_id,
                )
            except discord.HTTPException:
                LOGGER.exception(
                    "Unable to scan recent messages in %s",
                    channel_id,
                )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(AutoDelete(bot))