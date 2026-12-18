"""Cases: create (POST /cases), list (GET /cases) and read one (GET /cases/{id}).
HTTP only; the upload checks live in service/uploads.py, the reading in service/cases.py."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, status

from priorauth.api import limits
from priorauth.api.deps import (
    CurrentUser,
    Runtime,
    case_row_dep,
    fetcher_dep,
    require,
    runtime_dep,
    storage_dep,
)
from priorauth.api.errors import ApiError
from priorauth.api.limits import limiter
from priorauth.api.models import (
    CaseDetail,
    CaseKpis,
    CaseList,
    CaseSummary,
    CreateCaseRequest,
    CreateCaseResponse,
    StepInfo,
    document_infos,
)
from priorauth.api.routes._audit import record_case_event
from priorauth.schemas import Approval
from priorauth.service.cases import CaseRecord, case_kpis, case_record, case_summaries
from priorauth.service.uploads import (
    Fetcher,
    Upload,
    create_case,
    create_sample_case,
)
from priorauth.storage import Storage, open_database
from priorauth.storage.db import Database
from priorauth.tracing import trace_url

router = APIRouter(tags=["cases"])

__all__ = ["case_detail", "database_dep", "fetcher_dep", "router", "storage_dep"]

PAGE_SIZE = 20
RouteFilter = Literal["standard", "expedited", "request_documents", "not_eligible"]
RiskFilter = Literal["low", "medium", "high"]
SortKey = Literal["updated", "case", "status", "route", "risk"]


def database_dep() -> Database:
    db = open_database()
    if db is None:
        raise ApiError(503, "database_not_configured", "DATABASE_URL is not set.")
    return db


@router.post(
    "/cases",
    status_code=status.HTTP_201_CREATED,
    response_model=CreateCaseResponse,
    responses={413: {}, 415: {}, 422: {}, 429: {}, 503: {}},
)
@limiter.limit(limits.CREATE_CASE)
def post_case(
    request: Request,
    body: CreateCaseRequest,
    user: Annotated[CurrentUser, Depends(require("cases:create"))],
    storage: Annotated[Storage, Depends(storage_dep)],
    db: Annotated[Database, Depends(database_dep)],
    fetcher: Annotated[Fetcher, Depends(fetcher_dep)],
) -> CreateCaseResponse:
    if body.sample_case is not None:
        case_id = create_sample_case(body.sample_case, as_of=body.as_of, storage=storage, db=db)
        source, documents = "sample", None
    else:
        uploads = [Upload(f.url, f.name) for f in body.files or []]
        case_id = create_case(uploads, as_of=body.as_of, storage=storage, db=db, fetcher=fetcher)
        source, documents = "upload", len(uploads)
    counts = {} if documents is None else {"documents": documents}
    record_case_event(request, user, "case.created", case_id, source=source, **counts)
    return CreateCaseResponse(case_id=case_id)


@router.get("/cases", dependencies=[Depends(require("cases:read"))], response_model=CaseList)
def list_cases(
    runtime: Annotated[Runtime, Depends(runtime_dep)],
    status: Annotated[str | None, Query(max_length=32)] = None,
    q: Annotated[str | None, Query(max_length=64, description="Part of a case id")] = None,
    route: RouteFilter | None = None,
    risk: RiskFilter | None = None,
    sort: SortKey = "updated",
    order: Literal["asc", "desc"] = "desc",
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
) -> CaseList:
    """One page of cases. route and risk filter on the rules engine's readiness; sort by
    updated, case, status, route (most urgent first when desc) or risk (score)."""
    records, total = case_summaries(
        runtime.graph,
        runtime.db,
        status=status,
        q=q,
        route=route,
        risk=risk,
        sort=sort,
        order=order,
        offset=(page - 1) * PAGE_SIZE,
        limit=PAGE_SIZE,
    )
    items = [
        CaseSummary(
            case_id=r.row["case_id"],
            status=r.row["status"],
            as_of=r.row["as_of"],
            route=r.route,
            risk=r.risk,
            risk_score=r.risk_score,
            member=r.member,
            updated_at=r.row["updated_at"],
        )
        for r in records
    ]
    return CaseList(items=items, total=total, page=page, page_size=PAGE_SIZE)


@router.get("/cases/kpis", dependencies=[Depends(require("cases:read"))], response_model=CaseKpis)
def get_case_kpis(runtime: Annotated[Runtime, Depends(runtime_dep)]) -> CaseKpis:
    """Counts for the dashboard's cards, over every case."""
    k = case_kpis(runtime.graph, runtime.db)
    return CaseKpis(
        awaiting_review=k.awaiting_review,
        missing_documents=k.missing_documents,
        high_risk=k.high_risk,
        approved=k.approved,
        total=k.total,
    )


def case_detail(rec: CaseRecord) -> CaseDetail:
    s = rec.state
    return CaseDetail(
        case_id=rec.row["case_id"],
        status=rec.row["status"],
        as_of=rec.row["as_of"],
        updated_at=rec.row["updated_at"],
        waiting_for_approval=rec.waiting,
        current_step=rec.current_step,
        documents=document_infos(rec.documents, s.documents if s else []),
        steps=[StepInfo(seq=x["seq"], step=x["step"], at=x["created_at"]) for x in rec.steps],
        facts=s.facts if s else [],
        readiness=s.readiness if s else None,
        packet=s.packet if s else None,
        approval=s.approval if s else Approval(),
        reviewer_account_closed=rec.reviewer_closed,
        reviewer_chat=s.reviewer_chat if s else [],
        guards=s.guards if s else None,
        errors=s.errors if s else [],
        packet_saved=rec.packet is not None,
        run_id=rec.run_id,
        trace_url=trace_url(rec.run_id) if rec.run_id else None,
    )


def load_case_detail(runtime: Runtime, case_id: str) -> CaseDetail:
    rec = case_record(runtime.graph, runtime.db, case_id)
    if rec is None:
        raise ApiError(404, "case_not_found", "No case with this id.")
    return case_detail(rec)


@router.get(
    "/cases/{case_id}",
    dependencies=[Depends(require("cases:read"))],
    response_model=CaseDetail,
    responses={404: {}},
)
def get_case(
    case_id: str,
    runtime: Annotated[Runtime, Depends(runtime_dep)],
    _row: Annotated[dict, Depends(case_row_dep)],
) -> CaseDetail:
    return load_case_detail(runtime, case_id)
