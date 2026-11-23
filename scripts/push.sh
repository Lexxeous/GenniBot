#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ $# -ne 1 || ! $1 =~ ^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ]]; then
  echo "Usage: ./scripts/push.sh vMAJOR.MINOR.PATCH" >&2
  exit 1
fi
tag=$1
image=lexxeous/genni-bot
if [[ -n $(git status --porcelain --untracked-files=normal) ]]; then
  echo "Commit all release changes before pushing." >&2
  exit 1
fi
branch=$(git symbolic-ref --quiet --short HEAD) || { echo "Check out a branch before pushing." >&2; exit 1; }
revision=$(git rev-parse HEAD)
[[ $(git cat-file -t "refs/tags/$tag" 2>/dev/null || :) == tag ]] || { echo "Create an annotated Git tag $tag first." >&2; exit 1; }
[[ $(git rev-parse "refs/tags/$tag^{}") == "$revision" ]] || { echo "Tag $tag must point to HEAD." >&2; exit 1; }
for arch in amd64 arm64; do
  ref="$image:$tag-$arch"
  built_revision=$(docker image inspect --format '{{ index .Config.Labels "org.opencontainers.image.revision" }}' "$ref")
  built_version=$(docker image inspect --format '{{ index .Config.Labels "org.opencontainers.image.version" }}' "$ref")
  built_arch=$(docker image inspect --format '{{.Architecture}}' "$ref")
  [[ $built_revision == "$revision" && $built_version == "${tag#v}" && $built_arch == "$arch" ]] || { echo "Image $ref does not match this release; run ./scripts/build.sh $tag." >&2; exit 1; }
done
# Refuse to reuse a Git tag, and distinguish a missing tag from a network error.
if git ls-remote --exit-code --tags origin "refs/tags/$tag" >/dev/null; then
  echo "Remote Git tag $tag already exists; choose a new release version." >&2
  exit 1
else
  result=$?
  [[ $result == 2 ]] || { echo "Could not check remote Git tags." >&2; exit 1; }
fi
for arch in amd64 arm64; do docker push "$image:$tag-$arch"; done
for release_tag in "$tag" beta latest; do
  docker manifest create "$image:$release_tag" "$image:$tag-amd64" "$image:$tag-arm64"
  docker manifest push "$image:$release_tag"
done
git push --atomic origin "HEAD:refs/heads/$branch" "refs/tags/$tag:refs/tags/$tag"
printf 'Published %s:%s, :beta, and :latest; pushed Git branch %s and tag %s.\n' "$image" "$tag" "$branch" "$tag"
