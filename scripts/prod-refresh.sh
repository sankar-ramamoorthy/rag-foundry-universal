#!/usr/bin/env bash
#
# scripts/prod-refresh.sh -- WP-D1 (issue #111): safe production
# refresh/release mechanics for rag-foundry-universal.
#
# Encodes the manual process in DOCS/deployment/production-docker-compose.md
# (the same steps used for prod-2026-09-12, DOCS/releases/2026-09-12-prod-release.md)
# as a script. Run this ON the production host, from the repo checkout that
# is the production deployment.
#
# Usage:
#   scripts/prod-refresh.sh --ref <sha-or-tag> --release <label> --check
#   scripts/prod-refresh.sh --ref <sha-or-tag> --release <label> --deploy
#
#   --ref REF        Git SHA or tag to deploy. Required. Always resolved to
#                     an exact commit SHA before anything else happens.
#   --release LABEL  Human-readable release label, e.g. prod-2026-09-12 for
#                     a normal release or prod-hotfix-2026-09-12-107 for an
#                     ad hoc refresh (see the "Deployment cadence" section
#                     of DOCS/deployment/production-docker-compose.md for
#                     when an ad hoc refresh is justified -- that judgment
#                     is not made by this script). Required.
#   --check          Validate through image build + provenance checks on the
#                     built images, but do not deploy (no `up -d`).
#   --deploy         Full refresh: build, `up -d`, post-deploy provenance/
#                     mount/health verification, optional smoke check, and a
#                     release-record file (see --record-dir below).
#   --migrate        Optional. Allow a pending database migration (#191). With
#                     --deploy: stop the application services, back up the
#                     database, check the backup, `alembic upgrade head`, check
#                     the head, then deploy. Without --migrate, a database that
#                     is not at the ref's migration head stops the run before
#                     anything is built.
#   --backup-dir DIR Optional. Where --migrate writes the database backup.
#                     Defaults to <repo-parent>/dbbackup.
#   --repo-id ID     Optional. Repo ID to check corpus persistence and run
#                     the RAG smoke query against. Defaults to this repo's
#                     own self-ingested repo_id (the one used for every
#                     prior release's smoke check). Pass "" to skip both.
#   --linux          Require <checkout>.linux.env (auto-loaded if present).
#   --no-model       Skip the RAG query while retaining the corpus check.
#   --smoke-query Q  Optional. Overrides the default RAG smoke query text.
#   --record-dir DIR Optional. Where to write the release-record file.
#                     Defaults to a sibling directory of the repo
#                     (<repo-parent>/rag-foundry-release-records), never
#                     inside the checkout -- writing into the checkout would
#                     dirty it and make the next run's clean-tree check fail.
#                     Copying a record into DOCS/releases/ for versioning is
#                     a separate, manual step (branch + PR), not automated.
#   --health-timeout-seconds N
#                     Optional. Total time budget (not attempt count) to
#                     wait for each health endpoint to return 200 after
#                     `up -d`, since a container with `depends_on:
#                     condition: service_healthy` can legitimately take a
#                     while. Default 180.
#
# Once --deploy has actually started (past build + provenance checks), a
# release record is always written on exit -- success or failure -- so a
# later step failing (e.g. a health-check timing race) never discards
# evidence that the deploy itself already succeeded.
#
# This script re-executes itself from a temp copy on startup (once, guarded
# by PROD_REFRESH_REEXEC) so that the `git checkout` below can never rewrite
# the script file out from under the still-running process.
#
# This script deliberately never:
#   - runs `docker compose down -v`
#   - runs database migrations unless --migrate is given, or downgrades them
#   - triggers repo re-ingestion
#   - creates or pushes a git tag
#   - chooses which ref to deploy (the operator always passes --ref)
#   - decides whether a refresh is safe or warranted
# Those remain explicit human decisions.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
COMPOSE_FILES=(-f docker-compose.yml -f docker-compose.prod.yml)

CONTAINERS=(ingestion-service vector-store-service llm-service rag-orchestrator gradio-ui)
SERVICES=(ingestion_service vector_store_service llm_service rag_orchestrator gradio)
POSTGRES_TARGET="/var/lib/postgresql/data"

# Pre-deploy state (issue: prod-refresh review finding 4), captured before
# resolve_and_checkout_ref ever runs, so a rollback has real evidence instead
# of an operator trying to remember what was running before.
PREV_GIT_SHA=""
declare -A PREV_IMAGE_ID
declare -A PREV_REVISION

HEALTH_ENDPOINTS=(
  "http://localhost:8001/health"
  "http://localhost:8002/health"
  "http://localhost:8003/health"
  "http://localhost:8004/health"
  "http://localhost:7860"
)
# Total time budget per endpoint, not a fixed attempt count -- a container
# with `depends_on: condition: service_healthy` can legitimately take longer
# than a few seconds to become reachable right after `up -d`. Confirmed
# live: a --deploy run aborted here on a transient "curl status 000" for one
# endpoint that returned 200 a minute later on its own -- the deploy itself
# had already succeeded (image labels and mounts were already verified);
# only this check's patience was too short.
HEALTH_TIMEOUT_SECONDS=180
HEALTH_POLL_INTERVAL_SECONDS=5

# Schema gate (#191). The tool is stdlib-only and runs on the host; a copy is
# taken with the script's own, so a ref without it can still be checked.
SCHEMA_TOOL="${PROD_REFRESH_SCHEMA_TOOL:-$REPO_ROOT/shared/schema_version.py}"
MIGRATE=0
BACKUP_DIR=""
SCHEMA_STATE=""
SCHEMA_CURRENT=""
SCHEMA_EXPECTED=""
SCHEMA_PENDING=""
SCHEMA_CHECK="not run"
MIGRATION_RESULT="none"
BACKUP_RESULT="none"
MIGRATED_FROM=""

REQUIRE_LINUX=0
LINUX_ENABLED=0
NO_MODEL=0
DEFAULT_REPO_ID="f7641840-ba13-5f9d-9ae6-87e1f924709d"
DEFAULT_SMOKE_QUERY="What service handles RAG queries, and what downstream services does it call?"

REF=""
RELEASE_LABEL=""
MODE=""
REPO_ID="$DEFAULT_REPO_ID"
SMOKE_QUERY="$DEFAULT_SMOKE_QUERY"
# Resolved lazily in parse_args, once REPO_ROOT is final (it may be
# corrected by reexec_from_tmp_if_needed before parse_args runs).
RECORD_DIR=""

# --- Per-step status, for the release record (review follow-up) ------------
# A --deploy run that fails partway through post-deploy verification must
# not lose the evidence steps that already passed (image build, provenance,
# pre-deploy state) -- confirmed live: a health-check timing race aborted a
# run whose deploy had actually succeeded, and no release record was written
# at all. DEPLOY_STARTED gates whether the exit trap writes a record; each
# status var defaults to "not run" and is updated to "pass" or "FAILED: ..."
# as its step actually executes, so the record always reflects what really
# happened instead of the hardcoded "pass" this used to be.
DEPLOY_STARTED=0
CONFIG_CHECK="not run"
BUILD_CHECK="not run"
BUILT_LABELS_CHECK="not run"
RUNNING_LABELS_CHECK="not run"
RUNNING_MOUNTS_CHECK="not run"
HEALTH_CHECK="not run"
CORPUS_CHECK="not run"
SMOKE_RESULT="not run"

log()  { printf '[prod-refresh] %s\n' "$*"; }
fail() { printf '[prod-refresh] FAIL: %s\n' "$*" >&2; exit 1; }

usage() {
  sed -n '2,73p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
  exit "${1:-0}"
}

parse_args() {
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --ref) REF="$2"; shift 2 ;;
      --release) RELEASE_LABEL="$2"; shift 2 ;;
      --check) MODE="check"; shift ;;
      --deploy) MODE="deploy"; shift ;;
      --migrate) MIGRATE=1; shift ;;
      --backup-dir) BACKUP_DIR="$2"; shift 2 ;;
      --linux) REQUIRE_LINUX=1; shift ;;
      --no-model) NO_MODEL=1; shift ;;
      --repo-id) REPO_ID="$2"; shift 2 ;;
      --smoke-query) SMOKE_QUERY="$2"; shift 2 ;;
      --record-dir) RECORD_DIR="$2"; shift 2 ;;
      --health-timeout-seconds) HEALTH_TIMEOUT_SECONDS="$2"; shift 2 ;;
      -h|--help) usage 0 ;;
      *) fail "Unknown argument: $1 (use --help)" ;;
    esac
  done
  [[ -n "$REF" ]] || fail "--ref is required"
  [[ -n "$RELEASE_LABEL" ]] || fail "--release is required"
  [[ -n "$MODE" ]] || fail "one of --check or --deploy is required"
  [[ -n "$RECORD_DIR" ]] || RECORD_DIR="$(dirname "$REPO_ROOT")/rag-foundry-release-records"
  [[ -n "$BACKUP_DIR" ]] || BACKUP_DIR="$(dirname "$REPO_ROOT")/dbbackup"
}

# Operator-owned, outside the checkout. Never source or eval the file.
configure_linux() {
  local file="${REPO_ROOT}.linux.env" line subnet="" gateway=""
  if [[ ! -e "$file" && ! -L "$file" ]]; then
    [[ "$REQUIRE_LINUX" == 0 && -z "${FOUNDRY_OLLAMA_SUBNET:-}${FOUNDRY_OLLAMA_GATEWAY:-}" ]] \
      || fail "Linux release settings file missing"
    return 0
  fi
  [[ -f "$file" && -r "$file" ]] || fail "cannot read Linux release settings"
  while IFS= read -r line || [[ -n "$line" ]]; do
    if [[ "$line" =~ ^FOUNDRY_OLLAMA_SUBNET=([0-9.]+/29)$ && -z "$subnet" ]]; then
      subnet="${BASH_REMATCH[1]}"
    elif [[ "$line" =~ ^FOUNDRY_OLLAMA_GATEWAY=([0-9.]+)$ && -z "$gateway" ]]; then
      gateway="${BASH_REMATCH[1]}"
    else
      fail "invalid or duplicate Linux release setting"
    fi
  done < "$file"
  [[ -n "$subnet" && -n "$gateway" ]] || fail "incomplete Linux release settings"
  [[ "${FOUNDRY_OLLAMA_SUBNET-$subnet}" == "$subnet" && "${FOUNDRY_OLLAMA_GATEWAY-$gateway}" == "$gateway" ]] \
    || fail "shell conflicts with Linux release settings"
  export FOUNDRY_OLLAMA_SUBNET="$subnet" FOUNDRY_OLLAMA_GATEWAY="$gateway"
  COMPOSE_FILES+=(-f docker-compose.linux.yml)
  LINUX_ENABLED=1
}

check_client_network() {
  local project names
  project="$(get_project_name)" || fail "cannot resolve Compose project"
  names="$(docker network ls --format '{{.Name}}')" || fail "cannot inspect networks"
  if grep -Fxq -- "${project}_ollama-clients" <<< "$names"; then
    [[ "$LINUX_ENABLED" == 1 ]] || fail "existing client bridge requires Linux release settings"
    verify_clients "$project"
  elif [[ "$LINUX_ENABLED" == 1 ]]; then
    python3 "$REPO_ROOT/scripts/check_linux_ollama.py" || fail "Linux bridge conflict"
  fi
}

verify_clients() {
  [[ -n "$1" ]] || fail "missing Compose project name"
  python3 "$REPO_ROOT/scripts/check_linux_ollama.py" --project "$1" \
    || fail "Linux client bridge or membership mismatch"
}

compose() {
  (cd "$REPO_ROOT" && docker compose "${COMPOSE_FILES[@]}" "$@")
}

# --- Self-protection: never keep running a script a git checkout just
# rewrote underneath us (review finding 5). Copies itself to /tmp and
# re-execs, once (guarded by PROD_REFRESH_REEXEC), before any git/docker
# calls happen. REPO_ROOT is explicitly preserved across the re-exec --
# recomputing it from ${BASH_SOURCE[0]} after re-exec would point into /tmp.
# Single combined EXIT handler (bash keeps only one trap per signal, so
# temp-copy cleanup and "always write the release record once deploy has
# started" must live in one function, not two separate `trap ... EXIT`
# calls that would silently replace each other).
on_exit() {
  local exit_code=$?
  if [[ "${PROD_REFRESH_REEXEC:-0}" == "1" ]]; then
    rm -f "${BASH_SOURCE[0]}" "${PROD_REFRESH_SCHEMA_TOOL:-}"
  fi
  if [[ "$DEPLOY_STARTED" == "1" ]]; then
    write_release_summary "$exit_code"
  fi
}

reexec_from_tmp_if_needed() {
  if [[ "${PROD_REFRESH_REEXEC:-0}" == "1" ]]; then
    REPO_ROOT="$PROD_REFRESH_REPO_ROOT"
    # A trap set before `exec` does not survive it -- set it here, in the
    # process that is actually running from the temp copy.
    trap on_exit EXIT
    log "running from re-exec'd copy: ${BASH_SOURCE[0]}"
    return 0
  fi

  local tmp
  tmp="$(mktemp /tmp/prod-refresh.XXXXXX.sh)"
  cp "${BASH_SOURCE[0]}" "$tmp"
  chmod +x "$tmp"
  if [[ -f "$SCHEMA_TOOL" ]]; then
    local tool
    tool="$(mktemp /tmp/schema_version.XXXXXX.py)"
    cp "$SCHEMA_TOOL" "$tool"
    export PROD_REFRESH_SCHEMA_TOOL="$tool"
  fi
  log "re-executing from $tmp so a git checkout can't rewrite the running script underneath us"
  export PROD_REFRESH_REEXEC=1
  export PROD_REFRESH_REPO_ROOT="$REPO_ROOT"
  exec "$tmp" "$@"
}

# --- Step 1: refuse a dirty working tree -----------------------------------
require_clean_tree() {
  local dirty
  dirty="$(cd "$REPO_ROOT" && git status --short)"
  [[ -z "$dirty" ]] || fail "working tree is not clean -- commit, stash, or discard changes first:
$dirty"
  log "working tree is clean"
}

# --- Capture pre-deploy state (review finding 4) ----------------------------
# Must run while the CURRENT commit/containers are still live, i.e. before
# resolve_and_checkout_ref touches anything -- this is the rollback evidence
# the manual release process already captures by hand.
capture_pre_deploy_state() {
  log "capturing pre-deploy state (for rollback evidence)"
  PREV_GIT_SHA="$(cd "$REPO_ROOT" && git rev-parse HEAD 2>/dev/null || echo "unknown")"

  local name image_id label
  for name in "${CONTAINERS[@]}"; do
    if image_id="$(docker inspect "$name" --format '{{.Image}}' 2>/dev/null)"; then
      label="$(docker image inspect "$image_id" \
        --format '{{ index .Config.Labels "org.opencontainers.image.revision" }}' \
        2>/dev/null || echo "unknown")"
      PREV_IMAGE_ID["$name"]="$image_id"
      PREV_REVISION["$name"]="$label"
    else
      PREV_IMAGE_ID["$name"]="none"
      PREV_REVISION["$name"]="none"
    fi
    log "  $name: previous image=${PREV_IMAGE_ID[$name]} revision=${PREV_REVISION[$name]}"
  done
  # What is running is the rollback point, even if the checkout moved since.
  if [[ "${PREV_REVISION[ingestion-service]:-}" =~ ^[0-9a-f]{40}$ ]]; then
    PREV_GIT_SHA="${PREV_REVISION[ingestion-service]}"
  fi
}

# --- Steps 2-4: fetch, resolve, checkout the exact ref ----------------------
resolve_and_checkout_ref() {
  (cd "$REPO_ROOT" && git fetch --tags origin)
  local sha
  sha="$(cd "$REPO_ROOT" && git rev-parse --verify "${REF}^{commit}")" \
    || fail "could not resolve --ref '$REF' to a commit after fetching"
  log "resolved --ref '$REF' -> $sha"
  (cd "$REPO_ROOT" && git checkout --detach "$sha")
  GIT_SHA="$sha"
}

# --- Step 5: release metadata ------------------------------------------------
set_release_metadata() {
  export GIT_SHA
  export BUILD_DATE
  export RELEASE_VERSION="$RELEASE_LABEL"
  BUILD_DATE="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  export BUILD_DATE
  log "GIT_SHA=$GIT_SHA BUILD_DATE=$BUILD_DATE RELEASE_VERSION=$RELEASE_VERSION"
}

# --- Steps 6-8: render config, check no /app mounts, check pg mount --------
# Structured checks against parsed JSON (not text/regex on YAML), so
# formatting differences that broke an earlier text-based version of this
# check -- long-form vs. short-form volume syntax, or a host-specific
# absolute source path (e.g. the real production host's
# /media/sankar/llm/rag/rag-foundry-universal/volumes/ingestion-db) -- can't
# cause a false failure or a missed real mount. Pure functions (no docker
# calls themselves) so scripts/test-prod-refresh.sh can exercise them
# directly with synthetic JSON.
#
# check_mounts_json MODE LABEL <<<JSON
#   MODE "compose": JSON is `docker compose config --format json` output.
#     Fails if any non-postgres service has a volume whose target is /app or
#     under it, or if the postgres service has no volume targeting
#     POSTGRES_TARGET.
#   MODE "mounts": JSON is a bare array from
#     `docker inspect --format '{{json .Mounts}}'`. Fails if any mount's
#     Destination is /app or under it.
check_mounts_json() {
  local mode="$1" label="$2" json errors
  json="$(cat)"
  # `if errors=$(...)` (not a bare assignment) so a nonzero python exit
  # doesn't trip `set -e` before the failure message below ever runs.
  if errors="$(MODE="$mode" POSTGRES_TARGET="$POSTGRES_TARGET" python3 -c '
import json, os, sys

mode = os.environ["MODE"]
postgres_target = os.environ["POSTGRES_TARGET"]
data = json.load(sys.stdin)
errors = []


def targets_app(target):
    return target == "/app" or target.startswith("/app/")


if mode == "compose":
    services = data.get("services", {})
    pg_ok = False
    for name, svc in services.items():
        for vol in (svc.get("volumes") or []):
            target = vol.get("target", "")
            if name == "postgres":
                if target == postgres_target:
                    pg_ok = True
                continue
            if targets_app(target):
                errors.append(f"service {name}: volume targets {target}")
    if not pg_ok:
        errors.append(
            f"postgres service: missing persistent mount to {postgres_target}"
        )
else:
    for mount in (data or []):
        target = mount.get("Destination", "")
        if targets_app(target):
            errors.append(f"mount targets {target}")

for e in errors:
    print(e)
sys.exit(1 if errors else 0)
' <<<"$json")"; then
    return 0
  fi
  fail "$label failed structural mount checks:
$errors"
}

render_and_check_config() {
  log "rendering effective compose config (structured JSON)"
  if ! compose config --format json | check_mounts_json "compose" "rendered prod config"; then
    CONFIG_CHECK="FAILED"
    exit 1
  fi
  log "no service volume targets /app, and the persistent Postgres mount is present"
  CONFIG_CHECK="pass"
}

# --- Schema gate and migration (#191) ----------------------------------------
# The database must be at the migration head of the ref being deployed. Checked
# after checkout and before the build, so a refusal leaves images and containers
# as they were. One operator at a time is assumed: nothing here locks out a
# migration run by hand at the same moment.
database_sql() {
  compose exec -T postgres psql -U ingestion_user -d ingestion_db \
    -v ON_ERROR_STOP=1 -tAc "$1"
}

# The applied head; nothing for a database never migrated.
database_head() {
  local table
  table="$(database_sql "SELECT to_regclass('ingestion_service.alembic_version')")" \
    || return 1
  [[ -n "$table" ]] || return 0
  database_sql "SELECT string_agg(version_num, ',' ORDER BY version_num) FROM ingestion_service.alembic_version"
}

read_schema_state() {
  local out
  SCHEMA_CURRENT="$(database_head)" || fail "cannot read the database's migration head"
  out="$(python3 -I "$SCHEMA_TOOL" "$REPO_ROOT/migrations/versions" "$SCHEMA_CURRENT")" \
    || fail "cannot compare the database with the migrations of $GIT_SHA"
  {
    read -r SCHEMA_EXPECTED
    read -r SCHEMA_STATE
    read -r SCHEMA_PENDING || SCHEMA_PENDING=""
  } <<<"$out"
}

check_schema() {
  if [[ -z "$(compose ps -q --status running postgres)" ]]; then
    if [[ "$MODE" != "deploy" || "$MIGRATE" != 1 ]]; then
      SCHEMA_CHECK="FAILED: postgres not running"
      fail "cannot check the database schema: the postgres service is not running. Start it, or use --deploy --migrate"
    fi
    compose up -d --wait postgres || fail "could not start the postgres service"
  fi
  read_schema_state
  local at="${SCHEMA_CURRENT:-no migration}"
  case "$SCHEMA_STATE" in
    current)
      SCHEMA_CHECK="pass (at $SCHEMA_EXPECTED)"
      log "database schema is at $SCHEMA_EXPECTED, as $GIT_SHA needs"
      ;;
    behind)
      SCHEMA_CHECK="migration pending: $SCHEMA_PENDING"
      [[ "$MIGRATE" == 1 ]] || fail "the database is at $at; $GIT_SHA needs $SCHEMA_EXPECTED.
Pending: $SCHEMA_PENDING
Nothing was built or deployed. To back up, migrate and deploy, repeat the command with --deploy --migrate."
      log "database is at $at; --deploy --migrate applies: $SCHEMA_PENDING"
      ;;
    *)
      SCHEMA_CHECK="FAILED: database newer than the code"
      fail "the database is at $at, which $GIT_SHA does not have: it is newer than the code.
Nothing was built or deployed. Deploy a ref that has that migration, or downgrade first with the
images now in place (back up first; a downgrade can drop data):
  GIT_SHA=rollback BUILD_DATE=rollback docker compose ${COMPOSE_FILES[*]} run --rm --no-deps ingestion_service uv run --no-sync alembic downgrade $SCHEMA_EXPECTED"
      ;;
  esac
}

restart_services() {
  [[ -z "$1" ]] && return 0
  # Word splitting is wanted: one service name per line.
  # shellcheck disable=SC2086
  compose start $1 || log "WARNING: could not restart: $(echo $1)"
}

# Writes the dump beside its final name and keeps it only if it can be read.
# It holds repository content, so only the operator may read it.
backup_database() {
  local dump="$1"
  (
    umask 077
    mkdir -p "$(dirname "$dump")" \
      && compose exec -T postgres pg_dump -U ingestion_user -d ingestion_db -Fc > "$dump.partial" \
      && [[ -s "$dump.partial" ]] \
      && compose exec -T postgres pg_restore --list < "$dump.partial" > /dev/null \
      && mv -n "$dump.partial" "$dump"
  ) || { rm -f "$dump.partial"; return 1; }
}

migrate_database() {
  local stopped dump
  MIGRATED_FROM="${SCHEMA_CURRENT:-base}"
  stopped="$(compose ps --services --status running | grep -vx postgres || true)"
  if [[ -n "$stopped" ]]; then
    log "stopping the application services: $(echo $stopped)"
    # shellcheck disable=SC2086
    compose stop $stopped || { restart_services "$stopped"; fail "could not stop the services"; }
  fi

  dump="$BACKUP_DIR/ingestion-db-pre-$SCHEMA_EXPECTED-$(date -u +%Y%m%dT%H%M%SZ).dump"
  log "backing up the database to $dump"
  if ! backup_database "$dump"; then
    MIGRATION_RESULT="not run: backup failed"
    BACKUP_RESULT="FAILED"
    restart_services "$stopped"
    fail "the backup failed, so nothing was migrated. Services that were running were restarted."
  fi
  BACKUP_RESULT="$dump"

  log "alembic upgrade head (from $MIGRATED_FROM)"
  if ! compose run --rm --no-deps -T ingestion_service uv run --no-sync alembic upgrade head; then
    read_schema_state
    MIGRATION_RESULT="FAILED (database at ${SCHEMA_CURRENT:-no migration})"
    restart_services "$stopped"
    fail "the upgrade failed. It runs in one transaction; the database is at ${SCHEMA_CURRENT:-no migration}.
Services that were running were restarted. Backup: $dump"
  fi
  read_schema_state
  if [[ "$SCHEMA_STATE" != "current" ]]; then
    MIGRATION_RESULT="FAILED (database at ${SCHEMA_CURRENT:-no migration})"
    fail "after the upgrade the database is at ${SCHEMA_CURRENT:-no migration}, not $SCHEMA_EXPECTED.
The services are left stopped. Backup: $dump"
  fi
  MIGRATION_RESULT="$MIGRATED_FROM -> $SCHEMA_EXPECTED"
  log "database migrated: $MIGRATION_RESULT"
}

# --- Step 9: build ------------------------------------------------------------
build_images() {
  log "building prod images"
  if ! compose build; then
    BUILD_CHECK="FAILED"
    fail "docker compose build failed"
  fi
  BUILD_CHECK="pass"
}

# --- Step 10: verify OCI revision labels on the freshly built images -------
# `docker compose images -q <svc>` looks up the image via each service's
# CONTAINER, not the build output -- it fails outright ("failed to retrieve
# image for container ...") when a container doesn't exist yet, and would
# report the OLD image's ID/label for a service whose previous-release
# container is still running (exactly the state we're in right before
# `up -d`, every normal `--check`/`--deploy` run). Confirmed live: --check
# failed here with old prod containers still up. Resolve the image
# reference from parsed compose config instead -- config-derived, so it
# never depends on container state -- and inspect that image directly.
#
# compose_image_name is pure (no docker calls) so it's testable in
# isolation; get_project_name does the one docker call this step needs.
compose_image_name() {
  local project="$1" svc="$2"
  printf '%s-%s\n' "$project" "$svc"
}

get_project_name() {
  compose config --format json | python3 -c '
import json, sys
print(json.load(sys.stdin)["name"])
'
}

verify_built_image_labels() {
  log "verifying OCI revision labels on built images"
  local project_name svc image_ref label
  project_name="$(get_project_name)" || { BUILT_LABELS_CHECK="FAILED"; fail "could not determine the compose project name"; }
  for svc in "${SERVICES[@]}"; do
    image_ref="$(compose_image_name "$project_name" "$svc")"
    if ! label="$(docker image inspect "$image_ref" \
      --format '{{ index .Config.Labels "org.opencontainers.image.revision" }}' 2>/dev/null)"; then
      BUILT_LABELS_CHECK="FAILED: could not inspect $image_ref"
      fail "could not inspect built image '$image_ref' for service $svc -- expected docker compose build to tag it as <project>-<service> when no explicit 'image:' is set in the compose file"
    fi
    if [[ "$label" != "$GIT_SHA" ]]; then
      BUILT_LABELS_CHECK="FAILED: $svc revision '$label' != '$GIT_SHA'"
      fail "$svc built image ($image_ref) revision label '$label' != requested GIT_SHA '$GIT_SHA'"
    fi
    log "  $svc: image $image_ref revision=$label (matches)"
  done
  BUILT_LABELS_CHECK="pass"
}

# --- Step 11: deploy ----------------------------------------------------------
# Services such as llm_service and ingestion_service install their
# dependencies when the container starts, so `up -d` can report a failed
# `depends_on: service_healthy` dependency while that container is still
# starting normally (issue #555). `up -d` is idempotent, so retry it within
# the --health-timeout-seconds budget, then require every container to be
# running before any verification step starts.
deploy() {
  log "deploying: docker compose up -d (up to ${HEALTH_TIMEOUT_SECONDS}s for slow starts)"
  local start=$SECONDS
  until compose up -d; do
    if (( SECONDS - start >= HEALTH_TIMEOUT_SECONDS )); then
      fail "docker compose up -d still failing after ${HEALTH_TIMEOUT_SECONDS}s; not running: $(containers_not_running)"
    fi
    log "up -d did not complete (a service may still be starting); retrying in ${HEALTH_POLL_INTERVAL_SECONDS}s"
    sleep "$HEALTH_POLL_INTERVAL_SECONDS"
  done
  until [[ -z "$(containers_not_running)" ]]; do
    if (( SECONDS - start >= HEALTH_TIMEOUT_SECONDS )); then
      fail "containers not running after ${HEALTH_TIMEOUT_SECONDS}s: $(containers_not_running)"
    fi
    sleep "$HEALTH_POLL_INTERVAL_SECONDS"
  done
  log "all application containers are running"
}

containers_not_running() {
  local name running out=""
  for name in "${CONTAINERS[@]}"; do
    running="$(docker inspect "$name" --format '{{.State.Running}}' 2>/dev/null || true)"
    [[ "$running" == "true" ]] || out+="$name "
  done
  printf '%s' "${out% }"
}

# The Postgres image must be the one pinned in the checkout's .env, never a
# floating tag (issue #555): the data directory carries the collation version
# of the image it was created on.
POSTGRES_IMAGE=""
check_postgres_image() {
  local pinned resolved
  resolved="$(compose config --format json | python3 -c 'import json,sys; print(json.load(sys.stdin)["services"]["postgres"]["image"])')" \
    || fail "cannot resolve the Postgres image from the rendered Compose config"
  POSTGRES_IMAGE="$resolved"
  pinned="$(sed -n 's/^FOUNDRY_PGVECTOR_TAG=//p' "$REPO_ROOT/.env" 2>/dev/null | tail -n 1)"
  if [[ -z "$pinned" ]]; then
    log "Postgres image: $resolved (no FOUNDRY_PGVECTOR_TAG pinned in .env)"
    return 0
  fi
  if [[ "$resolved" != "pgvector/pgvector:$pinned" ]]; then
    fail "Postgres image resolves to '$resolved' but .env pins 'pgvector/pgvector:$pinned'; clear FOUNDRY_PGVECTOR_TAG from the shell"
  fi
  log "Postgres image: $resolved (matches the .env pin)"
}

# --- Step 12: verify running image revision labels --------------------------
verify_running_image_labels() {
  log "verifying OCI revision labels on running containers"
  local name image_id label
  for name in "${CONTAINERS[@]}"; do
    image_id="$(docker inspect "$name" --format '{{.Image}}')"
    label="$(docker image inspect "$image_id" \
      --format '{{ index .Config.Labels "org.opencontainers.image.revision" }}')"
    if [[ "$label" != "$GIT_SHA" ]]; then
      RUNNING_LABELS_CHECK="FAILED: $name revision '$label' != '$GIT_SHA'"
      fail "$name running image revision label '$label' != requested GIT_SHA '$GIT_SHA'"
    fi
    log "  $name: image $image_id revision=$label (matches)"
  done
  RUNNING_LABELS_CHECK="pass"
}

# --- Step 13: verify no source mounts on running containers -----------------
verify_no_running_source_mounts() {
  log "verifying no source bind mounts on running containers"
  local name
  for name in "${CONTAINERS[@]}"; do
    docker inspect "$name" --format '{{json .Mounts}}' \
      | check_mounts_json "mounts" "running container $name"
  done
  log "no running container has a volume mount targeting /app"
  RUNNING_MOUNTS_CHECK="pass"
}

# --- Step 14: health checks --------------------------------------------------
# Polls each endpoint for up to HEALTH_TIMEOUT_SECONDS (a time budget, not a
# fixed attempt count) -- a container with `depends_on: condition:
# service_healthy` can legitimately take longer than a few seconds to become
# reachable right after `up -d`. Confirmed live: 5 attempts x 3s (15s total)
# was too short and aborted a --deploy run whose actual deploy had already
# succeeded (image labels and mounts were verified before this step ever
# ran); the endpoint in question returned 200 on its own about a minute
# later.
health_check_all() {
  log "checking service health endpoints (up to ${HEALTH_TIMEOUT_SECONDS}s per endpoint)"
  local url status elapsed start failures=""
  for url in "${HEALTH_ENDPOINTS[@]}"; do
    start=$SECONDS
    status=""
    elapsed=0
    while true; do
      status="$(curl -s -o /dev/null -w '%{http_code}' -m 10 "$url" 2>/dev/null || true)"
      elapsed=$((SECONDS - start))
      [[ "$status" == "200" ]] && break
      (( elapsed >= HEALTH_TIMEOUT_SECONDS )) && break
      sleep "$HEALTH_POLL_INTERVAL_SECONDS"
    done
    if [[ "$status" == "200" ]]; then
      log "  $url -> 200 (after ${elapsed}s)"
    else
      log "  $url -> never returned 200 within ${HEALTH_TIMEOUT_SECONDS}s (last status: $status)"
      failures+="${url} (last status: ${status}); "
    fi
  done
  if [[ -n "$failures" ]]; then
    HEALTH_CHECK="FAILED: $failures"
    fail "one or more health endpoints never returned 200 within ${HEALTH_TIMEOUT_SECONDS}s: $failures"
  fi
  HEALTH_CHECK="pass"
}

# --- Step 15: corpus persistence check --------------------------------------
# Uses env vars + stdin (not string interpolation into Python source) so
# nothing in REPO_ID/the HTTP response body can break out of a quoted
# Python literal.
verify_corpus_present() {
  [[ -n "$REPO_ID" ]] || { log "no --repo-id given, skipping corpus check"; CORPUS_CHECK="skipped (no repo-id)"; return; }
  log "verifying corpus for repo_id=$REPO_ID is still present"
  local body status
  body="$(curl -s -m 15 "http://localhost:8001/v1/repos")" || fail "failed to reach ingestion_service /v1/repos"
  status="$(REPO_ID="$REPO_ID" python3 -c '
import json, os, sys
repos = json.load(sys.stdin)
target = os.environ["REPO_ID"]
for r in repos:
    if r.get("id") == target:
        print(r.get("status", "unknown"))
        sys.exit(0)
print("not_found")
' <<<"$body" 2>/dev/null || echo "unknown")"
  [[ "$status" == "completed" ]] || fail "repo_id $REPO_ID is not present/completed (status: $status)"
  log "  repo_id $REPO_ID status=completed"
  CORPUS_CHECK="pass (status=completed)"
}

# --- Step 16: RAG smoke query -------------------------------------------------
run_smoke_query() {
  if [[ "$NO_MODEL" == 1 ]]; then
    SMOKE_RESULT="skipped (--no-model)"
    log "$SMOKE_RESULT"
    return 0
  fi
  [[ -n "$REPO_ID" ]] || { log "no --repo-id given, skipping RAG smoke query"; SMOKE_RESULT="skipped (no repo-id)"; return; }
  log "running RAG smoke query against repo_id=$REPO_ID"
  local payload response
  payload="$(REPO_ID="$REPO_ID" SMOKE_QUERY="$SMOKE_QUERY" python3 -c '
import json, os
print(json.dumps({"query": os.environ["SMOKE_QUERY"], "repo_id": os.environ["REPO_ID"]}))
')"
  response="$(curl -s -m 60 -X POST "http://localhost:8004/v1/rag" \
    -H "Content-Type: application/json" -d "$payload")" \
    || fail "RAG smoke query request failed"
  if grep -q '"answer"' <<<"$response"; then
    log "  RAG smoke query returned an answer"
    SMOKE_RESULT="pass"
  else
    fail "RAG smoke query did not return an answer: $response"
  fi
}

# --- Step 17: release-record skeleton ---------------------------------------
write_release_summary() {
  # $1: the script's exit code, passed by the on_exit trap (0 on a clean
  # --deploy completion; nonzero if a post-deploy step failed). Always
  # called once DEPLOY_STARTED=1 -- including on failure -- so a post-deploy
  # hiccup (e.g. a health-check timing race) never discards the evidence
  # that build/provenance/mount checks already passed.
  local exit_code="${1:-0}"
  local record_status="complete"
  local outcome="--deploy completed successfully"
  if [[ "$exit_code" != "0" ]]; then
    record_status="incomplete"
    outcome="--deploy exited early (code $exit_code) -- see the fields below for exactly which step; re-run to confirm current state before trusting this as final"
  fi

  local out_path="$RECORD_DIR/$(date -u +%Y-%m-%d)-${RELEASE_LABEL}.md"
  log "writing release record to $out_path (outside the repo checkout -- see --record-dir)"
  mkdir -p "$RECORD_DIR"

  local restore="**FILL IN**" downgrade=""
  if [[ "$MIGRATED_FROM" != "" && "$MIGRATION_RESULT" == *"->"* ]]; then
    restore="not if the downgrade below is used; otherwise restore the backup"
    downgrade="- Before deploying the rollback SHA, with this release's images: \`GIT_SHA=rollback BUILD_DATE=rollback docker compose ${COMPOSE_FILES[*]} run --rm --no-deps ingestion_service uv run --no-sync alembic downgrade $MIGRATED_FROM\` (a downgrade can drop data)"
  fi

  local name pre_deploy_rows=""
  for name in "${CONTAINERS[@]}"; do
    pre_deploy_rows+="| ${name} | ${PREV_IMAGE_ID[$name]:-none} | ${PREV_REVISION[$name]:-none} |
"
  done

  cat > "$out_path" <<SUMMARY
---
title: "Production Release Record: ${RELEASE_LABEL}"
date: $(date -u +%Y-%m-%d)
type: release-record
status: ${record_status}
tags: [release, production, provenance]
related:
  - "[Production Docker Compose Release Process](/DOCS/deployment/production-docker-compose.md)"
---

# ${RELEASE_LABEL}

**Outcome: ${outcome}**

Generated by \`scripts/prod-refresh.sh --deploy\` (WP-D1, issue #111). Written to \`${RECORD_DIR}\`,
outside the repo checkout, so this deploy never leaves the production working tree dirty. Copy
this into \`DOCS/releases/\` via a normal branch + PR if you want it versioned. Fields marked
**FILL IN** require human judgment and were not determined by the script. This record is always
written once a deploy has actually started (image build + provenance checks already passed) --
even if a later step like a health-check timing race fails, so evidence is never silently lost.

## Identity

- Release: ${RELEASE_LABEL}
- Native Linux overlay (1 enabled, 0 disabled): ${LINUX_ENABLED}
- Approved runtime SHA: ${GIT_SHA}
- Approved tag/ref: ${REF}
- Build date: ${BUILD_DATE}
- Operator: **FILL IN**

## Pre-deploy state (captured before checkout)

- Previous runtime SHA: ${PREV_GIT_SHA}

| Container | Previous image ID | Previous OCI revision |
| --- | --- | --- |
${pre_deploy_rows}

## Release classification

- DB migration: ${MIGRATION_RESULT}
- DB backup: ${BACKUP_RESULT}
- Repo re-ingestion: **FILL IN**
- Graph rebuild: **FILL IN**
- Vector re-embedding: **FILL IN**
- Config change: **FILL IN**
- Cadence: **FILL IN** (normal release / ad hoc refresh -- see "Deployment cadence" in
  DOCS/deployment/production-docker-compose.md; if ad hoc, name the qualifying gate criterion and
  the issue it fixes)

## Deployment validation (script-verified; reflects what actually happened, not an assumption)

- Rendered Compose config + Postgres mount checked: ${CONFIG_CHECK}
- Database schema at the ref's migration head: ${SCHEMA_CHECK}
- Postgres image: ${POSTGRES_IMAGE:-not resolved}
- Build completed: ${BUILD_CHECK}
- Built-image OCI revision labels match ${GIT_SHA}: ${BUILT_LABELS_CHECK}
- Running-container OCI revision labels match ${GIT_SHA}: ${RUNNING_LABELS_CHECK}
- Application source bind mounts absent (running containers): ${RUNNING_MOUNTS_CHECK}
- Health checks: ${HEALTH_CHECK} (${HEALTH_ENDPOINTS[*]})
- Corpus persistence check: ${CORPUS_CHECK}
- RAG smoke query: ${SMOKE_RESULT}

## RAG smoke query

- Repo ID: ${REPO_ID:-none}
- Query: ${SMOKE_QUERY}
- Result: ${SMOKE_RESULT:-not run}

## Rollback point

- Rollback SHA/tag: ${PREV_GIT_SHA}
- Rollback command tested: no
- DB restore required for rollback: ${restore}
${downgrade}
- Notes: **FILL IN**
SUMMARY
  log "release record written -- fill in the FILL IN fields before considering this release fully recorded"
}

main() {
  parse_args "$@"

  require_clean_tree
  capture_pre_deploy_state
  resolve_and_checkout_ref
  set_release_metadata
  configure_linux
  render_and_check_config
  check_postgres_image
  check_client_network
  check_schema
  build_images
  verify_built_image_labels

  if [[ "$MODE" == "check" ]]; then
    log "--check complete: ref $GIT_SHA is buildable and provenance-clean. Not deployed."
    exit 0
  fi

  # From here on, the on_exit trap always writes a release record -- even if
  # a later step fails -- since the checks that matter most for "is this a
  # safe deploy" (build, image provenance) have already passed.
  DEPLOY_STARTED=1
  if [[ "$SCHEMA_STATE" == "behind" ]]; then
    migrate_database
  fi
  deploy
  if [[ "$LINUX_ENABLED" == 1 ]]; then
    verify_clients "$(get_project_name)"
  fi
  verify_running_image_labels
  verify_no_running_source_mounts
  health_check_all
  verify_corpus_present
  run_smoke_query

  log "--deploy complete: $RELEASE_LABEL ($GIT_SHA) is live and verified."
}

# Allow this script to be sourced (e.g. by scripts/test-prod-refresh.sh)
# without running main -- only run main (and only re-exec from /tmp) when
# executed directly.
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
  reexec_from_tmp_if_needed "$@"
  main "$@"
fi
