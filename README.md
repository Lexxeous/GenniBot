# GenniBot

A self-hosted Discord bot for homelab automation and server management.

## Current Features

### v0.2.0

- Automatic message cleanup
    - Deletes messages after a configurable delay
    - Can monitor multiple channels
    - Can ignore pinned messages
    - Can ignore reactions
    - Can ignore bots except selected bot IDs
    - Automatically deletes Requestrr request confirmations

- Service Status
    - `/status` slash command
    - Human-friendly service categories
    - Concurrent HTTP health checks
    - JSON-driven configuration
    - Automatic status aggregation
    - Configurable health endpoints
    - Discord embeds

## Planned

### v0.3

- Automatic announcement status board
- Daily scheduled status report
- Change detection notifications
- Detailed `/status detailed`
- Latency reporting
- Uptime tracking

### Future

- Docker container monitoring
- Disk usage
- UPS status
- GPU status
- QNAP monitoring
- Backup monitoring
- Minecraft server support
- Custom reminders
- Maintenance mode
- Remote administration

---

## Requirements

- Python 3.12+
- Discord Bot Token
- Docker (recommended)

---

## Configuration

Environment Variables

| Variable | Description |
|----------|-------------|
| DISCORD_TOKEN_FILE | Secret containing Discord token |
| DISCORD_GUILD_ID | Development server |
| AUTO_DELETE_CHANNEL_IDS | Comma-separated channel IDs |
| AUTO_DELETE_BOT_USER_IDS | Allowed bot IDs |
| AUTO_DELETE_DELAY_SECONDS | Retention time |
| AUTO_DELETE_IGNORE_BOTS | Ignore all bots except allow-list |
| AUTO_DELETE_IGNORE_REACTIONS | Skip reacted messages |
| STATUS_CONFIG | Path to status config JSON data |

---

## Running

```bash
docker compose down
docker compose build
docker compose up -d
```

View logs

```bash
docker logs -f genni-bot
```

---

## Project Structure

```
app/
    bot.py
    cogs/
        auto_delete.py
        server_status.py
        moderation.py
        reminders.py
        docker_status.py
        maintenance.py
        media_commands.py
```

---

## Roadmap

- v0.1.0 Auto-delete
- v0.2.0 Service status
- v0.3.0 Media integration
- v0.4.0 Homelab monitoring
- v0.5.0 KingdomG MCP integration

---

Licensed under the MIT License.