"""Contract upload and inbox endpoints."""

import hashlib
import uuid
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Clause, Contract, ContractStatus, JobKind, ReviewStatus
from app.guardrails.rate_limits import rate_limited
from app.jobs import queue

router = APIRouter(prefix="/contracts", tags=["contracts"])

ALLOWED = {
    ".pdf": ("application/pdf", b"%PDF"),
    ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", b"PK\x03\x04"),
}
CHUNK = 64 * 1024


class ContractSummary(BaseModel):
    id: uuid.UUID
    filename: str
    doc_type: str | None
    status: ContractStatus
    error: str | None
    size_bytes: int
    uploaded_by: str
    created_at: datetime
    updated_at: datetime
    # The newest review of this contract, so a list can link to it.
    latest_review_id: uuid.UUID | None = None
    latest_review_status: ReviewStatus | None = None


class ClauseOut(BaseModel):
    id: uuid.UUID
    ordinal: int
    heading: str | None
    text: str
    page: int | None
    clause_type: str | None


class ContractDetail(ContractSummary):
    page_count: int | None
    hidden_text_flag_count: int
    key_fields: dict[str, Any] | None
    extraction_model: str | None
    extraction_prompt_versions: dict[str, str] | None
    clauses: list[ClauseOut]


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def _summary(c: Contract) -> ContractSummary:
    out = ContractSummary.model_validate(c, from_attributes=True)
    if c.reviews:  # ordered by started_at
        out.latest_review_id, out.latest_review_status = c.reviews[-1].id, c.reviews[-1].status
    return out


@router.post(
    "",
    operation_id="uploadContract",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limited("upload"))],
    responses={
        413: {"description": "File too large"},
        415: {"description": "Not a PDF or DOCX"},
        429: {"description": "Too many uploads this minute"},
    },
)
def upload_contract(
    request: Request,
    session: SessionDep,
    file: Annotated[UploadFile, File(description="A contract as PDF or DOCX")],
) -> ContractSummary:
    settings = request.app.state.settings
    filename = Path(file.filename or "").name
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Upload a .pdf or .docx file")

    data = bytearray()
    while chunk := file.file.read(CHUNK):
        data.extend(chunk)
        if len(data) > settings.max_upload_bytes:
            limit_mb = settings.max_upload_bytes // (1024 * 1024)
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, f"Files are limited to {limit_mb} MB")
    content_type, magic = ALLOWED[ext]
    if not bytes(data[: len(magic)]) == magic:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, f"File is not a valid {ext} document")

    digest = hashlib.sha256(data).hexdigest()
    storage = Path(settings.storage_dir)
    storage.mkdir(parents=True, exist_ok=True)
    path = storage / f"{digest}{ext}"
    if not path.exists():
        path.write_bytes(data)

    contract = Contract(
        filename=filename,
        content_type=content_type,
        sha256=digest,
        size_bytes=len(data),
        storage_path=str(path),
    )
    session.add(contract)
    session.flush()
    # The worker ingests and extracts; a review starts separately (POST /reviews).
    queue.enqueue(session, JobKind.prepare_contract, contract.id)
    return _summary(contract)


@router.get("", operation_id="listContracts")
def list_contracts(session: SessionDep) -> list[ContractSummary]:
    rows = session.scalars(
        select(Contract).options(selectinload(Contract.reviews)).order_by(Contract.created_at.desc())
    ).all()
    return [_summary(c) for c in rows]


@router.get("/{contract_id}", operation_id="getContract", responses={404: {"description": "Not found"}})
def get_contract(contract_id: uuid.UUID, session: SessionDep) -> ContractDetail:
    contract = session.get(Contract, contract_id)
    if contract is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Contract not found")
    clauses = session.scalars(
        select(Clause).where(Clause.contract_id == contract_id).order_by(Clause.ordinal)
    ).all()
    doc = contract.document
    return ContractDetail(
        **_summary(contract).model_dump(),
        page_count=doc.page_count if doc else None,
        hidden_text_flag_count=len(doc.hidden_text_flags) if doc else 0,
        key_fields=contract.key_fields,
        extraction_model=contract.extraction_model,
        extraction_prompt_versions=contract.extraction_prompt_versions,
        clauses=[ClauseOut.model_validate(c, from_attributes=True) for c in clauses],
    )
