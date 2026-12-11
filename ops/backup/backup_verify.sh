#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/../.." && pwd)"
CONFIG_FILE="$SCRIPT_DIR/backup_config.conf"
if [[ -f "$CONFIG_FILE" ]]; then
  # shellcheck source=backup_config.conf
  source "$CONFIG_FILE"
fi

docker_compose() {
  if [[ -n "${MSYSTEM:-}" ]]; then
    MSYS_NO_PATHCONV=1 docker compose "$@"
  else
    docker compose "$@"
  fi
}

copy_to_container() {
  local host_path="$1"
  local container_path="$2"
  if [[ -n "${MSYSTEM:-}" ]]; then
    local windows_path
    windows_path="$(cygpath -w "$host_path")"
    MSYS_NO_PATHCONV=1 docker cp "${windows_path}\\." "$container_path"
  else
    docker cp "$host_path/." "$container_path"
  fi
}

if [[ $# -ne 1 || ! -d "$1" ]]; then
  echo "Usage: $0 <base-backup-directory>" >&2
  exit 2
fi
backup_dir="$(cd -- "$1" && pwd)"
if [[ ! -f "$backup_dir/SHA256SUMS" ]]; then
  echo "Backup checksum manifest is missing: $backup_dir/SHA256SUMS" >&2
  exit 1
fi
if [[ ! -d "$backup_dir/pgdata" ]]; then
  echo "PostgreSQL backup data directory is missing: $backup_dir/pgdata" >&2
  exit 1
fi

(
  cd "$backup_dir"
  sha256sum --quiet --check SHA256SUMS
)

cd "$REPO_ROOT"
COMPOSE_ARGS=(-f "$COMPOSE_FILE")
container_id="$(docker_compose "${COMPOSE_ARGS[@]}" ps -q "$DB_SERVICE")"
if [[ -z "$container_id" ]]; then
  echo "Database service '$DB_SERVICE' is not running; cannot run pg_verifybackup." >&2
  exit 1
fi
remote_dir="/tmp/group4-ccs-verify-$$"
cleanup() {
  if ! docker_compose "${COMPOSE_ARGS[@]}" exec -T "$DB_SERVICE" \
    rm -rf -- "$remote_dir" >/dev/null 2>&1; then
    echo "Warning: unable to remove temporary verification directory: $remote_dir" >&2
  fi
}
trap cleanup EXIT

docker_compose "${COMPOSE_ARGS[@]}" exec -T "$DB_SERVICE" mkdir -p "$remote_dir"
copy_to_container "$backup_dir/pgdata" "$container_id:$remote_dir/"
docker_compose "${COMPOSE_ARGS[@]}" exec -T "$DB_SERVICE" \
  pg_verifybackup "$remote_dir"
echo "Checksum and PostgreSQL backup-manifest verification passed: $backup_dir"