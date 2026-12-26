import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from shared.runtime_provenance import install_version_route
from shared.schema_version import require_current
from src.api.v1 import ingestions, vectors
from src.core.config import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    # #191: refuse to serve a database whose schema this build does not match.
    engine = create_engine(get_settings().DATABASE_URL, poolclass=NullPool)
    try:
        await asyncio.to_thread(require_current, engine)
    finally:
        engine.dispose()
    yield


app = FastAPI(title="Vector Store Service", lifespan=lifespan)
install_version_route(app, "vector_store_service")

app.include_router(ingestions.router)
app.include_router(vectors.router)


# ✅ Health check endpoint for Docker
@app.get("/health")
def health_check():
    return {"status": "ok"}
