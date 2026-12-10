#!/usr/bin/env bash
# The Supabase CLI does not expose storage-api's STORAGE_VERSIONING_ENABLED, so
# this recreates the storage container it started with the flag set. A container
# that already has it is left running, and a stack started without storage is
# left as it is.
set -euo pipefail

container="supabase_storage_${1:?usage: enable-versioning.sh <project id>}"

if ! docker inspect "$container" > /dev/null 2>&1; then
  exit 0
fi

env="$(docker inspect "$container" --format '{{range .Config.Env}}{{println .}}{{end}}')"
if grep -qx 'STORAGE_VERSIONING_ENABLED=true' <<< "$env"; then
  exit 0
fi

env_file="$(mktemp)"
trap 'rm -f "$env_file"' EXIT
printf '%s\n' "$env" > "$env_file"
echo 'STORAGE_VERSIONING_ENABLED=true' >> "$env_file"

image="$(docker inspect "$container" --format '{{.Config.Image}}')"
health="$(docker inspect "$container" --format '{{index .Config.Healthcheck.Test 1}}')"

# One flag per line, so that values with spaces, like the workdir label, stay whole.
# The container keeps its address, which Kong may have cached for the `storage` host.
flags=()
while IFS= read -r flag; do
  [ -n "$flag" ] && flags+=("$flag")
done < <(docker inspect "$container" --format '
{{- range $name, $network := .NetworkSettings.Networks}}
--network={{$name}}
--ip={{$network.IPAddress}}
{{- range $network.Aliases}}
--network-alias={{.}}
{{- end}}
{{- end}}
{{- range .HostConfig.Binds}}
--volume={{.}}
{{- end}}
{{- range $key, $value := .Config.Labels}}
--label={{$key}}={{$value}}
{{- end}}')

docker rm --force "$container" > /dev/null
docker run --detach --name "$container" --restart unless-stopped \
  "${flags[@]}" --env-file "$env_file" \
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
