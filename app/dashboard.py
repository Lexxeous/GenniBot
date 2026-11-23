from __future__ import annotations

import base64
import binascii
import asyncio
import os
import secrets
import sqlite3
import time
from collections import OrderedDict
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import web


def register_dashboard(app, bot, store, keys):
    probe_lock = asyncio.Lock()
    failures = OrderedDict()
    sessions = {}

    def add_security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    @web.middleware
    async def security_headers(request, handler):
        try:
            response = await handler(request)
        except web.HTTPException as exc:
            add_security_headers(exc)
            raise
        return add_security_headers(response)

    app.middlewares.append(security_headers)

    @web.middleware
    async def authenticate(request, handler):
        if request.method == "GET" and request.path in ("/live", "/discord", "/favicon.png"):
            return await handler(request)
        if request.method != "GET":
            origin = request.headers.get("Origin", "")
            if not origin or urlsplit(origin).netloc != request.host or request.content_type != "application/json":
                raise web.HTTPForbidden(text="Invalid request origin or content type")
        has_admin = store.has_admin()
        if request.path == "/" or (request.path == "/api/setup" and not has_admin) or (request.path == "/api/login" and has_admin):
            return await handler(request)
        if request.path == "/api/setup" and has_admin:
            raise web.HTTPForbidden(text="Administrator already configured")
        token = request.cookies.get("genni_session", "")
        if not token or sessions.get(token, 0) <= time.monotonic():
            sessions.pop(token, None)
            raise web.HTTPUnauthorized(text="Please log in")
        return await handler(request)

    app.middlewares.append(authenticate)

    async def index(request):
        token = request.cookies.get("genni_session", "")
        name = "setup.html" if not store.has_admin() else "dashboard.html" if token and sessions.get(token, 0) > time.monotonic() else "login.html"
        return web.FileResponse(Path(__file__).with_name(name), headers={"Cache-Control": "no-store"})

    async def favicon(request):
        return web.FileResponse(Path(__file__).with_name("kingdomg-logo.png"))

    async def setup(request):
        try:
            data = await request.json()
            username, password = data.get("username", ""), data.get("password", "")
            if not isinstance(username, str) or not isinstance(password, str) or not username.strip() or ":" in username or len(username) > 128 or not 12 <= len(password) <= 256:
                raise ValueError("Enter a username without ':' and a password of 12–256 characters")
            store.create_admin(username.strip(), password)
        except (ValueError, TypeError, AttributeError, sqlite3.IntegrityError) as exc:
            raise web.HTTPBadRequest(text=str(exc))
        return web.json_response({"created": True})

    async def login(request):
        address = request.remote or "unknown"
        now = time.monotonic()
        attempts, blocked_until = failures.get(address, (0, 0))
        if blocked_until > now:
            raise web.HTTPTooManyRequests(text="Too many failed login attempts; try again in a minute")
        if blocked_until:
            attempts = 0
        try:
            data = await request.json()
            username, password = data.get("username", ""), data.get("password", "")
            valid = isinstance(username, str) and isinstance(password, str) and len(username) <= 128 and len(password) <= 256 and store.authenticate(username, password)
        except (ValueError, TypeError, AttributeError):
            valid = False
        if not valid:
            attempts += 1
            failures[address] = (attempts, now + 60 if attempts >= 5 else 0)
            failures.move_to_end(address)
            if len(failures) > 1024:
                failures.popitem(last=False)
            raise web.HTTPUnauthorized(text="Incorrect username or password")
        failures.pop(address, None)
        for key, expiry in list(sessions.items()):
            if expiry <= now:
                sessions.pop(key, None)
        if len(sessions) >= 128:
            sessions.pop(next(iter(sessions)))
        token = secrets.token_urlsafe(32)
        sessions[token] = now + 12 * 60 * 60
        response = web.json_response({"logged_in": True})
        response.set_cookie("genni_session", token, httponly=True, secure=request.secure, samesite="Strict", max_age=12 * 60 * 60, path="/")
        return response

    async def logout(request):
        sessions.pop(request.cookies.get("genni_session", ""), None)
        response = web.json_response({"logged_out": True})
        response.del_cookie("genni_session", path="/")
        return response

    async def account(request):
        return web.json_response(store.profile())

    async def account_photo(request):
        photo = store.photo()
        if not photo:
            raise web.HTTPNotFound()
        return web.Response(body=photo[0], content_type=photo[1])

    async def save_account(request):
        try:
            data = await request.json()
            if not isinstance(data, dict):
                raise ValueError("Invalid account details")
            first, last, email = (data.get(key, "").strip() for key in ("first_name", "last_name", "email"))
            if any(len(value) > 254 for value in (first, last, email)) or (email and ("@" not in email or "\n" in email or "\r" in email)):
                raise ValueError("Invalid account details")
            password = data.get("new_password", "")
            if not isinstance(password, str):
                raise ValueError("Invalid password")
            if password:
                current = data.get("current_password", "")
                if not isinstance(current, str) or len(current) > 256 or not store.authenticate(store.profile()['username'], current):
                    raise ValueError("Current password is incorrect")
                if not 12 <= len(password) <= 256:
                    raise ValueError("New password must be 12–256 characters")
            photo = None
            photo_type = None
            encoded = data.get("photo", "")
            if encoded:
                if not isinstance(encoded, str) or len(encoded) > 1400000:
                    raise ValueError("Photo must be smaller than 1 MB")
                prefix, payload = encoded.split(",", 1)
                types = {"data:image/png;base64": ("image/png", b"\x89PNG\r\n\x1a\n"), "data:image/jpeg;base64": ("image/jpeg", b"\xff\xd8\xff"), "data:image/gif;base64": ("image/gif", b"GIF8"), "data:image/webp;base64": ("image/webp", b"RIFF")}
                if prefix not in types:
                    raise ValueError("Use a PNG, JPEG, GIF, or WebP image")
                photo_type, magic = types[prefix]
                photo = base64.b64decode(payload, validate=True)
                if len(photo) > 1048576 or not photo.startswith(magic) or (photo_type == "image/webp" and photo[8:12] != b"WEBP"):
                    raise ValueError("Invalid image or image larger than 1 MB")
            remove = data.get("remove_photo", False)
            if not isinstance(remove, bool):
                raise ValueError("Invalid photo option")
            store.save_profile(first, last, email, photo, photo_type, remove, password)
            if password:
                current_token = request.cookies.get("genni_session", "")
                for token in list(sessions):
                    if token != current_token:
                        sessions.pop(token, None)
        except (ValueError, TypeError, AttributeError, binascii.Error) as exc:
            raise web.HTTPBadRequest(text=str(exc))
        return web.json_response(store.profile())

    async def status(request):
        cog = bot.get_cog("AutoDelete")
        try:
            token, token_source = store.token_source()
        except (OSError, UnicodeError, ValueError):
            token, token_source = "", "file_error"
        return web.json_response({"connected": bot.discord_connected, "counts": cog.counts if cog else {},
            "channel_names": cog.channel_names if cog else {},
            "last": cog.last_pass.isoformat() if cog and cog.last_pass else None,
            "next": cog.next_pass.isoformat() if cog and cog.next_pass else None,
            "error": cog.pass_error if cog else None, "settings": store.get_settings(),
            "token_set": bool(token), "token_source": token_source, "status_config_json": store.status_config(),
            "theme": store.ui_theme()})

    async def theme(request):
        data = await request.json()
        if not isinstance(data, dict) or data.get("theme") not in ("dark", "light", "auto"):
            raise web.HTTPBadRequest(text="Invalid theme")
        store.set_ui_theme(data["theme"])
        return web.json_response({"saved": True})

    async def services(request):
        cog = bot.get_cog("ServerStatus")
        if not cog:
            raise web.HTTPServiceUnavailable(text="Service checks are unavailable until Discord connects and the status configuration loads.")
        results = await cog.check_all_services()
        return web.json_response({"services": [
            {**result, "name": cog.services[service_id].get("display_name", service_id)}
            for service_id, result in results.items()
        ]})

    async def discord_probe(request):
        directory = Path(os.getenv("GENNI_PROBE_DIR", "/app/data/probe"))
        if not directory.is_dir():
            raise web.HTTPServiceUnavailable(text="Probe directory unavailable. Enable and configure the optional curl companion.")
        async with probe_lock:
            request_id = secrets.token_hex(16)
            try:
                temporary = directory / ("request." + request_id)
                temporary.write_text(request_id, encoding="ascii")
                temporary.replace(directory / "request")
                for _ in range(80):
                    await asyncio.sleep(0.1)
                    try:
                        result_id, code = (directory / "result").read_text(encoding="ascii").strip().split(":", 1)
                    except (FileNotFoundError, ValueError):
                        continue
                    if result_id == request_id:
                        return web.json_response({"connected": code == "200", "http_status": code})
            except OSError as exc:
                raise web.HTTPServiceUnavailable(text="Cannot access the curl companion's probe directory") from exc
            raise web.HTTPServiceUnavailable(text="Curl companion did not respond. Check that the probe profile is running.")

    async def cleanup(request):
        cog = bot.get_cog("AutoDelete")
        if not cog or not bot.is_ready():
            raise web.HTTPServiceUnavailable(text="Discord is not connected")
        if cog.pass_lock.locked():
            raise web.HTTPConflict(text="A cleanup pass is already running")
        await cog.cleanup_pass()
        return web.json_response({"error": cog.pass_error})

    async def save(request):
        try:
            data = await request.json()
            if not isinstance(data, dict) or set(data) != set(keys) | {"DISCORD_TOKEN", "STATUS_CONFIG_JSON"} or any(not isinstance(v, str) or len(v) > (65536 if k == "STATUS_CONFIG_JSON" else 1024) for k, v in data.items()):
                raise ValueError("All settings must be strings")
            token = data.pop("DISCORD_TOKEN").strip()
            status_config = data.pop("STATUS_CONFIG_JSON").strip()
            if status_config:
                import json
                from cogs.server_status import validate_config
                config = json.loads(status_config)
                if not isinstance(config, dict):
                    raise ValueError("Status configuration must be a JSON object")
                validate_config(config)
            if data["LOG_LEVEL"].upper() not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
                raise ValueError("Invalid log level")
            for key in ("AUTO_DELETE_CHANNEL_IDS", "AUTO_DELETE_BOT_USER_IDS"):
                if any(not part.strip().isdigit() for part in data[key].split(",") if part.strip()):
                    raise ValueError(f"Invalid ID in {key}")
            if data["DISCORD_GUILD_ID"] and not data["DISCORD_GUILD_ID"].isdigit():
                raise ValueError("DISCORD_GUILD_ID must be a single ID")
            for key in ("AUTO_DELETE_IGNORE_BOTS", "AUTO_DELETE_IGNORE_REACTIONS"):
                if data[key].lower() not in ("true", "false"):
                    raise ValueError(f"{key} must be true or false")
            if int(data["AUTO_DELETE_DELAY_SECONDS"]) < 10:
                raise ValueError("Delay must be at least 10 seconds")
            if not data["STATUS_CONFIG"].startswith("/app/data/") or ".." in data["STATUS_CONFIG"].split("/"):
                raise ValueError("Status config must remain inside /app/data")
            store.save(data, token, status_config)
        except (ValueError, TypeError, AttributeError, RuntimeError, sqlite3.Error) as exc:
            raise web.HTTPBadRequest(text=str(exc))
        return web.json_response({"saved": True})

    app.router.add_get("/", index)
    app.router.add_get("/favicon.png", favicon)
    app.router.add_post("/api/setup", setup)
    app.router.add_post("/api/login", login)
    app.router.add_post("/api/logout", logout)
    app.router.add_get("/api/account", account)
    app.router.add_get("/api/account/photo", account_photo)
    app.router.add_post("/api/account", save_account)
    app.router.add_get("/api/status", status)
    app.router.add_post("/api/cleanup", cleanup)
    app.router.add_post("/api/check-services", services)
    app.router.add_post("/api/check-discord", discord_probe)
    app.router.add_post("/api/theme", theme)
    app.router.add_post("/api/settings", save)
