"""The investigation runtime's evidence reads (spec 030, FR-020 to FR-023; #551).

The four reads the runtime uses, each requiring a per-run evidence pass. The
investigation gate forwards the runtime here when no repository list is
configured. The handlers are the existing ones; this module only decides whether
the read is allowed and at which generation.
"""

import logging
from typing import Optional

import httpx
from fastapi import APIRouter, Request
from fastapi.exceptions import HTTPException
from fastapi.responses import JSONResponse

from src.api.v1 import routes, source_routes
from src.core import evidence_pass
from src.core.config import get_settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/investigation-evidence/repos/{repo_id}")


def _refusal(status: int, code: str, message: str) -> JSONResponse:
    logger.info("investigation evidence refused: %s", code)
    return JSONResponse(
        {"error_code": code, "message": message}, status_code=status
    )


def _refused_pass() -> JSONResponse:
    # One answer for every cause: it must not say which check failed.
    return _refusal(403, "EVIDENCE_PASS_REFUSED", "evidence pass refused")


def _changed() -> JSONResponse:
    return _refusal(409, "GENERATION_MISMATCH", "Repository generation changed")


def _not_ready() -> JSONResponse:
    return _refusal(
        404, "GENERATION_UNAVAILABLE", "No completed generation is available"
    )


def _unreachable() -> JSONResponse:
    return _refusal(
        503, "REPOSITORY_SERVICE_UNAVAILABLE", "repository service unavailable"
    )


async def _admit(repo_id: str, request: Request) -> str | JSONResponse:
    """The generation this request may read, or the refusal to return."""
    # Read from the request, never declared as a parameter: a validation error
    # would echo the value.
    tokens = request.headers.getlist(evidence_pass.HEADER)
    claims = (
        evidence_pass.verify(get_settings().INVESTIGATE_RUN_SECRET, tokens[0])
        if len(tokens) == 1
        else None
    )
    if claims is None or claims[0] != repo_id:
        return _refused_pass()
    generation = claims[1]
    if any(v != generation for v in request.query_params.getlist("generation_id")):
        return _refused_pass()
    url = f"{get_settings().INGESTION_SERVICE_URL}/v1/repos/{repo_id}/generation"
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(url)
            response.raise_for_status()
            data = response.json()
        current = data.get("ingestion_id")
        ready = data.get("generation_status") == "ready" and current
    except (httpx.HTTPError, ValueError, AttributeError):
        return _unreachable()
    if not ready:
        return _not_ready()
    return generation if current == generation else _changed()


@router.get("/orient")
async def orient(repo_id: str, request: Request):
    admitted = await _admit(repo_id, request)
    if isinstance(admitted, JSONResponse):
        return admitted
    try:
        body = await routes.get_repo_orient(repo_id)
    except HTTPException as exc:
        if exc.status_code == 404:
            return _not_ready()
        if exc.status_code == 409:
            return _refusal(409, "ORIENT_UNAVAILABLE", "ORIENT is not available")
        return _unreachable()
    # ORIENT takes no generation, so the answer itself is checked.
    return body if body.get("ingestion_id") == admitted else _changed()


@router.get("/source/files")
async def source_files(
    repo_id: str,
    request: Request,
    pattern: str = "**",
    limit: int = 50,
    cursor: Optional[str] = None,
):
    admitted = await _admit(repo_id, request)
    if isinstance(admitted, JSONResponse):
        return admitted
    return await source_routes.source_files(repo_id, admitted, pattern, limit, cursor)


@router.get("/source/read")
async def source_read(
    repo_id: str,
    request: Request,
    path: str,
    start_line: Optional[int] = None,
    end_line: Optional[int] = None,
):
    admitted = await _admit(repo_id, request)
    if isinstance(admitted, JSONResponse):
        return admitted
    return await source_routes.source_read(
        repo_id, path, admitted, start_line, end_line
    )


@router.get("/locate")
async def locate(
    repo_id: str,
    request: Request,
    query: str,
    limit: int = 20,
    include_definitions: bool = True,
    cursor: Optional[str] = None,
):
    admitted = await _admit(repo_id, request)
    if isinstance(admitted, JSONResponse):
        return admitted
    return await source_routes.locate(
        repo_id, query, admitted, limit, include_definitions, cursor
    )
