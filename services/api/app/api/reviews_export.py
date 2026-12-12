"""Download a finished review as a Word document (risk memo and tracked changes)."""

import uuid
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Response, status

from app import audit
from app.api.contracts import SessionDep
from app.auth.deps import CurrentUser
from app.db.models import Review, ReviewStatus
from app.export import build_docx

router = APIRouter(prefix="/reviews", tags=["reviews"])

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@router.get(
    "/{review_id}/export.docx",
    operation_id="exportReviewDocx",
    response_class=Response,
    responses={
        200: {"content": {DOCX: {"schema": {"type": "string", "format": "binary"}}}},
        404: {"description": "Not found"},
        409: {"description": "The review is not finished"},
    },
)
def export_docx(review_id: uuid.UUID, session: SessionDep, user: CurrentUser) -> Response:
    review = session.get(Review, review_id)
    if review is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Review not found")
    if review.status != ReviewStatus.done:
        raise HTTPException(status.HTTP_409_CONFLICT, f"The review is {review.status}, not done")
    content = build_docx(review)
    audit.record(
        session,
        "export.docx",
        actor=user.name,
        role=user.role,
        target_type="review",
        target_id=review.id,
        review_id=review.id,
    )
    session.commit()
    name = f"{Path(review.contract.filename).stem}-redlines.docx"
    plain = name.encode("ascii", "replace").decode().replace('"', "'")
    disposition = f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name)}"
    return Response(content, media_type=DOCX, headers={"Content-Disposition": disposition})
