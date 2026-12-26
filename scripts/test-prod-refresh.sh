#!/usr/bin/env bash
#
# scripts/test-prod-refresh.sh -- lightweight self-test for
# scripts/prod-refresh.sh (WP-D1, issue #111).
#
# No Docker/Compose/DB required: exercises argument parsing and the pure,
# structured-JSON mount checks in isolation by sourcing prod-refresh.sh (its
# `main`/re-exec do not run when sourced -- both are guarded by the
# BASH_SOURCE-vs-$0 check at the bottom of that file). Full end-to-end
# behavior (build/deploy/health-checks) still needs to be exercised by hand
# against a real host, per DOCS/deployment/production-docker-compose.md.

set -uo pipefail

# On Git Bash/MSYS (Windows), any string that looks like a Unix absolute
# path gets silently rewritten (e.g. "/var/lib/postgresql/data" ->
# "C:/Program Files/Git/var/lib/postgresql/data") before it reaches a native
# .exe like python3 -- this affects nothing on the real Linux production
# host prod-refresh.sh actually runs on, but would otherwise break these
# tests when run locally on Windows.
export MSYS_NO_PATHCONV=1

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET="$SCRIPT_DIR/prod-refresh.sh"
FIXTURE_DIR="$(mktemp -d)"
trap 'rm -rf "$FIXTURE_DIR"' EXIT

pass_count=0
fail_count=0

expect_fail() {
  local desc="$1"; shift
  if ( "$@" ) >/tmp/prod-refresh-test-out 2>&1; then
    echo "FAIL (expected failure, got success): $desc"
    fail_count=$((fail_count + 1))
  else
    echo "ok: $desc"
    pass_count=$((pass_count + 1))
  fi
}

expect_success() {
  local desc="$1"; shift
  if ( "$@" ) >/tmp/prod-refresh-test-out 2>&1; then
    echo "ok: $desc"
    pass_count=$((pass_count + 1))
  else
    echo "FAIL (expected success, got failure): $desc"
    cat /tmp/prod-refresh-test-out
    fail_count=$((fail_count + 1))
  fi
}

# --- argument parsing -------------------------------------------------------
# Use a fresh shell for each invocation as successive releases do.
export FIXTURE_DIR
export TEST_ROOT="$FIXTURE_DIR/release"
mkdir "$TEST_ROOT"
settings="$TEST_ROOT.linux.env"
linux_case='
  source "$1"
  REPO_ROOT="$TEST_ROOT"
  unset FOUNDRY_OLLAMA_SUBNET FOUNDRY_OLLAMA_GATEWAY
  docker() { [[ "$*" == "network ls --format {{.Name}}" ]]; printf "%s\n" "${existing:-bridge}"; }
  get_project_name() { echo release; }
'
expect_success "portable release retains two files" bash -c "$linux_case"'
  configure_linux
  check_client_network
  [[ "${COMPOSE_FILES[*]}" == "-f docker-compose.yml -f docker-compose.prod.yml" ]]
' _ "$TARGET"
expect_fail "existing bridge without settings" bash -c "$linux_case"'
  existing=release_ollama-clients
  configure_linux
  check_client_network
' _ "$TARGET"
expect_fail "explicit Linux needs persistent settings" bash -c "$linux_case"'
  parse_args --ref main --release test --check --linux
  configure_linux
' _ "$TARGET"
echo FOUNDRY_OLLAMA_SUBNET=172.30.219.0/29 > "$settings"
expect_fail "partial settings" bash -c "$linux_case configure_linux" _ "$TARGET"
echo FOUNDRY_OLLAMA_GATEWAY=172.30.219.1 >> "$settings"
for existing in bridge release_ollama-clients; do
  export existing
  expect_success "persistent overlay and correct checker for $existing" bash -c "$linux_case"'
    python3() {
      [[ "$1" == "$REPO_ROOT/scripts/check_linux_ollama.py" ]] || return 1
      shift
      if [[ "$existing" == bridge ]]; then [[ $# == 0 ]] || return 1; else [[ "$*" == "--project release" ]] || return 1; fi
      checked=yes
    }
    configure_linux
    check_client_network
    [[ "$checked" == yes && "${COMPOSE_FILES[*]}" == "-f docker-compose.yml -f docker-compose.prod.yml -f docker-compose.linux.yml" ]]
    env | grep -qx FOUNDRY_OLLAMA_GATEWAY=172.30.219.1
    env | grep -qx FOUNDRY_OLLAMA_SUBNET=172.30.219.0/29
  ' _ "$TARGET"
done
expect_fail "empty project cannot fall back to free-network check" bash -c "$linux_case verify_clients \"\"" _ "$TARGET"
expect_fail "drifted live network" bash -c "$linux_case"'
  python3() { return 1; }
  configure_linux
  check_client_network
' _ "$TARGET"
expect_fail "conflicting shell" bash -c "$linux_case FOUNDRY_OLLAMA_GATEWAY=10.0.0.1; configure_linux" _ "$TARGET"
echo FOUNDRY_OLLAMA_GATEWAY=172.30.219.1 >> "$settings"
expect_fail "duplicate setting" bash -c "$linux_case configure_linux" _ "$TARGET"
expect_success "model-free refresh retains corpus ID and skips POST" bash -c "$linux_case"'
  parse_args --ref main --release test --deploy --repo-id sample --no-model
  curl() { exit 1; }
  run_smoke_query
  [[ "$REPO_ID" == sample && "$SMOKE_RESULT" == "skipped (--no-model)" ]]
' _ "$TARGET"


expect_fail "missing --ref is rejected" \
  bash -c "source '$TARGET'; parse_args --release x --check"

expect_fail "missing --release is rejected" \
  bash -c "source '$TARGET'; parse_args --ref abc123 --check"

expect_fail "missing --check/--deploy is rejected" \
  bash -c "source '$TARGET'; parse_args --ref abc123 --release x"

expect_fail "unknown flag is rejected" \
  bash -c "source '$TARGET'; parse_args --ref abc123 --release x --check --bogus"

expect_success "valid --check args are accepted" \
  bash -c "source '$TARGET'; parse_args --ref abc123 --release x --check"

expect_success "valid --deploy args are accepted" \
  bash -c "source '$TARGET'; parse_args --ref abc123 --release x --deploy"

expect_success "--record-dir override is accepted" \
  bash -c "source '$TARGET'; parse_args --ref abc123 --release x --check --record-dir /tmp/wherever"

# --- structured mount checks (docker compose config --format json shape) ---
# These fixtures mirror the real `docker compose config --format json`
# output shape confirmed live against this repo's own docker-compose.prod.yml
# (app services -> volumes: null after `!override []`; postgres -> one bind
# mount with a host-specific absolute source path and a fixed target).

cat > "$FIXTURE_DIR/compose_clean.json" <<'JSON'
{
  "services": {
    "rag_orchestrator": {"volumes": null},
    "gradio": {"volumes": null},
    "postgres": {
      "volumes": [
        {"type": "bind", "source": "/media/sankar/llm/rag/rag-foundry-universal/volumes/ingestion-db", "target": "/var/lib/postgresql/data", "bind": {}}
      ]
    }
  }
}
JSON

cat > "$FIXTURE_DIR/compose_leaked_app_mount.json" <<'JSON'
{
  "services": {
    "rag_orchestrator": {
      "volumes": [
        {"type": "bind", "source": "./rag_orchestrator/src", "target": "/app/rag_orchestrator/src", "bind": {}}
      ]
    },
    "postgres": {
      "volumes": [
        {"type": "bind", "source": "/media/sankar/llm/rag/rag-foundry-universal/volumes/ingestion-db", "target": "/var/lib/postgresql/data", "bind": {}}
      ]
    }
  }
}
JSON

cat > "$FIXTURE_DIR/compose_missing_postgres_mount.json" <<'JSON'
{
  "services": {
    "rag_orchestrator": {"volumes": null},
    "postgres": {"volumes": null}
  }
}
JSON

cat > "$FIXTURE_DIR/mounts_clean.json" <<'JSON'
[{"Destination": "/var/lib/postgresql/data"}]
JSON

cat > "$FIXTURE_DIR/mounts_app.json" <<'JSON'
[{"Destination": "/app/rag_orchestrator/src"}]
JSON

expect_success "clean compose config (long-form pg mount, absolute host source) passes" \
  bash -c "source '$TARGET'; check_mounts_json compose 'test' < '$FIXTURE_DIR/compose_clean.json'"

expect_fail "compose config with a leaked /app bind mount fails" \
  bash -c "source '$TARGET'; check_mounts_json compose 'test' < '$FIXTURE_DIR/compose_leaked_app_mount.json'"

expect_fail "compose config missing the Postgres mount fails" \
  bash -c "source '$TARGET'; check_mounts_json compose 'test' < '$FIXTURE_DIR/compose_missing_postgres_mount.json'"

expect_success "clean running-container mounts pass" \
  bash -c "source '$TARGET'; check_mounts_json mounts 'test' < '$FIXTURE_DIR/mounts_clean.json'"

expect_fail "running-container mount targeting /app fails (not in any hardcoded list)" \
  bash -c "source '$TARGET'; check_mounts_json mounts 'test' < '$FIXTURE_DIR/mounts_app.json'"

# --- built-image lookup must never depend on container state ---------------
# Found live: `docker compose images -q <svc>` looks up the image via each
# service's CONTAINER, so it fails ("failed to retrieve image for container
# ...") or reports the wrong (old) image whenever a previous release's
# container is still running for that service -- exactly the state every
# real --check/--deploy run is in right before `up -d`. The fix resolves the
# image reference from parsed compose config instead; these tests pin that
# down as a pure function, plus a regression tripwire so the container-
# dependent lookup can't quietly come back.

expect_success "compose_image_name is pure string composition" \
  bash -c "source '$TARGET'; [[ \"\$(compose_image_name rag-foundry-universal rag_orchestrator)\" == 'rag-foundry-universal-rag_orchestrator' ]]"

expect_fail "regression tripwire: 'compose images' (container-dependent lookup) must not reappear in code" \
  bash -c "grep -vE '^[[:space:]]*#' '$TARGET' | grep -qE 'compose images'"

# --- health checks must be a time budget, not a fixed attempt count --------
# Found live: 5 attempts x 3s (15s total, regardless of --health-timeout-
# seconds) aborted a --deploy run on a transient readiness race, even though
# the deploy itself had already succeeded. Verify the retry loop actually
# waits close to the configured budget before giving up, against a port
# nothing listens on (curl fails fast, so this stays quick to run).

start_ts=$(date +%s)
bash -c "
  source '$TARGET'
  HEALTH_ENDPOINTS=(http://127.0.0.1:1/health)
  HEALTH_TIMEOUT_SECONDS=3
  HEALTH_POLL_INTERVAL_SECONDS=1
  health_check_all
" >/tmp/prod-refresh-test-out 2>&1
health_check_exit=$?
elapsed_ts=$(( $(date +%s) - start_ts ))

if [[ "$health_check_exit" -ne 0 && "$elapsed_ts" -ge 2 ]]; then
  echo "ok: health_check_all respects HEALTH_TIMEOUT_SECONDS as a time budget (waited ${elapsed_ts}s, configured 3s)"
  pass_count=$((pass_count + 1))
else
  echo "FAIL: health_check_all did not behave as a time-budgeted retry (exit=$health_check_exit, elapsed=${elapsed_ts}s)"
  cat /tmp/prod-refresh-test-out
  fail_count=$((fail_count + 1))
fi

# --- release record must survive a post-deploy failure (on_exit trap) ------
# Found live: write_release_summary was only called at the very end of
# main()'s happy path, so a failure anywhere in post-deploy verification
# (like the health-check race above) meant no record was written at all,
# discarding evidence that build + provenance checks had already passed.

RECORDS_DIR="$FIXTURE_DIR/records"
expected_record="$RECORDS_DIR/$(date -u +%Y-%m-%d)-test-release.md"
bash -c "
  source '$TARGET'
  RECORD_DIR='$RECORDS_DIR'
  GIT_SHA=deadbeef
  REF=main
  RELEASE_LABEL=test-release
  BUILD_DATE=2026-01-01T00:00:00Z
  PREV_GIT_SHA=oldsha
  CONFIG_CHECK=pass
  BUILD_CHECK=pass
  BUILT_LABELS_CHECK=pass
  RUNNING_LABELS_CHECK=pass
  RUNNING_MOUNTS_CHECK=pass
  DEPLOY_STARTED=1
  trap on_exit EXIT
  fail 'simulated post-deploy failure (e.g. a health-check timing race)'
" >/tmp/prod-refresh-test-out 2>&1

if [[ -f "$expected_record" ]] && grep -q "status: incomplete" "$expected_record" \
  && grep -q "Health checks: not run" "$expected_record"; then
  echo "ok: on_exit writes a release record (marked incomplete) even after a simulated post-deploy failure"
  pass_count=$((pass_count + 1))
else
  echo "FAIL: expected an 'incomplete' release record at $expected_record after a simulated failure"
  cat /tmp/prod-refresh-test-out
  fail_count=$((fail_count + 1))
fi

# --- deploy waits for slow-starting services (issue #555) --------------------
deploy_case='
  source "$1"
  HEALTH_POLL_INTERVAL_SECONDS=0.1
  CONTAINERS=(a b)
  tries=0
  compose() { tries=$((tries + 1)); (( tries > ${fail_times:-0} )); }
'
expect_success "deploy retries 'up -d' until a slow service is up" bash -c "$deploy_case"'
  HEALTH_TIMEOUT_SECONDS=5; fail_times=2
  docker() { echo true; }
  deploy
  [[ "$tries" == 3 ]]
' _ "$TARGET"
expect_fail "deploy fails when 'up -d' keeps failing past the budget" bash -c "$deploy_case"'
  HEALTH_TIMEOUT_SECONDS=1; fail_times=999
  docker() { echo true; }
  deploy
' _ "$TARGET"
expect_fail "deploy fails when a container is not running after 'up -d'" bash -c "$deploy_case"'
  HEALTH_TIMEOUT_SECONDS=1
  docker() { [[ "$2" == b ]] && echo false || echo true; }
  deploy
' _ "$TARGET"

# --- Postgres image must match the .env pin (issue #555) ---------------------
pg_case='
  source "$1"
  REPO_ROOT="$TEST_ROOT/pg"
  mkdir -p "$REPO_ROOT"
  printf "FOUNDRY_PGVECTOR_TAG=0.8.1-pg15-bookworm@sha256:abc\n" > "$REPO_ROOT/.env"
  compose() { printf "{\"services\":{\"postgres\":{\"image\":\"%s\"}}}" "$fake_image"; }
'
expect_success "Postgres image matching the .env pin is accepted" bash -c "$pg_case"'
  fake_image="pgvector/pgvector:0.8.1-pg15-bookworm@sha256:abc"
  check_postgres_image
  [[ "$POSTGRES_IMAGE" == "$fake_image" ]]
' _ "$TARGET"
expect_fail "floating Postgres image is refused when .env pins a tag" bash -c "$pg_case"'
  fake_image="pgvector/pgvector:pg15"
  check_postgres_image
' _ "$TARGET"

# --- schema gate and migration (#191) ---------------------------------------
# A whole main() run with everything replaced except the gate, the migration
# step and the backup. The fake `compose` keeps the database's head in a file
# and records every call, so order can be checked.
export SCHEMA_ROOT
SCHEMA_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
export HEAD_REV PREV_REV
HEAD_REV="$(python3 -I "$SCHEMA_ROOT/shared/schema_version.py" "$SCHEMA_ROOT/migrations/versions" | head -1)"
PREV_REV=20261202_occurrence_blocks

schema_case='
  source "$1"
  REPO_ROOT="$SCHEMA_ROOT"
  work="$(mktemp -d "$FIXTURE_DIR/schema.XXXXXX")"
  calls="$work/calls"; : > "$calls"
  printf "%s" "${db_head-$PREV_REV}" > "$work/head"
  for step in require_clean_tree capture_pre_deploy_state configure_linux \
      render_and_check_config check_postgres_image check_client_network \
      verify_built_image_labels verify_running_image_labels \
      verify_no_running_source_mounts health_check_all verify_corpus_present \
      run_smoke_query set_release_metadata; do
    eval "$step() { :; }"
  done
  resolve_and_checkout_ref() { GIT_SHA=abc123; }
  build_images() { echo build >> "$calls"; }
  deploy() { echo up >> "$calls"; }
  compose() {
    case "$*" in
      "ps -q --status running postgres") [[ -n "${postgres_down:-}" ]] || echo id ;;
      "up -d --wait postgres") echo up-postgres >> "$calls"; postgres_down="" ;;
      *to_regclass*) if [[ -s "$work/head" ]]; then echo ingestion_service.alembic_version; fi ;;
      *string_agg*) cat "$work/head" ;;
      "ps --services --status running") printf "postgres\ningestion_service\nrag_orchestrator\n" ;;
      stop*|start*) echo "$*" >> "$calls" ;;
      *pg_dump*) echo backup >> "$calls"; [[ -z "${dump_fails:-}" ]] && echo DUMP ;;
      *pg_restore*) echo verify >> "$calls"; cat > /dev/null; [[ -z "${verify_fails:-}" ]] ;;
      *"alembic upgrade head") echo upgrade >> "$calls"
        [[ -z "${upgrade_fails:-}" ]] && printf "%s" "$HEAD_REV" > "$work/head" ;;
      *) echo "unexpected: $*" >> "$calls"; return 1 ;;
    esac
  }
  run() {
    status=0
    ( main --ref abc --release r --backup-dir "$work/backups" --record-dir "$work/records" "$@" ) \
      > "$work/out" 2>&1 || status=$?
  }
  made() { paste -sd"|" "$calls"; }
  said() { grep -qF -- "$1" "$work/out"; }
  no_dump() { [[ -z "$(ls "$work/backups" 2>/dev/null)" ]]; }
'
stopped="stop ingestion_service rag_orchestrator"
started="start ingestion_service rag_orchestrator"
export stopped started

expect_success "schema: a matching database builds and deploys, migrating nothing" \
  bash -c "$schema_case"'
  printf "%s" "$HEAD_REV" > "$work/head"
  run --deploy
  [[ $status == 0 && $(made) == "build|up" ]]
' _ "$TARGET"

expect_success "schema: a database behind stops --deploy before build and up" \
  bash -c "$schema_case"'
  run --deploy
  [[ $status != 0 && $(made) == "" ]]
  [[ $status != 0 ]] && said "$PREV_REV" && said "$HEAD_REV" && said "--deploy --migrate"
' _ "$TARGET"

expect_success "schema: a database behind stops --check before build" \
  bash -c "$schema_case"'
  run --check
  [[ $status != 0 && $(made) == "" ]]
' _ "$TARGET"

expect_success "schema: --check --migrate builds and changes nothing" \
  bash -c "$schema_case"'
  run --check --migrate
  [[ $status == 0 && $(made) == "build" ]]
' _ "$TARGET"

expect_success "schema: a database newer than the code is refused, even with --migrate" \
  bash -c "$schema_case"'
  printf "%s" 99999999_newer > "$work/head"
  run --deploy --migrate
  [[ $status != 0 && $(made) == "" ]] && said "newer than the code" && said "alembic downgrade $HEAD_REV"
' _ "$TARGET"

expect_success "schema: --migrate stops, backs up, verifies, upgrades, then deploys" \
  bash -c "$schema_case"'
  run --deploy --migrate
  [[ $status == 0 ]]
  [[ $(made) == "build|$stopped|backup|verify|upgrade|up" ]]
  dump=("$work"/backups/*.dump)
  [[ $(cat "${dump[0]}") == DUMP && $(stat -c %a "${dump[0]}") == 600 ]]
' _ "$TARGET"

expect_success "schema: a failed backup migrates nothing and restarts the services" \
  bash -c "$schema_case"'
  dump_fails=1
  run --deploy --migrate
  [[ $status != 0 && $(made) == "build|$stopped|backup|$started" ]] && no_dump
' _ "$TARGET"

expect_success "schema: an unreadable backup migrates nothing" \
  bash -c "$schema_case"'
  verify_fails=1
  run --deploy --migrate
  [[ $status != 0 && $(made) == "build|$stopped|backup|verify|$started" ]] && no_dump
' _ "$TARGET"

expect_success "schema: a failed upgrade restarts the services and keeps the backup" \
  bash -c "$schema_case"'
  upgrade_fails=1
  run --deploy --migrate
  [[ $status != 0 && $(made) == "build|$stopped|backup|verify|upgrade|$started" ]]
  [[ $status != 0 ]] && ! no_dump && said "one transaction"
' _ "$TARGET"

expect_success "schema: a never-migrated database is behind" \
  bash -c "$schema_case"'
  : > "$work/head"
  run --deploy
  [[ $status != 0 ]] && said "no migration"
' _ "$TARGET"

expect_success "schema: without a running postgres, --check fails closed" \
  bash -c "$schema_case"'
  postgres_down=1
  run --check
  [[ $status != 0 && $(made) == "" ]] && said "not running"
' _ "$TARGET"

expect_success "schema: the release record states the migration, backup and way back" \
  bash -c "$schema_case"'
  MIGRATE=1 MODE=deploy GIT_SHA=abc123 BUILD_DATE=now REF=abc RELEASE_LABEL=r
  BACKUP_DIR="$work/backups" RECORD_DIR="$work/records"
  { check_schema; migrate_database; write_release_summary 0; } > "$work/out" 2>&1
  record=("$work"/records/*-r.md)
  grep -qF "DB migration: $PREV_REV -> $HEAD_REV" "${record[0]}"
  grep -qF "DB backup: $work/backups/ingestion-db-pre-$HEAD_REV" "${record[0]}" &&
    grep -qF "alembic downgrade $PREV_REV" "${record[0]}"
' _ "$TARGET"

echo
echo "$pass_count passed, $fail_count failed"
[[ "$fail_count" -eq 0 ]]
