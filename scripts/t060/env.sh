# shellcheck shell=bash
# Compose wrappers for the two isolated projects. Sourced by run.sh and t060.py
# with T060_WORK and T060_HARNESS set. Each runs in an emptied environment, so no
# setting from the caller's shell reaches either project.
_t060_env() {
  env -i PATH="$PATH" HOME="$HOME" \
    ${DOCKER_CONFIG:+DOCKER_CONFIG="$DOCKER_CONFIG"} \
    ${DOCKER_HOST:+DOCKER_HOST="$DOCKER_HOST"} \
    T060_WORK="$T060_WORK" T060_HARNESS="$T060_HARNESS" "$@"
}

fc() {
  local f="$T060_WORK/foundry"
  _t060_env ${T060_UPSTREAM:+T060_UPSTREAM="$T060_UPSTREAM"} \
    ${T060_ORCH_IMAGE:+T060_ORCH_IMAGE="$T060_ORCH_IMAGE"} \
    docker compose -p t060 --project-directory "$f" \
    --env-file "$f/.env" --env-file "$T060_WORK/policy.env" \
    -f "$f/docker-compose.yml" -f "$f/docker-compose.investigation.yml" \
    -f "$T060_HARNESS/foundry.override.yml" \
    --profile investigation --profile frontend "$@"
}

rc() {
  local r="$T060_WORK/runtime"
  _t060_env PERIAGENT_VERSION="${PAV:-t060-new}" \
    docker compose -p t060-runtime --project-directory "$r" \
    --env-file "$T060_WORK/runtime.env" --env-file "$T060_WORK/policy.env" \
    -f "$r/compose.yaml" -f "$r/compose.foundry.yaml" \
    -f "$T060_HARNESS/runtime.override.yml" "$@"
}
