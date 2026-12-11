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
  echo "Usage: RECOVERY_TARGET_TIME='YYYY-MM-DDTHH:MM:SSZ' $0 <base-backup-directory>" >&2
  exit 2
fi
if [[ -z "${RECOVERY_TARGET_TIME:-}" ]]; then
  echo "RECOVERY_TARGET_TIME is required; use an explicit UTC timestamp." >&2
  exit 2
fi
if [[ ! "$RECOVERY_TARGET_TIME" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?Z$ ]]; then
  echo "RECOVERY_TARGET_TIME must be UTC ISO-8601, e.g. 2025-03-08T14:30:00Z." >&2
  exit 2
fi
if [[ ! "$RESTORE_PORT" =~ ^[0-9]+$ ]] || (( RESTORE_PORT < 1024 || RESTORE_PORT > 65535 )); then
  echo "RESTORE_PORT must be an unused TCP port from 1024 through 65535." >&2
  exit 2
fi
if [[ ! "$RESTORE_TIMEOUT" =~ ^[0-9]+$ ]] || (( RESTORE_TIMEOUT < 10 )); then
  echo "RESTORE_TIMEOUT must be at least 10 seconds." >&2
  exit 2
fi

backup_dir="$(cd -- "$1" && pwd)"
"$SCRIPT_DIR/backup_verify.sh" "$backup_dir"

cd "$REPO_ROOT"
COMPOSE_ARGS=(-f "$COMPOSE_FILE")
container_id="$(docker_compose "${COMPOSE_ARGS[@]}" ps -q "$DB_SERVICE")"
if [[ -z "$container_id" ]]; then
  echo "Database service '$DB_SERVICE' is not running; isolated restore needs its image and WAL volume." >&2
  exit 1
fi

restore_id="$(date -u +%Y%m%dT%H%M%SZ)-$$"
remote_backup="/tmp/group4-ccs-pitr-backup-$restore_id"
restore_dir="/tmp/group4-ccs-pitr-restore-$restore_id"
docker_compose "${COMPOSE_ARGS[@]}" exec -T --user root "$DB_SERVICE" \
  mkdir -p "$remote_backup" "$restore_dir"
copy_to_container "$backup_dir/pgdata" "$container_id:$remote_backup/"
docker_compose "${COMPOSE_ARGS[@]}" exec -T --user root "$DB_SERVICE" \
  chown -R postgres:postgres "$remote_backup" "$restore_dir"

docker_compose "${COMPOSE_ARGS[@]}" exec -T --user postgres "$DB_SERVICE" \
  bash -s -- "$remote_backup" "$restore_dir" "$RECOVERY_TARGET_TIME" \
  "$RESTORE_PORT" "$RESTORE_TIMEOUT" "$WAL_ARCHIVE_DIR" <<'REMOTE'
set -euo pipefail
backup_dir="$1"
restore_dir="$2"
target_time="$3"
port="$4"
timeout="$5"
archive_dir="$6"
postgres_target_time="${target_time/T/ }"
postgres_target_time="${postgres_target_time%Z}+00"

pg_verifybackup "$backup_dir"
cp -a "$backup_dir/." "$restore_dir/"
chmod 700 "$restore_dir"
printf "\nrestore_command = 'cp %s/%%f %%p'\n" "$archive_dir" >> "$restore_dir/postgresql.auto.conf"
printf "recovery_target_time = '%s'\n" "$postgres_target_time" >> "$restore_dir/postgresql.auto.conf"
printf "recovery_target_action = 'pause'\n" >> "$restore_dir/postgresql.auto.conf"
touch "$restore_dir/recovery.signal"

pg_ctl -D "$restore_dir" -l "$restore_dir/pitr-restore.log" \
  -o "-p $port -c listen_addresses=127.0.0.1 -c unix_socket_directories=/tmp" \
  -w -t "$timeout" start

database="${POSTGRES_DB:-ccs}"
user="${POSTGRES_USER:?POSTGRES_USER must be set in the container environment}"
deadline=$((SECONDS + timeout))
while (( SECONDS < deadline )); do
  if pg_isready -h 127.0.0.1 -p "$port" -d "$database" -U "$user" >/dev/null 2>&1; then
    recovery_state="$(PGPASSWORD="${POSTGRES_PASSWORD:-}" psql -X -A -t \
      -h 127.0.0.1 -p "$port" -U "$user" \
      -d "$database" -c "SELECT pg_is_in_recovery()::text || ':' || pg_is_wal_replay_paused()::text")"
    if [[ "$recovery_state" == "true:true" ]]; then
      echo "PITR reached the requested target and is paused for inspection."
      echo "Isolated restored PGDATA: $restore_dir"
      echo "Temporary server: 127.0.0.1:$port (inside the database container)"
      exit 0
    fi
    if [[ "$recovery_state" == "false:false" ]]; then
      echo "Recovery completed before reaching the requested target; inspect $restore_dir/pitr-restore.log." >&2
      exit 1
    fi
  fi
  sleep 1
done

echo "Timed out waiting for PITR to pause at the target. Restore files were kept at $restore_dir." >&2
tail -n 80 "$restore_dir/pitr-restore.log" >&2 || true
exit 1
REMOTE

echo "PITR verification complete. The live PostgreSQL data directory was not modified."