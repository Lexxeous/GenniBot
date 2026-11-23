"""Persistent dashboard settings and administrator credentials."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
from pathlib import Path

KEYS = ("LOG_LEVEL", "DISCORD_GUILD_ID", "AUTO_DELETE_CHANNEL_IDS",
        "AUTO_DELETE_BOT_USER_IDS", "AUTO_DELETE_IGNORE_BOTS",
        "AUTO_DELETE_IGNORE_REACTIONS", "AUTO_DELETE_DELAY_SECONDS", "STATUS_CONFIG")


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        os.umask(0o077)
        self.db = sqlite3.connect(path)
        os.chmod(path, 0o600)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS admin (id INTEGER PRIMARY KEY CHECK(id=1), username TEXT NOT NULL, salt BLOB NOT NULL, password_hash BLOB NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS admin_profile (id INTEGER PRIMARY KEY CHECK(id=1), first_name TEXT NOT NULL DEFAULT '', last_name TEXT NOT NULL DEFAULT '', email TEXT NOT NULL DEFAULT '', photo BLOB, photo_type TEXT)")
        self.db.commit()
        # Import settings saved by the earlier dashboard once, without overriding DB values.
        legacy = path.parent / "ui_settings.json"
        if legacy.exists():
            values = json.loads(legacy.read_text(encoding="utf-8"))
            with self.db:
                self.db.executemany("INSERT OR IGNORE INTO settings VALUES (?, ?)",
                                    [(k, v) for k, v in values.items() if k in KEYS and isinstance(v, str)])

    def get_settings(self):
        values = dict(self.db.execute("SELECT key, value FROM settings"))
        return {key: values.get(key, os.getenv(key, "")) for key in KEYS}

    def has_setting(self, key):
        return self.db.execute("SELECT 1 FROM settings WHERE key=?", (key,)).fetchone() is not None

    def status_config(self):
        row = self.db.execute("SELECT value FROM settings WHERE key='STATUS_CONFIG_JSON'").fetchone()
        return row[0] if row else ""

    def import_status_config(self, path):
        if not self.status_config() and Path(path).is_file():
            try:
                raw = Path(path).read_text(encoding="utf-8")
                json.loads(raw)
            except (OSError, json.JSONDecodeError, UnicodeError):
                # Leave the dashboard available so the administrator can fix it.
                return
            with self.db:
                self.db.execute("INSERT OR IGNORE INTO settings VALUES ('STATUS_CONFIG_JSON', ?)", (raw,))

    def token_source(self):
        path = Path(os.getenv("DISCORD_TOKEN_FILE", "/run/secrets/discord-token"))
        try:
            value = path.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            row = self.db.execute("SELECT value FROM settings WHERE key='DISCORD_TOKEN'").fetchone()
            return (row[0], "settings") if row and row[0] else ("", "none")
        if not value:
            raise ValueError("Discord token secret file is empty")
        return value, "file"

    def token(self):
        return self.token_source()[0]

    def ui_theme(self):
        row = self.db.execute("SELECT value FROM settings WHERE key='UI_THEME'").fetchone()
        return row[0] if row and row[0] in ("dark", "light", "auto") else "dark"

    def set_ui_theme(self, theme):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO settings VALUES ('UI_THEME', ?)", (theme,))

    def save(self, values, token, status_config=""):
        with self.db:
            self.db.executemany("INSERT OR REPLACE INTO settings VALUES (?, ?)", values.items())
            if status_config:
                self.db.execute("INSERT OR REPLACE INTO settings VALUES ('STATUS_CONFIG_JSON', ?)", (status_config,))
            if token:
                self.db.execute("INSERT OR REPLACE INTO settings VALUES ('DISCORD_TOKEN', ?)", (token,))

    def has_admin(self):
        return self.db.execute("SELECT 1 FROM admin WHERE id=1").fetchone() is not None

    def create_admin(self, username, password):
        salt = secrets.token_bytes(16)
        hashed = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)
        with self.db:
            self.db.execute("INSERT INTO admin VALUES (1, ?, ?, ?)", (username, salt, hashed))

    def authenticate(self, username, password):
        row = self.db.execute("SELECT username, salt, password_hash FROM admin WHERE id=1").fetchone()
        if not row:
            return False
        hashed = hashlib.scrypt(password.encode(), salt=row[1], n=16384, r=8, p=1)
        return hmac.compare_digest(username.encode(), row[0].encode()) and hmac.compare_digest(hashed, row[2])

    def profile(self):
        row = self.db.execute("SELECT first_name, last_name, email, photo IS NOT NULL FROM admin_profile WHERE id=1").fetchone()
        username = self.db.execute("SELECT username FROM admin WHERE id=1").fetchone()[0]
        return dict(zip(('first_name', 'last_name', 'email', 'has_photo'), row or ('', '', '', False))) | {'username': username}

    def photo(self):
        return self.db.execute("SELECT photo, photo_type FROM admin_profile WHERE id=1 AND photo IS NOT NULL").fetchone()

    def save_profile(self, first_name, last_name, email, photo=None, photo_type=None, remove_photo=False, password=None):
        with self.db:
            self.db.execute("INSERT INTO admin_profile (id, first_name, last_name, email) VALUES (1, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET first_name=excluded.first_name, last_name=excluded.last_name, email=excluded.email", (first_name, last_name, email))
            if photo is not None or remove_photo:
                self.db.execute("UPDATE admin_profile SET photo=?, photo_type=? WHERE id=1", (photo, photo_type))
            if password:
                salt = secrets.token_bytes(16)
                hashed = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)
                self.db.execute("UPDATE admin SET salt=?, password_hash=? WHERE id=1", (salt, hashed))
