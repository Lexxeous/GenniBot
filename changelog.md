# Changelog

## v0.2.2

- Added a styled login, administrator account profile and photo, password changes, and logout.
- Updated dashboard navigation, themes, branding, and monitored channel names.
- Restored optional Discord token file support with precedence over dashboard settings.
- Added local development and versioned multi-architecture release scripts; beta
  releases publish the version, `beta`, and `latest` tags.
- Improved persistence, dashboard security, and release checks.

## v0.2.1 (Beta)

### Added

- Web dashboard with first-run administrator setup, authentication, dark/light/auto
  themes, cleanup status, message counts, and manual cleanup and service checks.
- SQLite storage for settings, the Discord token, service configuration, and a
  salted administrator password hash.
- Periodic cleanup scans and an optional lightweight curl companion for checking
  the bot's Discord connection.
- Portable and sanitized QNAP Compose templates and dashboard recovery when the
  service configuration is invalid.

### Changed

- Dashboard settings override environment defaults; Discord tokens are entered
  through the dashboard and are no longer read from mounted secret files.
- The bot listens on port 80 as an unprivileged user. Runtime data and private
  deployment files are excluded from Git and the Docker build context.
- Added login throttling, security response headers, configuration validation,
  and pinned direct Python dependencies.
- The QNAP backup script takes a consistent SQLite snapshot and includes legacy
  secrets when present.

---

## v0.2.0 (Beta)

### Added

- `/status` slash command
- JSON-based status configuration
- Concurrent asynchronous health checks
- Public service aggregation
- Discord embed status output
- Configurable HTTP status validation
- Support for:
  - Plex
  - Seerr
  - Requestrr
  - Radarr
  - Sonarr
  - Animatrr
  - NZBGet

### Changed

- Service monitoring moved into dedicated `server_status` cog.
- Status configuration externalized into JSON.
- Removed hardcoded service definitions.

---

## v0.1.0 (Beta)

Initial beta release.

### Added

- Automatic message deletion.
- Configurable delete delay.
- Multiple monitored channels.
- Ignore pinned messages.
- Ignore reactions.
- Ignore selected bots.
- Docker deployment.
- Docker health checks.
- Discord secret management.

---

# Future plans

## v0.3.0 — Status and media improvements

- Media-service integrations beyond existing HTTP availability checks.
- Automatic status boards, scheduled reports, change notifications, detailed
  status, latency reporting, and uptime tracking.

## v0.4.0 — Homelab monitoring

- Docker, UPS, RAID, disk, GPU, QNAP, and backup monitoring.

## v0.5.0 — Homelab integrations

- KingdomG MCP integration, service inventory, homelab commands, Wake-on-LAN,
  maintenance mode, reminders, Minecraft support, and remote administration.
