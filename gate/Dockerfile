# Foundry investigation gate (spec 023, T302): a path-allowlist reverse proxy
# between the separate investigation runtime and Foundry's services. Build
# context is ./gate. It holds no credential and no service address: upstream
# names come from the environment, and traffic carries its own authentication.

FROM nginxinc/nginx-unprivileged:1.27-alpine

# The image renders /etc/nginx/templates/*.template with the environment at
# start. NGINX_ENTRYPOINT_LOCAL_RESOLVERS exports NGINX_LOCAL_RESOLVERS (the
# container's DNS resolvers) for request-time upstream lookup, so the gate
# starts whether or not any upstream exists yet.
ENV NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1

# Upstream names (Compose service names and the runtime's network alias).
ENV ORCHESTRATOR_URL=http://rag_orchestrator:8000 \
    LLM_SERVICE_URL=http://llm_service:8000 \
    RUNTIME_URL=http://periagent:8088

# Limits. Body limits are margins over the services' own (gateway 1 MiB, runtime
# 16 KiB). Read timeouts are idle time between reads, not call deadlines.
ENV GATE_RUNTIME_SIDE_MAX_BODY=1536k \
    GATE_GATEWAY_READ_TIMEOUT=330s \
    GATE_FOUNDRY_SIDE_MAX_BODY=32k \
    GATE_FOUNDRY_SIDE_READ_TIMEOUT=60s

COPY nginx.conf /etc/nginx/nginx.conf
COPY --chmod=755 docker-entrypoint.d/25-gate-policy.sh /docker-entrypoint.d/
COPY policy.awk /etc/nginx/policy.awk
COPY snippets/proxy-common.conf /etc/nginx/snippets/proxy-common.conf
COPY templates/default.conf.template /etc/nginx/templates/default.conf.template

ARG GIT_SHA=unknown
ARG BUILD_DATE=unknown
ARG RELEASE_VERSION=dev
ENV APP_GIT_SHA=${GIT_SHA} \
    APP_BUILD_DATE=${BUILD_DATE} \
    APP_RELEASE_VERSION=${RELEASE_VERSION}

LABEL org.opencontainers.image.source="https://github.com/sankar-ramamoorthy/rag-foundry-universal" \
      org.opencontainers.image.title="foundry-investigation-gate" \
      org.opencontainers.image.description="Foundry investigation gate (path-allowlist proxy between the investigation runtime and Foundry)" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.revision="${GIT_SHA}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.version="${RELEASE_VERSION}"

EXPOSE 8080 8081
