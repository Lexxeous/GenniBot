#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
  printf '%s\n' 'Docker and the Docker Compose plugin are required.' >&2
  exit 1
fi
if [[ ! -f compose.yml ]]; then
  cp compose.template.yml compose.yml
  printf '%s\n' 'Created compose.yml from the development template. Set your Discord IDs in it or in dashboard settings.'
fi

compose=(docker compose --project-directory "$PWD" -f compose.yml)
if [[ -e secrets/discord-token ]]; then
  if [[ ! -f secrets/discord-token || ! -r secrets/discord-token || ! -s secrets/discord-token ]]; then
    printf '%s\n' 'secrets/discord-token must be a readable, nonempty file.' >&2
    exit 1
  fi
  printf '%s\n' 'Using the local Discord token secret file.'
else
  printf '%s\n' 'No local token file found; use the Discord token saved in dashboard settings.'
fi

"${compose[@]}" --profile probe stop
"${compose[@]}" --profile probe build genni-bot
"${compose[@]}" --profile probe up -d --force-recreate
printf '%s\n' 'Open http://127.0.0.1:8080/ (initial local login: admin / test).'
printf '%s\n' 'Existing dashboard settings take precedence over Compose environment values.'
