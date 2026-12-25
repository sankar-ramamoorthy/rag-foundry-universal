from fastapi import FastAPI
from shared.runtime_provenance import install_version_route
from src.api.v1.investigation_evidence import router as evidence_pass_router
from src.api.v1.product_graph_routes import router as product_graph_router
from src.api.v1.product_investigate import router as investigate_router
from src.api.v1.product_models import router as models_router
from src.api.v1.product_routes import router as product_router
from src.api.v1.routes import router
from src.api.v1.source_routes import router as source_router

app = FastAPI(title="RAG Orchestrator")
install_version_route(app, "rag_orchestrator")

app.include_router(router, prefix="/v1")
app.include_router(source_router, prefix="/v1")
app.include_router(product_router, prefix="/v1")
app.include_router(product_graph_router, prefix="/v1")
app.include_router(investigate_router, prefix="/v1")
app.include_router(evidence_pass_router, prefix="/v1")
app.include_router(models_router, prefix="/v1")


@app.get("/health")
def health_check():
    return {"status": "ok"}
