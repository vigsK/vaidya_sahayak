#!/usr/bin/env bash
# Runs on the server, called by the deploy job in .github/workflows/backend.yml:
#
#   echo <registry token> | bash /opt/vaidya-sahayak/remote-deploy.sh <git sha> <github user>
#
# Pulls that commit's image, restarts the API on it, and waits for /health/ready. If the new version
# doesn't come up, it goes back to the previous one and fails the job. Note: restarting the API drops
# any call in progress (live calls are kept in memory); reminders and dose timers are re-armed from the
# database at startup.
set -euo pipefail
cd /opt/vaidya-sahayak

TAG="${1:?usage: remote-deploy.sh <tag> <registry user>}"
REGISTRY_USER="${2:?usage: remote-deploy.sh <tag> <registry user>}"

[[ -f .env ]] || { echo "::error::/opt/vaidya-sahayak/.env is missing (docs/deployment.md step 5)"; exit 1; }
# If .env asks for Firebase, its key must be there: docker would create a *directory* in its place.
if grep -q '^FIREBASE_KEY=.' .env && [[ ! -f secrets/firebase.json ]]; then
  echo "::error::/opt/vaidya-sahayak/secrets/firebase.json is missing (docs/deployment.md step 5)"; exit 1
fi

docker login ghcr.io -u "$REGISTRY_USER" --password-stdin >/dev/null
trap 'docker logout ghcr.io >/dev/null 2>&1 || true' EXIT

PREVIOUS="$(cat .deployed-tag 2>/dev/null || true)"
# First automatic deploy over an image built by hand on the server: keep that one to go back to.
if [[ -z "$PREVIOUS" ]] && docker image inspect ghcr.io/vigsk/vaidya-sahayak-api:latest >/dev/null 2>&1; then
  docker tag ghcr.io/vigsk/vaidya-sahayak-api:latest ghcr.io/vigsk/vaidya-sahayak-api:by-hand
  PREVIOUS=by-hand
fi

# Old versions are tagged, so `docker image prune` would never remove them (over 1 GB each). Only this
# project's images: the server is shared with other projects.
remove_old_images() {
  local repo=ghcr.io/vigsk/vaidya-sahayak-api tag
  docker image ls "$repo" --format '{{.Tag}}' | while read -r tag; do
    [[ "$tag" == "$TAG" || "$tag" == "$PREVIOUS" || "$tag" == latest || "$tag" == "<none>" ]] && continue
    docker image rm "$repo:$tag" >/dev/null || true
  done
}

wait_ready() {
  for _ in $(seq 1 45); do
    if curl -fsS --max-time 3 http://127.0.0.1:8000/health/ready; then echo; return 0; fi
    sleep 2
  done
  return 1
}

echo "== deploying $TAG (previous: ${PREVIOUS:-none})"
IMAGE_TAG="$TAG" docker compose pull api
IMAGE_TAG="$TAG" docker compose up -d --remove-orphans

if wait_ready; then
  echo "$TAG" > .deployed-tag
  # A plain `docker compose up -d` (after changing .env, say) uses `latest`: make that this version.
  docker tag "ghcr.io/vigsk/vaidya-sahayak-api:$TAG" ghcr.io/vigsk/vaidya-sahayak-api:latest
  remove_old_images
  echo "== $TAG is live"
  exit 0
fi

# The job's log may be public, so the API's own log stays on the server (it can name patients and hosts).
LOG="failed-deploy-$(date -u +%Y%m%dT%H%M%SZ).log"
(umask 077; docker compose logs --no-color --tail 200 api > "$LOG" 2>&1) || true
echo "::error::$TAG did not become ready. Its log is on the server: /opt/vaidya-sahayak/$LOG"
if [[ -n "$PREVIOUS" ]]; then
  echo "== rolling back to $PREVIOUS"
  IMAGE_TAG="$PREVIOUS" docker compose up -d --remove-orphans
  wait_ready || echo "::error::the previous version $PREVIOUS is not ready either"
fi
exit 1
