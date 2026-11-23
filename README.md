# GenniBot

A self-hosted Discord bot for homelab automation and server management.

---

## Requirements

- Python 3.12+
- Discord Bot Token
- Docker (recommended)
- Enable **Message Content Intent** for the bot in the Discord Developer Portal:
  open your application, select **Bot**, enable **Message Content Intent** under
  **Privileged Gateway Intents**, and save. The bot requests this intent to process
  messages for its cleanup features.

---

## Configuration

Environment Variables

| Variable | Description |
|----------|-------------|
| DISCORD_TOKEN_FILE | Optional secret file path inside the container (default `/run/secrets/discord-token`) |
| DISCORD_GUILD_ID | Development server |
| AUTO_DELETE_CHANNEL_IDS | Comma-separated channel IDs |
| AUTO_DELETE_BOT_USER_IDS | Allowed bot IDs |
| AUTO_DELETE_DELAY_SECONDS | Retention time |
| AUTO_DELETE_IGNORE_BOTS | Ignore all bots except allow-list |
| AUTO_DELETE_IGNORE_REACTIONS | Skip reacted messages |
| STATUS_CONFIG | Path to status config JSON data |
| LOG_LEVEL | Logging level, such as `INFO` |

`STATUS_CONFIG` defaults to `/app/data/status_config.json`. The former
`CONFIG_FILE` variable is not read; update any deployments that set it. The
variables supplied through Compose are strings, including boolean and numeric
values. The Discord token is read from the optional secret file first, or from
dashboard settings if the file does not exist. It is not read from an environment
variable. Saved dashboard settings take precedence over environment
values, including when a saved ID field is cleared.

---

## Local development and testing

Run the local development stack from the project root:

```bash
./scripts/dev.sh
```

The script creates the Git-ignored `compose.yml` from `compose.template.yml` if
needed, stops any running local stack, rebuilds the bot image, and recreates and
starts the bot and curl probe. Local data volumes are preserved. Set the Discord
guild, channel and bot user IDs in `compose.yml` or the dashboard. Settings
already saved in the local dashboard take precedence over Compose values.

For a Discord token, either save it in the dashboard or create the ignored file
`secrets/discord-token` containing only the token before running the script.
The Compose file mounts the local secrets directory read-only, creating it if needed;
all files in that directory are accessible to the bot, and the token file must be
readable by container UID 1001. The file takes precedence
over the dashboard token. If the file is absent, the saved dashboard token is used.
Restart using `./scripts/dev.sh` after changing the token or settings.

The Account page stores the administrator profile and optional photo in the
local database. Changing the password requires the current password and signs
out other sessions. Login sessions expire after 12 hours or a bot restart.

Open `http://127.0.0.1:8080/` and sign in with username `admin` and password
`test`. This account is created only by the local Compose initializer when its
database has no administrator. It is for local development only; production
requires first-run administrator setup and a stronger password. The local UI is
bound to loopback. Its data and probe use dedicated Docker volumes, not the
QNAP share or the production container's data.

The local bot can connect to Discord over the internet using a valid token and
the required Discord permissions and intents. It performs real actions: use a
separate test bot and test channels to avoid duplicate cleanup or interference
with the production bot.

Stop local containers with `docker compose -f compose.yml --profile probe down`.
The development volumes remain for the next run. To reset **all local test
data**, stop and remove the volumes with
`docker compose -f compose.yml --profile probe down --volumes`; the next start
recreates the `admin` / `test` account. This deletes the local settings and token.

For service checks, enter a test status configuration in the dashboard; an
invalid or missing service configuration disables service checks until fixed
and the bot restarted.

## Running on QNAP with Container Station

Copy `genni-bot.template.yml` to `genni-bot.yml` and customize the external
QNAP network, static IP address, data paths, and Discord IDs. The template's
`192.0.2.10` address and `qnet-static-example` network are examples; replace
them, including the address in the probe's command and healthcheck.
Confirm the address is available and the external network exists. The local
`genni-bot.yml` is ignored by Git. A separate internal network is not required.

The template references `lexxeous/genni-bot:latest`; publish the new image before
using that tag, or use `lexxeous/genni-bot:v0.2.2` after publishing it to pin
the release. `genni-bot:latest` alone does not identify your Docker Hub repository. Create the
configured data directory, copy a configured `status_config.json` there, and
make the directory writable by UID 1001 / GID 100. Paste your customized
`genni-bot.yml` into Container Station and create the application. Open the
chosen IP address in a browser and create your administrator username and
password immediately. Until that first account is created, anyone who can
reach the dashboard can create it.

Enter the Discord token in the dashboard settings and save, then restart the
container to connect. Alternatively, store the token in a local file on QNAP.
Create `/share/Docker/genni-bot/secrets/discord-token` (or the path chosen in
the template), containing only the token, and make it readable by container UID
1001 / GID 100. In the Compose YAML, uncomment both the `secrets` block under
`genni-bot` and the top-level `secrets` block, adjusting the host file path as
needed. Docker requires the configured source file to exist before starting the
application. The mounted file takes precedence over the dashboard token; if no
secret is mounted, the saved dashboard token is used. An empty or unreadable
secret reports an error instead of silently using the dashboard token. Restart
the container after changing either token. Existing settings from the earlier
`ui_settings.json` and the status JSON file are imported on first startup.
Saved dashboard settings override the YAML environment and take effect on
restart. The imported status configuration can be edited in the dashboard;
the original JSON file is retained as a migration source. A blank token field keeps the current token, which is never returned
to the browser. Settings, status configuration and the token are stored in `data/genni-bot.db`;
the administrator password is stored as a salted scrypt hash. The token is
stored unencrypted because the bot needs it to log in. Restrict access to the
data and backup folders. SQLite creates `-wal` and `-shm` files while active;
they may disappear after a clean shutdown. The backup takes a consistent SQLite
snapshot and also includes any existing legacy secrets directory. It requires
`python3` with SQLite support and `zip` on the QNAP.

HTTP sends login credentials and the token without encryption; use a trusted
network or an HTTPS reverse proxy. The proxy must preserve the original Host
header so the dashboard's same-origin checks work. The dashboard uses session cookies and temporarily blocks a client after repeated failed
logins; clients behind a proxy may share that limit. The initial administrator
setup is unauthenticated, so restrict access until the account is created.

The bot continues to schedule deletion for individual messages. It also scans
configured channels every 60 seconds for eligible older messages and reports
message counts from the latest completed scan. The manual button runs the same
scan. Pinned messages and configured bot/reaction exclusions are respected;
Discord history and message-management permissions are required. Scanning a
large history may take time and use Discord API requests. Counts are snapshots,
not live counters, and channels which cannot be scanned are reported as errors.

The dashboard defaults to dark mode. Its theme selector also offers Light and
Auto (follow the device setting); the choice is saved in the database. The
Services page can check the configured services on demand, using the active
status configuration.

The QNAP Compose file starts a small curl companion for a separate Discord
connection indicator and the dashboard's manual Discord check. Create the
configured data directory’s `probe` subdirectory and make it writable by UID
1001 / GID 100 before starting the application. The local development Compose
file keeps this companion in the optional `probe` profile.
The companion has access only to that shared probe directory, not the token or
database. Its check requests the bot's `/discord` endpoint, which reports the
bot's Discord gateway connection; it does not make a separate Discord API
request. Without the companion the bot's `/live` healthcheck still works, but
the manual companion check is unavailable. Health endpoints are reachable on
the shared network. An unhealthy healthcheck does not itself restart the
container.

The local Compose setup uses an isolated Docker volume for the probe. The QNAP
file uses its own absolute probe path and starts the companion by default. Compose profiles are optional services as described in
the [Docker documentation](https://docs.docker.com/compose/how-tos/profiles/).
The local `compose.yml` is intentionally ignored by Git; the portable file to
publish is `compose.template.yml`; `genni-bot.template.yml` is the sanitized QNAP example.

Before publishing an image, build it for the target CPU architecture, test the
new image and both first-run and upgrade paths on a non-production instance,
and review the image contents and version tag. Database files, tokens, backups,
and local configuration must never be included in the build or committed.

### Build and publish a release

Install Python 3 with `venv`, Docker Buildx with support for both `linux/amd64`
and `linux/arm64` (including emulation if needed), and sign in with `docker login`. These Linux
images run in Docker on Intel/AMD and Apple Silicon Macs, and on x64 or ARM64
Windows using Docker Desktop in Linux-container mode. They are not native Windows
container images.
Review the changes, commit them on the release branch, then run:

```bash
./scripts/build.sh v0.2.2
git tag -a v0.2.2 -m "Release v0.2.2"
./scripts/push.sh v0.2.2
```

Both scripts require an explicit semantic version tag and a clean working tree.
The build installs dependencies in a temporary environment, runs lint and tests,
and builds a local image for each architecture from the committed source, with the
source revision recorded. Each image is tagged with the version, `beta`, and
`latest`, with an architecture suffix (for example, `v0.2.2-amd64`,
`beta-amd64`, and `latest-amd64`). Ignored local files are excluded from the
build context. The development script uses its separate `genni-bot:dev` image.
The push checks both images against the tagged commit, publishes the architecture
images and multi-architecture version, `beta`, and `latest` tags to Docker Hub,
then atomically pushes the current branch and annotated tag to `origin`. Each beta
release updates both `beta` and `latest` to that release.

Publishing to two services cannot be atomic: if a Docker or Git push fails, some
image tags may already exist. Check Docker Hub for existing version tags before
publishing, and check Docker Hub and GitHub before retrying after a failure. Test the
published image and database upgrade on a separate instance before production use.
The scripts do not deploy or restart any container.

## Logs

View logs in Container Station or run:

```bash
docker logs -f genni-bot
```

---

## Project Structure

```
app/
    bot.py
    dashboard.py
    dashboard.html
    setup.html
    login.html
    store.py
    cogs/
        auto_delete.py
        server_status.py
        moderation.py
        reminders.py
        docker_status.py
        maintenance.py
        media_commands.py
```

Only `auto_delete` and `server_status` are currently loaded; the other cog
files are placeholders or future work.

---

## Current features (v0.2.2)

- Automatic and scheduled cleanup of configured Discord channels, with a manual
  cleanup pass and message counts in the dashboard.
- `/status` and on-demand dashboard checks for configured HTTP services.
- Dashboard setup, styled login, account profile and photo, password changes,
  logout, settings, themes, and SQLite persistence for settings and credentials.
- Optional lightweight curl companion for checking the bot’s Discord connection.

## Roadmap

Plans are subject to change; version numbers describe intended milestones.

### v0.3.0 — Status and media improvements

- Media-service integrations beyond the existing HTTP availability checks.
- Automatic status board, scheduled reports, and change notifications.
- Detailed status, latency reporting, and uptime tracking.

### v0.4.0 — Homelab monitoring

- Docker container, disk, RAID, UPS, GPU, QNAP, and backup monitoring.

### v0.5.0 — Homelab integrations

- KingdomG MCP integration, service inventory, homelab commands, and Wake-on-LAN.
- Maintenance mode, reminders, Minecraft support, and remote administration.

---

Licensed under the MIT License.
