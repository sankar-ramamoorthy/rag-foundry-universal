# rag_orchestrator/src/core/investigation_http.py
"""
HTTP adapter from Foundry to the separate investigation service (issue #439).

Written against the service's contract version 0.13.0-draft (0.12.0-draft is
still accepted during spec 030's transition). The contract file
is not part of this repository; tests/contracts/investigation_consumer.json is
Foundry's own statement of what is sent and read, and pins the file's SHA-256
for scripts/check_investigation_contract.py (spec 023).

What the adapter guarantees:
- the service address and bearer token are used only here. They never appear in
  an exception message, in anything this adapter logs, or in anything returned
  to the browser. (The httpx library itself logs each request URL at INFO, as it
  does for every service call in the orchestrator; the token is never in a URL.)
- every run ID is checked to be a UUID before it is placed in a path;
- success and error bodies share a 512 KiB decoded limit and a total deadline;
- unknown error codes, completion values and stop reasons are tolerated (the
  schema says clients must), while a malformed or unexpected body is refused;
- the evidence a completed run returns is converted to Foundry's own types and
  scope-checked by the caller; nothing from the service is trusted for scope.
"""

import asyncio
import logging
import re
import zlib
from io import BytesIO
from typing import Literal, NoReturn, Optional
from urllib.parse import quote
from uuid import UUID, uuid4

import httpx
from pydantic import BaseModel, Field, ValidationError

from src.core.config import get_settings
from src.core import evidence_pass
from src.core.investigation_options import Execution, RuntimeCapabilities
from src.core.investigation import (
    BackendBusy,
    BackendRefused,
    BackendUnavailable,
    CitationNotFound,
    UpstreamCitation,
    UpstreamEvidence,
    UpstreamFinding,
    UpstreamRejection,
    UpstreamRun,
)

logger = logging.getLogger(__name__)

# The service documents a 262,144-byte response limit; allow headroom for
# framing but refuse anything near unbounded.
MAX_RESPONSE_BYTES = 524_288
REQUEST_TIMEOUT = httpx.Timeout(30.0)

EvidenceMode = Literal["live", "fixture"]

# Every submission selects the Foundry gateway (spec 023, FR-005). The service
# treats an absent value as its own direct model aliases, so it is always sent,
# and a refusal is never retried without it.
LLM_ENDPOINT = "foundry"

# Setting names Foundry knows. A `field` outside this set is never shown.
_SETTINGS = frozenset(
    {
        "model_calls",
        "tool_calls",
        "model_bytes",
        "max_total_tokens",
        "planning_context_tokens",
        "max_refusals",
        "wall_seconds",
        "action_mode",
        "max_cost_usd",
        "max_tokens",
        "timeout_seconds",
        "temperature",
        "top_p",
        "seed",
        "reasoning",
        "provider_context_tokens",
    }
)
_DECIMAL = re.compile(r"[0-9]{1,12}(\.[0-9]{1,6})?")
_CODE = re.compile(r"[a-z0-9_]{1,64}")


# --- response shapes (extra fields are ignored; the service may add some) -----


class _Citation(BaseModel):
    model_config = {"extra": "ignore"}

    id: str
    repo_id: str
    generation_id: str
    path: str
    start_line: int
    end_line: int


class _Finding(BaseModel):
    model_config = {"extra": "ignore"}

    statement: str
    citations: list[_Citation] = Field(default_factory=list)


class _Unsupported(BaseModel):
    model_config = {"extra": "ignore"}

    statement: str
    reasons: list[str] = Field(default_factory=list)


class _Rejected(BaseModel):
    model_config = {"extra": "ignore"}

    finding_statement: str
    reason: str


class _Answer(BaseModel):
    model_config = {"extra": "ignore"}

    completion: str
    stop_reason: str
    findings: list[_Finding] = Field(default_factory=list)
    unresolved: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    unsupported: list[_Unsupported] = Field(default_factory=list)
    rejected_citations: list[_Rejected] = Field(default_factory=list)


class _Provenance(BaseModel):
    model_config = {"extra": "ignore"}

    repo_id: str
    generation_id: str


class _Failure(BaseModel):
    model_config = {"extra": "ignore"}

    code: str


class _Run(Execution):
    model_config = {"extra": "ignore"}

    status: str
    repo_id: str
    evidence_mode: EvidenceMode
    provenance: Optional[_Provenance] = None
    answer: Optional[_Answer] = None
    failure: Optional[_Failure] = None


class _Submitted(BaseModel):
    model_config = {"extra": "ignore"}

    run_id: str


class _CitationBody(BaseModel):
    model_config = {"extra": "ignore"}

    citation: _Citation
    text: str
    evidence_mode: EvidenceMode


def _uuid_or_unavailable(value: str) -> str:
    try:
        return str(UUID(value))
    except (ValueError, AttributeError, TypeError) as exc:
        raise BackendUnavailable("run id is not a UUID") from exc


def _error_detail(response: httpx.Response) -> dict:
    """The service's `detail` object, or an empty one. Never raises."""
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        return {}
    return detail if isinstance(detail, dict) else {}


def _number(value) -> Optional[str]:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str) and _DECIMAL.fullmatch(value):
        return value
    return None


def _setting_refused(detail: dict) -> str:
    """Foundry's sentence for a refused setting. Only a known field name and a
    numeric limit or range are taken from the service."""
    field = detail.get("field")
    if not isinstance(field, str) or field not in _SETTINGS:
        return "The investigation service refused a setting."
    if field == "max_cost_usd" and detail.get("code") == "unsupported_setting":
        message = detail.get("message")
        for prefix, label in {
            "price_not_declared": "No price is declared for this model.",
            "price_currency_mismatch": "The declared price must be in USD.",
            "price_expires_too_soon": "The price expires before this run can finish.",
        }.items():
            if isinstance(message, str) and message.startswith(prefix):
                return label
    limit = detail.get("limit")
    shown = _number(limit)
    if isinstance(limit, list) and len(limit) == 2:
        low, high = _number(limit[0]), _number(limit[1])
        shown = f"{low} to {high}" if low and high else None
    suffix = f" (limit: {shown})" if shown else ""
    return f"The investigation service refused the setting {field}{suffix}."


def _selection_refused(detail: dict) -> str:
    field = detail.get("field")
    if field == "model_alias":
        return "The investigation service cannot use the configured model connection."
    if field == "repo_id":
        return (
            "The investigation service is not configured to investigate this "
            "repository."
        )
    if field == "llm_endpoint":
        return "No model gateway is configured for the investigation service."
    # No field, or one Foundry does not know: never inferred to be a repository.
    return "The investigation service refused this selection."


def _too_large() -> NoReturn:
    logger.warning("investigation service response exceeded the size cap")
    raise BackendUnavailable("the investigation response was too large")


def _response_decoder(headers: httpx.Headers):
    coding = headers.get("content-encoding", "identity").strip().lower()
    if coding == "identity":
        return None
    if coding == "gzip":
        return zlib.decompressobj(zlib.MAX_WBITS | 16)
    if coding == "deflate":
        return zlib.decompressobj()
    raise httpx.DecodingError("unsupported content encoding")


def _wire_length(headers: httpx.Headers, *, compressed: bool) -> int | None:
    declared = headers.get("content-length")
    if declared is None:
        return None
    if not re.fullmatch(r"[0-9]{1,20}", declared):
        raise httpx.RemoteProtocolError("invalid response length")
    length = int(declared)
    if not compressed and length > MAX_RESPONSE_BYTES:
        _too_large()
    return length


async def _read_body(response: httpx.Response, deadline: float) -> bytes:
    """Read one bounded body. Content-Length describes encoded octets only."""
    decoder = _response_decoder(response.headers)
    expected = _wire_length(response.headers, compressed=decoder is not None)
    if response.is_stream_consumed:
        # In-memory transports can supply a response already decoded by HTTPX.
        chunks = response.aiter_bytes()
        if decoder is not None:
            decoder = None
            expected = None
    else:
        chunks = response.aiter_raw()

    # aiter_bytes(chunk_size=...) can inflate an entire input block before
    # splitting it. Limit zlib itself to the remaining budget plus one sentinel
    # byte (max_length=0 would mean unlimited). Never flush unbounded output.
    body = BytesIO()
    received = 0
    loop = asyncio.get_running_loop()
    async for chunk in chunks:
        # Buffered reads can complete synchronously without yielding to the timer.
        if loop.time() >= deadline:
            raise asyncio.TimeoutError
        received += len(chunk)
        remaining = MAX_RESPONSE_BYTES - body.tell()
        if decoder is not None:
            chunk = decoder.decompress(chunk, remaining + 1)
            if decoder.unused_data:
                raise httpx.DecodingError("trailing compressed data")
        if len(chunk) > remaining:
            _too_large()
        body.write(chunk)

    if expected is not None and received != expected:
        raise httpx.RemoteProtocolError("response length mismatch")
    if decoder is not None and not decoder.eof:
        raise httpx.DecodingError("incomplete compressed response")
    return body.getvalue()


class HttpInvestigationBackend:
    def __init__(
        self,
        base_url: str,
        token: str,
        model_alias: str,
        *,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        base = base_url.strip().rstrip("/")
        if not base.startswith(("http://", "https://")):
            raise ValueError("the investigation service URL must be http or https")
        self._base = base
        self._token = token
        self._alias = model_alias
        self._transport = transport

    def __repr__(self) -> str:  # never print the address or token
        return "HttpInvestigationBackend(<configured>)"

    # --- transport ---------------------------------------------------------

    async def _request(
        self, method: str, path: str, *, json: Optional[dict] = None, headers=None
    ) -> httpx.Response:
        merged = {
            "Authorization": f"Bearer {self._token}",
            "Accept-Encoding": "identity",
            **(headers or {}),
        }
        seconds = get_settings().INVESTIGATE_DEADLINE_SECONDS
        deadline = asyncio.get_running_loop().time() + seconds

        async def exchange() -> httpx.Response:
            async with (
                httpx.AsyncClient(
                    timeout=REQUEST_TIMEOUT, transport=self._transport
                ) as client,
                client.stream(
                    method, f"{self._base}{path}", json=json, headers=merged
                ) as response,
            ):
                body = await _read_body(response, deadline)
                # The parsers need only status and decoded JSON. Reusing wire
                # headers would risk a second decompression.
                return httpx.Response(response.status_code, content=body)

        try:
            return await asyncio.wait_for(exchange(), timeout=seconds)
        except (httpx.HTTPError, asyncio.TimeoutError, zlib.error) as exc:
            # Only the exception type is logged: its text can hold the address.
            logger.warning("investigation service unreachable: %s", type(exc).__name__)
            raise BackendUnavailable(
                "the investigation service is unreachable"
            ) from exc

    def _fail(self, response: httpx.Response, *, citation: bool = False):
        """Translate a non-success response into one of Foundry's exceptions."""
        status, detail = response.status_code, _error_detail(response)
        code = detail.get("code") if isinstance(detail.get("code"), str) else ""
        logger.warning("investigation service answered %s", status)
        if status == 401:
            # A rejected token is an operator problem; say nothing about it.
            raise BackendUnavailable("authorization to the service failed")
        if status == 409 and code == "run_in_progress":
            raise BackendBusy("another investigation is running")
        if status == 409 and code == "run_authorization_used":
            raise BackendRefused(
                "This deployment has no further investigation runs available."
            )
        if status == 422 and code == "unavailable_selection":
            raise BackendRefused(_selection_refused(detail))
        if status == 422 and code in (
            "invalid_setting",
            "over_ceiling",
            "unsupported_setting",
        ):
            raise BackendRefused(_setting_refused(detail))
        if status == 503 and code == "llm_unavailable":
            raise BackendRefused(
                "The model gateway is unavailable to the investigation service. "
                "Try again later."
            )
        if status in (500, 503) and code == "ceilings_unavailable":
            raise BackendRefused(
                "The investigation service could not apply its limits. Try again."
            )
        if status == 409 and code == "idempotency_conflict":
            raise BackendRefused(
                "The investigation service already has a different submission "
                "under this request."
            )
        if status == 404 and citation and code == "citation_not_found":
            raise CitationNotFound(code)
        raise BackendUnavailable(f"the investigation service answered {status}")

    @staticmethod
    def _parse(model, response: httpx.Response):
        try:
            body = response.json()
            if not isinstance(body, dict):
                raise ValueError("not an object")
            return model.model_validate(body)
        except (ValueError, ValidationError) as exc:
            logger.warning("investigation service sent an unexpected body")
            raise BackendUnavailable(
                "the investigation response was malformed"
            ) from exc

    # --- the interface -----------------------------------------------------

    async def capabilities(self) -> RuntimeCapabilities:
        response = await self._request("GET", "/v1/capabilities")
        if response.status_code != 200:
            self._fail(response)
        return self._parse(RuntimeCapabilities, response)

    async def submit(
        self,
        repo_id: str,
        generation_id: str,
        question: str,
        selection: Optional[dict] = None,
    ) -> str:
        if not selection and not self._alias:
            raise BackendRefused("Choose a connection and model for this run.")
        # A fresh key per user action: a retry by Foundry is never a replay.
        headers = {"Idempotency-Key": str(uuid4())}
        secret = get_settings().INVESTIGATE_RUN_SECRET
        if secret:
            # Spec 030: what this run may read. In a header only, never the body.
            headers[evidence_pass.HEADER] = evidence_pass.create(
                secret, repo_id, generation_id
            )
        response = await self._request(
            "POST",
            "/v1/investigations",
            json={
                "repo_id": repo_id,
                "question": question,
                # The name of an approved gateway connection.
                **(selection or {"model_alias": self._alias}),
                "llm_endpoint": LLM_ENDPOINT,
                # The generation the user was shown: the service ends the run
                # `stale_generation` before any model call if it differs.
                "expected_generation_id": generation_id,
            },
            headers=headers,
        )
        if response.status_code not in (200, 202):
            self._fail(response)
        return _uuid_or_unavailable(self._parse(_Submitted, response).run_id)

    async def status(self, upstream_run_id: str) -> UpstreamRun:
        run_id = _uuid_or_unavailable(upstream_run_id)
        response = await self._request("GET", f"/v1/investigations/{run_id}")
        if response.status_code != 200:
            self._fail(response)
        run = self._parse(_Run, response)
        execution = Execution.model_validate(
            run.model_dump(include=set(Execution.model_fields))
        )

        if run.status in ("queued", "running"):
            return UpstreamRun(
                execution=execution,
                state="running",
                repo_id=run.repo_id,
                evidence_mode=run.evidence_mode,
            )
        if run.status == "cancelled":
            return UpstreamRun(
                execution=execution,
                state="cancelled",
                repo_id=run.repo_id,
                evidence_mode=run.evidence_mode,
            )
        if run.status == "failed":
            code = run.failure.code if run.failure else ""
            return UpstreamRun(
                execution=execution,
                state="failed",
                repo_id=run.repo_id,
                failure_code=code if _CODE.fullmatch(code) else "unknown",
                evidence_mode=run.evidence_mode,
            )
        if run.status != "completed" or run.answer is None or run.provenance is None:
            raise BackendUnavailable("the investigation response was unexpected")

        answer = run.answer
        gaps = list(answer.unresolved)
        for item in answer.unsupported:
            why = f" ({'; '.join(item.reasons)})" if item.reasons else ""
            gaps.append(f"Unsupported statement: {item.statement}{why}")
        limitations = list(answer.limitations)
        if answer.rejected_citations:
            limitations.append(
                f"{len(answer.rejected_citations)} citation(s) were rejected "
                "during verification and are not shown"
            )
        return UpstreamRun(
            execution=execution,
            state="finished",
            repo_id=run.repo_id,
            provenance_repo_id=run.provenance.repo_id,
            rejected_citations=[
                UpstreamRejection(statement=r.finding_statement, reason=r.reason)
                for r in answer.rejected_citations
            ],
            completion=answer.completion,
            stop_reason=answer.stop_reason,
            observed_generation_id=run.provenance.generation_id,
            findings=[
                UpstreamFinding(
                    statement=finding.statement,
                    evidence=[
                        UpstreamEvidence(
                            path=c.path,
                            start_line=c.start_line,
                            end_line=c.end_line,
                            repo_id=c.repo_id,
                            generation_id=c.generation_id,
                            citation_id=c.id,
                        )
                        for c in finding.citations
                    ],
                )
                for finding in answer.findings
            ],
            open_gaps=gaps,
            limitations=limitations,
            evidence_mode=run.evidence_mode,
        )

    async def citation(
        self, upstream_run_id: str, citation_id: str
    ) -> UpstreamCitation:
        run_id = _uuid_or_unavailable(upstream_run_id)
        response = await self._request(
            "GET",
            f"/v1/investigations/{run_id}/citations/{quote(citation_id, safe='')}",
        )
        if response.status_code != 200:
            self._fail(response, citation=True)
        body = self._parse(_CitationBody, response)
        c = body.citation
        return UpstreamCitation(
            repo_id=c.repo_id,
            generation_id=c.generation_id,
            path=c.path,
            start_line=c.start_line,
            end_line=c.end_line,
            text=body.text,
            evidence_mode=body.evidence_mode,
        )
