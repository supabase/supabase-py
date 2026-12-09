#!/usr/bin/env bash
# The Supabase CLI does not expose storage-api's STORAGE_VERSIONING_ENABLED, so
# this recreates the storage container it started with the flag set.
set -euo pipefail

container="supabase_storage_${1:?usage: enable-versioning.sh <project id>}"

if docker inspect "$container" --format '{{range .Config.Env}}{{println .}}{{end}}' \
  | grep -qx 'STORAGE_VERSIONING_ENABLED=true'; then
  exit 0
fi

env_file="$(mktemp)"
trap 'rm -f "$env_file"' EXIT
docker inspect "$container" --format '{{range .Config.Env}}{{println .}}{{end}}' > "$env_file"
echo 'STORAGE_VERSIONING_ENABLED=true' >> "$env_file"

image="$(docker inspect "$container" --format '{{.Config.Image}}')"
read -r -a networks <<< "$(docker inspect "$container" \
  --format '{{range $name, $settings := .NetworkSettings.Networks}}--network={{$name}} {{range $settings.Aliases}}--network-alias={{.}} {{end}}{{end}}')"
read -r -a binds <<< "$(docker inspect "$container" --format '{{range .HostConfig.Binds}}--volume={{.}} {{end}}')"
read -r -a labels <<< "$(docker inspect "$container" --format '{{range $key, $value := .Config.Labels}}--label={{$key}}={{$value}} {{end}}')"
health="$(docker inspect "$container" --format '{{index .Config.Healthcheck.Test 1}}')"

docker rm --force "$container" > /dev/null
docker run --detach --name "$container" --restart unless-stopped \
  "${networks[@]}" "${binds[@]}" "${labels[@]}" --env-file "$env_file" \
  --health-cmd "$health" --health-interval 1s --health-retries 30 \
  "$image" > /dev/null

for _ in $(seq 60); do
  if [ "$(docker inspect "$container" --format '{{.State.Health.Status}}')" = healthy ]; then
    exit 0
  fi
  sleep 1
done
echo "$container did not become healthy" >&2
docker logs "$container" >&2
exit 1
