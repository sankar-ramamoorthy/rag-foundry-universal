# llm_service/Dockerfile
FROM astral/uv:python3.12-bookworm-slim

# #507: the service's own locked environment is built into the image and the
# container starts it directly. Nothing is resolved or downloaded at start.
WORKDIR /app/llm_service

# Copy dependency files first for better caching
COPY llm_service/pyproject.toml llm_service/uv.lock ./

# --locked fails the build if the lockfile no longer matches pyproject.toml
RUN uv sync --locked --no-dev

# Copy the package source
COPY shared /app/shared
COPY llm_service/ /app/llm_service/

# Set PYTHONPATH so imports work in Docker
ENV PYTHONPATH=/app:/app/llm_service \
    PATH=/app/llm_service/.venv/bin:$PATH

ARG GIT_SHA=unknown
ARG BUILD_DATE=unknown
ARG RELEASE_VERSION=dev

ENV APP_GIT_SHA=${GIT_SHA} \
    APP_BUILD_DATE=${BUILD_DATE} \
    APP_RELEASE_VERSION=${RELEASE_VERSION}

LABEL org.opencontainers.image.source="https://github.com/sankar-ramamoorthy/rag-foundry-universal" \
      org.opencontainers.image.url="https://github.com/sankar-ramamoorthy/rag-foundry-universal" \
      org.opencontainers.image.title="rag-foundry-universal" \
      org.opencontainers.image.description="Graph-aware RAG system for code repositories and documents" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.revision="${GIT_SHA}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.version="${RELEASE_VERSION}"

# Expose the FastAPI port
EXPOSE 8000

# Run the FastAPI app
CMD ["/app/llm_service/.venv/bin/uvicorn", "src.api.v1.main:app", \
     "--host", "0.0.0.0", "--port", "8000"]
