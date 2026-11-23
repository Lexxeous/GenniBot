#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ $# -ne 1 || ! $1 =~ ^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ]]; then
  echo "Usage: ./scripts/build.sh vMAJOR.MINOR.PATCH" >&2
  exit 1
fi
tag=$1
if [[ -n $(git status --porcelain --untracked-files=normal) ]]; then
  echo "Commit all release changes before building so the image matches its source revision." >&2
  exit 1
fi
revision=$(git rev-parse HEAD)
tmp_dir=$(mktemp -d "${TMPDIR:-/tmp}/gennibot-build.XXXXXX")
trap 'rm -rf "$tmp_dir"' EXIT
mkdir "$tmp_dir/source"
git archive "$revision" | tar -x -C "$tmp_dir/source"
python3 -m venv "$tmp_dir/venv"
"$tmp_dir/venv/bin/python" -m pip install -r requirements.txt 'ruff==0.11.13'
"$tmp_dir/venv/bin/ruff" check --select E9,F63,F7,F82 app tests
"$tmp_dir/venv/bin/python" -m unittest discover -s tests -v

for arch in amd64 arm64; do
  docker buildx build --platform "linux/$arch" --load \
    --build-arg "VERSION=${tag#v}" \
    --label "org.opencontainers.image.revision=$revision" \
    --tag "lexxeous/genni-bot:${tag}-${arch}" \
    --tag "lexxeous/genni-bot:beta-${arch}" \
    --tag "lexxeous/genni-bot:latest-${arch}" "$tmp_dir/source"
done
printf 'Built release %s for amd64 and arm64 at commit %s.\n' "$tag" "$revision"
