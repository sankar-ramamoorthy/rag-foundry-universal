#!/usr/bin/env bash
# Run Foundry and the investigation runtime together, in throwaway containers
# with a mock model (spec 030, T060). See README.md.
set -euo pipefail

usage() {
  echo "usage: run.sh --runtime-repo DIR --work NEW_DIR [--runtime-commit C]" >&2
  echo "  [--old-runtime-commit C] [--foundry-commit C] [--old-foundry-commit C]" >&2
  echo "  [--keep]" >&2
  exit 2
}

runtime_repo="" work="" keep=""
runtime_commit=b0a1c4a
old_runtime_commit=9ac3f16a0828
foundry_commit=HEAD
old_foundry_commit=1c02f64
while (($#)); do
  case $1 in
    --runtime-repo) runtime_repo=${2:?}; shift 2 ;;
    --work) work=${2:?}; shift 2 ;;
    --runtime-commit) runtime_commit=${2:?}; shift 2 ;;
    --old-runtime-commit) old_runtime_commit=${2:?}; shift 2 ;;
    --foundry-commit) foundry_commit=${2:?}; shift 2 ;;
    --old-foundry-commit) old_foundry_commit=${2:?}; shift 2 ;;
    --keep) keep=1; shift ;;
    *) usage ;;
  esac
done
[[ -n $runtime_repo && -n $work ]] || usage

harness=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
foundry=$(git -C "$harness" rev-parse --show-toplevel)

if [[ -e $work && -n $(ls -A "$work") ]]; then
  echo "the work directory must be new or empty: $work" >&2
  exit 1
fi
# Never reuse or remove anything an earlier run, or anyone else, left behind.
existing=$(
  docker ps -a --format '{{.Names}}' | grep -E '^t060' || true
  docker volume ls --format '{{.Name}}' | grep -E '^t060' || true
  docker network ls --format '{{.Name}}' | grep -E '^t060' || true
)
if [[ -n $existing ]]; then
  printf 'Docker already has t060 resources; remove them first:\n%s\n' "$existing" >&2
  exit 1
fi

mkdir -p "$work"
work=$(cd -- "$work" && pwd)
mkdir -p "$work"/{foundry,old-foundry,runtime,old-runtime,fixtures,out,empty}
export T060_WORK=$work T060_HARNESS=$harness

export_commit() { git -C "$1" archive "$2" | tar -x -C "$3"; }
full_sha() { git -C "$1" rev-parse --verify "$2^{commit}"; }
foundry_sha=$(full_sha "$foundry" "$foundry_commit")
old_foundry_sha=$(full_sha "$foundry" "$old_foundry_commit")
runtime_sha=$(full_sha "$runtime_repo" "$runtime_commit")
export_commit "$foundry" "$foundry_sha" "$work/foundry"
export_commit "$foundry" "$old_foundry_sha" "$work/old-foundry"
export_commit "$runtime_repo" "$runtime_sha" "$work/runtime"

# Throwaway settings. The .env goes into the export, never into a checkout.
token=$(openssl rand -hex 24)
cat >"$work/foundry/.env" <<ENV
EMBEDDING_PROVIDER=ollama
OLLAMA_BASE_URL=http://host.docker.internal:11434
OLLAMA_EMBED_MODEL=mxbai-embed-large:latest
OLLAMA_MODEL=mock-model:latest
VECTOR_DIMENSION=1024
INVESTIGATE_BACKEND=http
INVESTIGATE_RUN_SECRET=$(openssl rand -hex 32)
INVESTIGATION_SERVICE_URL=http://investigation-gate:8081
INVESTIGATION_SERVICE_TOKEN=$token
ENV
cat >"$work/runtime.env" <<ENV
PERIAGENT_API_TOKEN=$token
PERIAGENT_FOUNDRY_URL=http://investigation-gate:8080
PERIAGENT_CONFIRM_FOUNDRY_URL=http://investigation-gate:8080
LLM_GATEWAY_URL=http://investigation-gate:8080
ENV
echo 'PERIAGENT_REPO_IDS=' >"$work/policy.env"
for name in alpha beta gamma delta; do
  mkdir -p "$work/fixtures/$name"
  printf '"""%s fixture."""\n\n\ndef %s_marker():\n    return "%s"\n' \
    "$name" "$name" "$name" >"$work/fixtures/$name/app.py"
  printf '# %s\n\nA fixture repository.\n' "$name" >"$work/fixtures/$name/README.md"
done

# shellcheck source=env.sh
. "$harness/env.sh"

cleanup() {
  local status=$?
  if [[ -n $keep ]]; then
    echo "kept: containers, volumes, networks and images named t060*"
  else
    rc down -v >/dev/null 2>&1 || true
    fc down -v --remove-orphans >/dev/null 2>&1 || true
    docker volume ls --format '{{.Name}}' | grep -E '^t060' |
      xargs -r docker volume rm >/dev/null || true
    docker images --format '{{.Repository}}:{{.Tag}}' |
      grep -E '^(t060-|periagent:t060-)' | xargs -r docker rmi >/dev/null || true
  fi
  exit "$status"
}
trap cleanup EXIT

echo "== building images (logs in $work/out)"
label() { # the preflight requires the full commit on each release image
  printf 'FROM %s\nLABEL org.opencontainers.image.revision=%s\n' "$1" "$2" |
    docker build -q -t "$1" - >/dev/null
}
synced() { # resolve dependencies at build time: the test networks have no egress
  printf 'FROM %s\nRUN cd /app/%s && uv sync\n' "$1" "$2" |
    docker build -t "$3" -f - "$work/empty" >>"$work/out/build.log" 2>&1
}
docker build --target service -t periagent:t060-new "$work/runtime" \
  >"$work/out/build.log" 2>&1
label periagent:t060-new "$runtime_sha"

old_tag=${old_runtime_commit:0:12}
if ! docker image inspect "periagent:$old_tag" >/dev/null 2>&1; then
  old_sha=$(full_sha "$runtime_repo" "$old_runtime_commit")
  export_commit "$runtime_repo" "$old_sha" "$work/old-runtime"
  docker build --target service -t periagent:t060-old "$work/old-runtime" \
    >>"$work/out/build.log" 2>&1
  label periagent:t060-old "$old_sha"
  old_tag=t060-old
fi
export T060_OLD_TAG=$old_tag

fc build investigation_gate ingestion_service vector_store_service llm_service \
  rag_orchestrator frontend >>"$work/out/build.log" 2>&1
synced t060-ingestion:synced ingestion_service t060-ingestion:synced
synced t060-vector:synced vector_store_service t060-vector:synced
synced t060-orchestrator:synced rag_orchestrator t060-orchestrator:synced
docker build -f "$work/old-foundry/rag_orchestrator/Dockerfile" \
  -t t060-orchestrator-old:base "$work/old-foundry" >>"$work/out/build.log" 2>&1
synced t060-orchestrator-old:base rag_orchestrator t060-orchestrator-old:synced
label t060-gate:synced "$foundry_sha"
label t060-orchestrator:synced "$foundry_sha"
label t060-orchestrator-old:synced "$old_foundry_sha"
printf 'FROM %s\nRUN pip install -q playwright==1.49.1\n' \
  mcr.microsoft.com/playwright/python:v1.49.1-noble |
  docker build -t t060-browser - >>"$work/out/build.log" 2>&1

echo "== starting the isolated stack"
# The schema first: the ingestion service does not start without it.
fc up -d --no-build postgres >"$work/out/up.log" 2>&1
fc run --rm --no-deps -T --entrypoint sh ingestion_service -c \
  'cd /app && /app/ingestion_service/.venv/bin/alembic -c /app/alembic.ini upgrade head' \
  >>"$work/out/up.log" 2>&1
fc up -d --no-build --wait postgres mock tap driver ingestion_service \
  vector_store_service llm_service rag_orchestrator frontend investigation_gate \
  probe >>"$work/out/up.log" 2>&1

for container in t060-llm t060-ingestion t060-orchestrator t060-vector \
  t060-driver t060-probe; do
  if docker exec "$container" python3 -c \
    'import socket; socket.create_connection(("1.1.1.1", 443), 3)' 2>/dev/null; then
    echo "$container can reach the internet; stopping" >&2
    exit 1
  fi
done

echo "== checks (foundry ${foundry_sha:0:12}, runtime ${runtime_sha:0:12})"
python3 -I -u "$harness/t060.py" old_runtime new_listed unrestricted no_model \
  expiry mixed_and_rollback canary | tee "$work/out/run.txt"
