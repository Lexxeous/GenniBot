from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands


LOGGER = logging.getLogger("genni-bot.server-status")


def load_config(raw_saved: str = "") -> dict[str, Any]:
    config_path = Path(
        os.getenv(
            "STATUS_CONFIG",
            "/app/data/status_config.json",
        )
    )

    try:
        raw_config = raw_saved or config_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(
            f"Unable to read configuration file: {config_path}"
        ) from exc

    try:
        config = json.loads(raw_config)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"Invalid JSON in configuration file {config_path}: "
            f"line {exc.lineno}, column {exc.colno}"
        ) from exc

    validate_config(config)

    return config


def validate_config(config: dict[str, Any]) -> None:
    if not isinstance(config, dict):
        raise RuntimeError("Configuration must be a JSON object")
    required_sections = {
        "settings",
        "services",
        "public_status",
    }

    missing_sections = required_sections - config.keys()

    if missing_sections:
        missing = ", ".join(sorted(missing_sections))
        raise RuntimeError(
            f"Configuration is missing required sections: {missing}"
        )

    if not isinstance(config["settings"], dict):
        raise RuntimeError("'settings' must be a JSON object")

    if not isinstance(config["services"], dict):
        raise RuntimeError("'services' must be a JSON object")

    if not isinstance(config["public_status"], list):
        raise RuntimeError("'public_status' must be a JSON array")

    services = config["services"]
    timeout = config["settings"].get("timeout_seconds", 5)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 < timeout <= 300:
        raise RuntimeError("timeout_seconds must be a number between 0 and 300")

    for service_id, service in services.items():
        if not isinstance(service, dict):
            raise RuntimeError(
                f"Service {service_id!r} must be a JSON object"
            )

        for required_key in (
            "display_name",
            "technical_name",
            "url",
            "expected_statuses",
            "enabled",
        ):
            if required_key not in service:
                raise RuntimeError(
                    f"Service {service_id!r} is missing "
                    f"{required_key!r}"
                )

        if any(not isinstance(service[key], str) or not service[key].strip() for key in ("display_name", "technical_name", "url")):
            raise RuntimeError(f"Service {service_id!r} names and URL must be nonempty strings")
        try:
            url = urlsplit(service["url"])
            if url.scheme not in ("http", "https") or not url.hostname or url.username is not None or url.password is not None:
                raise ValueError
            _ = url.port
        except ValueError:
            raise RuntimeError(f"Service {service_id!r} must have a valid HTTP(S) URL without credentials") from None
        if not isinstance(service["enabled"], bool):
            raise RuntimeError(f"Service {service_id!r} enabled must be a boolean")
        if (not isinstance(service["expected_statuses"], list) or not service["expected_statuses"]
                or any(isinstance(code, bool) or not isinstance(code, int) or not 100 <= code <= 599 for code in service["expected_statuses"])):
            raise RuntimeError(
                f"Service {service_id!r} expected_statuses "
                "must be a nonempty array of HTTP status codes"
            )

    for public_group in config["public_status"]:
        if not isinstance(public_group, dict):
            raise RuntimeError(
                "Each public_status entry must be a JSON object"
            )

        name = public_group.get("name")
        mode = public_group.get("mode")
        service_ids = public_group.get("services")

        if not isinstance(name, str) or not name.strip():
            raise RuntimeError(
                "Each public_status entry requires a name"
            )

        if mode not in ("all", "any"):
            raise RuntimeError(
                f"Public status group {name!r} must use "
                "'all' or 'any'"
            )

        if not isinstance(service_ids, list) or not service_ids or any(not isinstance(item, str) for item in service_ids):
            raise RuntimeError(
                f"Public status group {name!r} requires "
                "at least one service"
            )

        unknown_services = [
            service_id
            for service_id in service_ids
            if service_id not in services
        ]

        if unknown_services:
            unknown = ", ".join(unknown_services)
            raise RuntimeError(
                f"Public status group {name!r} references "
                f"unknown services: {unknown}"
            )


class ServerStatus(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.config = load_config(bot.store.status_config())
        self.settings = self.config["settings"]
        self.services = self.config["services"]
        self.public_status = self.config["public_status"]

        self.timeout_seconds = float(
            self.settings.get("timeout_seconds", 5)
        )

        enabled_services = sum(
            1
            for service in self.services.values()
            if service["enabled"]
        )

        LOGGER.info(
            "Loaded status configuration with %s enabled service(s) "
            "and %s public status group(s)",
            enabled_services,
            len(self.public_status),
        )

    async def check_service(
        self,
        service_id: str,
        service: dict[str, Any],
        session: aiohttp.ClientSession,
    ) -> dict[str, Any]:
        start_time = time.perf_counter()

        result: dict[str, Any] = {
            "service_id": service_id,
            "online": False,
            "status_code": None,
            "response_ms": None,
            "error": None,
        }

        if not service.get("enabled", True):
            result["error"] = "disabled"
            return result

        try:
            async with session.get(
                service["url"],
                allow_redirects=True,
            ) as response:
                elapsed = time.perf_counter() - start_time
                response_ms = round(elapsed * 1000)

                expected_statuses = set(
                    service["expected_statuses"]
                )

                result["status_code"] = response.status
                result["response_ms"] = response_ms
                result["online"] = (
                    response.status in expected_statuses
                )

                if not result["online"]:
                    result["error"] = (
                        f"unexpected HTTP status {response.status}"
                    )

        except asyncio.TimeoutError:
            elapsed = time.perf_counter() - start_time
            result["response_ms"] = round(elapsed * 1000)
            result["error"] = "timeout"

        except aiohttp.ClientError as exc:
            elapsed = time.perf_counter() - start_time
            result["response_ms"] = round(elapsed * 1000)
            result["error"] = exc.__class__.__name__

        except Exception:
            LOGGER.exception(
                "Unexpected error while checking service %s",
                service_id,
            )
            result["error"] = "unexpected error"

        return result

    async def check_all_services(
        self,
    ) -> dict[str, dict[str, Any]]:
        timeout = aiohttp.ClientTimeout(
            total=self.timeout_seconds
        )

        connector = aiohttp.TCPConnector(
            family=0,
        )

        async with aiohttp.ClientSession(
            timeout=timeout,
            connector=connector,
        ) as session:
            tasks = {
                service_id: asyncio.create_task(
                    self.check_service(
                        service_id,
                        service,
                        session,
                    )
                )
                for service_id, service in self.services.items()
                if service.get("enabled", True)
            }

            results = await asyncio.gather(
                *tasks.values()
            )

        return {
            result["service_id"]: result
            for result in results
        }

    def build_public_statuses(
        self,
        results: dict[str, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        public_results: list[dict[str, Any]] = []

        for group in self.public_status:
            service_results = [
                results.get(service_id)
                for service_id in group["services"]
            ]

            online_values = [
                result is not None and result["online"]
                for result in service_results
            ]

            if group["mode"] == "all":
                online = all(online_values)
            else:
                online = any(online_values)

            response_times = [
                result["response_ms"]
                for result in service_results
                if result is not None
                and result["response_ms"] is not None
            ]

            public_results.append(
                {
                    "name": group["name"],
                    "online": online,
                    "response_ms": (
                        max(response_times)
                        if response_times
                        else None
                    ),
                }
            )

        return public_results

    def build_public_embed(
        self,
        public_results: list[dict[str, Any]],
    ) -> discord.Embed:
        all_online = all(
            result["online"]
            for result in public_results
        )

        embed = discord.Embed(
            title="KingdomG Service Status",
            description=(
                "All services are operating normally."
                if all_online
                else "One or more services are unavailable."
            ),
            color=(
                discord.Color.green()
                if all_online
                else discord.Color.red()
            ),
            timestamp=discord.utils.utcnow(),
        )

        lines = []

        for result in public_results:
            icon = "🟢" if result["online"] else "🔴"
            state = "Online" if result["online"] else "Offline"

            lines.append(
                f"{icon} **{result['name']}**: {state}"
            )

        embed.add_field(
            name="Services",
            value="\n".join(lines),
            inline=False,
        )

        embed.set_footer(
            text="Live status checked by GenniBot"
        )

        return embed

    @app_commands.command(
        name="status",
        description="Check the current status of KingdomG services.",
    )
    async def status(
        self,
        interaction: discord.Interaction,
    ) -> None:
        await interaction.response.defer(
            ephemeral=True,
            thinking=True,
        )

        results = await self.check_all_services()
        public_results = self.build_public_statuses(results)
        embed = self.build_public_embed(public_results)

        await interaction.followup.send(
            embed=embed,
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ServerStatus(bot))
