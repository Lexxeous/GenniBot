# Changelog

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

# v0.3.0 (Planned)

- Plex monitoring
- Sonarr monitoring
- Radarr monitoring
- NZBGet monitoring
- Overseerr monitoring

---

# v0.4.0 (Planned)

- Docker monitoring
- UPS monitoring
- RAID health
- Disk usage
- GPU server status

---

# v0.5.0 (Planned)

## Added

- KingdomG MCP integration
- Homelab commands
- Wake-on-LAN
- Maintenance mode
- Service inventory