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

copy_from_container() {
  local container_path="$1"
  local host_path="$2"
  if [[ -n "${MSYSTEM:-}" ]]; then
    MSYS_NO_PATHCONV=1 docker cp "$container_path" "$(cygpath -w "$host_path")"
  else
    docker cp "$container_path" "$host_path"
  fi
}

cd "$REPO_ROOT"
mkdir -p "$BACKUP_ROOT"
COMPOSE_ARGS=(-f "$COMPOSE_FILE")
container_id="$(docker_compose "${COMPOSE_ARGS[@]}" ps -q "$DB_SERVICE")"
if [[ -z "$container_id" ]]; then
  echo "Database service '$DB_SERVICE' is not running. Start it with docker compose up -d." >&2
  exit 1
fi

timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
backup_name="base-$timestamp-$$"
remote_dir="/tmp/group4-ccs-basebackup-$timestamp-$$"
staging_dir="$(mktemp -d "$BACKUP_ROOT/.${backup_name}.XXXXXX")"
final_dir="$BACKUP_ROOT/$backup_name"
mkdir "$staging_dir/pgdata"

cleanup() {
  if [[ -n "$staging_dir" && -d "$staging_dir" ]]; then
    rm -rf -- "$staging_dir"
  fi
  if ! docker_compose "${COMPOSE_ARGS[@]}" exec -T "$DB_SERVICE" \
    rm -rf -- "$remote_dir" >/dev/null 2>&1; then
    echo "Warning: unable to remove temporary container backup directory: $remote_dir" >&2
  fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

docker_compose "${COMPOSE_ARGS[@]}" exec -T "$DB_SERVICE" mkdir -p "$remote_dir"
docker_compose "${COMPOSE_ARGS[@]}" exec -T "$DB_SERVICE" \
  bash -c 'pg_basebackup --pgdata="$1" --format=plain --wal-method=stream --checkpoint=fast --username="$POSTGRES_USER"' \
  bash "$remote_dir"
docker_compose "${COMPOSE_ARGS[@]}" exec -T "$DB_SERVICE" pg_verifybackup "$remote_dir"
copy_from_container "$container_id:$remote_dir/." "$staging_dir/pgdata"

database_name="$(docker_compose "${COMPOSE_ARGS[@]}" exec -T "$DB_SERVICE" printenv POSTGRES_DB)"
{
  printf 'created_at_utc=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  printf 'compose_service=%s\n' "$DB_SERVICE"
  printf 'database=%s\n' "$database_name"
  printf 'wal_method=stream\n'
  printf 'wal_archive_dir=%s\n' "$WAL_ARCHIVE_DIR"
} > "$staging_dir/backup_metadata.txt"

(
  cd "$staging_dir"
  find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS
)
mv "$staging_dir" "$final_dir"
staging_dir=""
echo "Verified base backup created: $final_dir"