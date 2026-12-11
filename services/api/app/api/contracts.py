"""Contract upload and inbox endpoints."""

import hashlib
import uuid
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Request, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Clause, Contract, ContractStatus

router = APIRouter(prefix="/contracts", tags=["contracts"])

ALLOWED = {
    ".pdf": ("application/pdf", b"%PDF"),
    ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", b"PK\x03\x04"),
}
CHUNK = 64 * 1024

# Runs after an upload is stored: ingest, then extract. Set by create_app; None means "store only".
ContractProcessor = Callable[[uuid.UUID], None]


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
    return ContractSummary.model_validate(c, from_attributes=True)


@router.post(
    "",
    operation_id="uploadContract",
    status_code=status.HTTP_201_CREATED,
    responses={413: {"description": "File too large"}, 415: {"description": "Not a PDF or DOCX"}},
)
def upload_contract(
    request: Request,
    session: SessionDep,
    background: BackgroundTasks,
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
    session.commit()

    processor: ContractProcessor | None = request.app.state.contract_processor
    if processor is not None:
        background.add_task(processor, contract.id)
    return _summary(contract)


@router.get("", operation_id="listContracts")
def list_contracts(session: SessionDep) -> list[ContractSummary]:
    rows = session.scalars(select(Contract).order_by(Contract.created_at.desc())).all()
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
