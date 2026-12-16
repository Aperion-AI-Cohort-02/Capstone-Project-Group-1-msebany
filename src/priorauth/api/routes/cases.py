"""POST /cases: create a case from client uploads or a sample case. HTTP only; the checks
live in service/uploads.py."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status

from priorauth.api.errors import ApiError
from priorauth.api.models import CreateCaseRequest, CreateCaseResponse
from priorauth.config import get_settings
from priorauth.service.uploads import (
    BlobUrlFetcher,
    Fetcher,
    Upload,
    create_case,
    create_sample_case,
)
from priorauth.storage import Storage, get_storage, open_database
from priorauth.storage.db import Database

router = APIRouter(tags=["cases"])


def storage_dep() -> Storage:
    return get_storage()


def database_dep() -> Database:
    db = open_database()
    if db is None:
        raise ApiError(503, "database_not_configured", "DATABASE_URL is not set.")
    return db


def fetcher_dep() -> Fetcher:
    return BlobUrlFetcher(get_settings().blob_read_write_token)


@router.post(
    "/cases",
    status_code=status.HTTP_201_CREATED,
    response_model=CreateCaseResponse,
    responses={413: {}, 415: {}, 422: {}, 503: {}},
)
def post_case(
    body: CreateCaseRequest,
    storage: Annotated[Storage, Depends(storage_dep)],
    db: Annotated[Database, Depends(database_dep)],
    fetcher: Annotated[Fetcher, Depends(fetcher_dep)],
) -> CreateCaseResponse:
    if body.sample_case is not None:
        case_id = create_sample_case(body.sample_case, as_of=body.as_of, storage=storage, db=db)
    else:
        uploads = [Upload(f.url, f.name) for f in body.files or []]
        case_id = create_case(uploads, as_of=body.as_of, storage=storage, db=db, fetcher=fetcher)
    return CreateCaseResponse(case_id=case_id)
