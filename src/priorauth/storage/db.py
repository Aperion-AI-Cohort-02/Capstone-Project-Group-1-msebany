"""Run metadata in a SQL database: cases, documents, steps, packets, approvals, chat, and
each document's numbered lines (document_text, the evidence viewer's cache).

Why: files (documents, packet files) live in Storage, but the API needs to list cases,
show a run's steps and its decision without reading blobs, and Vercel keeps no local disk.
SQLAlchemy Core (no ORM) keeps it small and lets the same code run on Postgres in
production (DATABASE_URL, psycopg driver) and on in-memory SQLite in offline tests.

The API's one-run-per-case lock is cases.status = "running" (claim_run): one conditional
UPDATE, so two requests on two instances cannot both win. updated_at doubles as the lease,
so a crashed run frees its case after RUN_LEASE.

Only an approved packet gets a packets row, and only the graph's save_packet node writes
it, right after Storage.save_packet_files. Free text (letters, chat) is stored here as it is
in Storage; none of it is ever logged.

The account tables (users, auth_tokens, audit_events) are in storage/accounts.py on this same
metadata; the import at the end of this file registers them, so create_all() always makes them.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from pydantic import SecretStr
from sqlalchemy import (
    JSON,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    create_engine,
    func,
    insert,
    or_,
    select,
    update,
)
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.pool import StaticPool

from priorauth.config import Settings, get_settings
from priorauth.schemas import Approval, Packet, Readiness, ReviewerMessage
from priorauth.storage.base import safe_part

metadata = MetaData()

RUNNING = "running"
RUN_LEASE = timedelta(minutes=10)  # longer than any request may stay open (Vercel: 300 s)


def _case_fk() -> Column:
    return Column("case_id", String(64), ForeignKey("cases.case_id"), nullable=False, index=True)


cases = Table(
    "cases",
    metadata,
    Column("case_id", String(64), primary_key=True),
    Column("as_of", Date, nullable=True),
    Column("status", String(32), nullable=False, default="new"),
    Column("created_at", DateTime, nullable=False, default=datetime.now),
    Column("updated_at", DateTime, nullable=False, default=datetime.now),
)
documents = Table(
    "documents",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    _case_fk(),
    Column("name", String(255), nullable=False),
    Column("storage_key", Text, nullable=False),
    Column("content_type", String(128), nullable=True),
    Column("size", Integer, nullable=False),
    Column("original_name", String(255), nullable=True),  # the uploader's name; display only
    Column("uploaded_at", DateTime, nullable=False, default=datetime.now),
    UniqueConstraint("case_id", "name", name="uq_documents_case_name"),
)
steps = Table(
    "steps",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    _case_fk(),
    Column("seq", Integer, nullable=False),
    Column("step", String(64), nullable=False),
    Column("created_at", DateTime, nullable=False, default=datetime.now),
)
packets = Table(
    "packets",
    metadata,
    Column("case_id", String(64), ForeignKey("cases.case_id"), primary_key=True),
    Column("route", String(32), nullable=False),
    Column("packet", JSON, nullable=False),
    Column("readiness", JSON, nullable=False),
    Column("location", Text, nullable=False),
    Column("saved_at", DateTime, nullable=False, default=datetime.now),
)
approvals = Table(
    "approvals",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    _case_fk(),
    Column("decision", String(32), nullable=False),
    Column("reviewer", String(255), nullable=True),
    Column("note", Text, nullable=True),
    Column("decided_at", DateTime, nullable=True),
)
chat = Table(
    "chat",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    _case_fk(),
    Column("role", String(32), nullable=False),
    Column("content", Text, nullable=False),
    Column("citations", JSON, nullable=False),
    Column("created_at", DateTime, nullable=False, default=datetime.now),
)

runs = Table(  # one row per graph run up to the gate; run_id is its LangSmith trace id
    "runs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    _case_fk(),
    Column("run_id", String(64), nullable=False),
    Column("started_at", DateTime, nullable=False, default=datetime.now),
)

document_text = Table(  # a document's numbered lines as intake read them (evidence viewer)
    "document_text",
    metadata,
    Column("document_id", Integer, ForeignKey("documents.id"), primary_key=True),
    Column("sha256", String(64), nullable=False),  # of the file the lines were read from
    Column("page_count", Integer, nullable=False),
    Column("pages", JSON, nullable=False),  # [{"page": int | None, "lines": [{number, text}]}]
    Column("created_at", DateTime, nullable=False, default=datetime.now),
)

# Dashboard sort keys stored in the cases table (route and risk live in checkpoints).
PAGE_SORT_COLUMNS = {
    "updated": cases.c.updated_at,
    "case": cases.c.case_id,
    "status": cases.c.status,
}


def engine_url(url: str) -> str:
    """Hosted Postgres gives postgres:// or postgresql://; SQLAlchemy needs the driver."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


def _make_engine(url: str) -> Engine:
    url = engine_url(url)
    if url in ("sqlite://", "sqlite:///:memory:"):  # one shared in-memory database (tests)
        return create_engine(url, poolclass=StaticPool, connect_args={"check_same_thread": False})
    return create_engine(url, pool_pre_ping=True)


def _rows(conn: Connection, query) -> list[dict[str, Any]]:
    return [dict(r._mapping) for r in conn.execute(query)]


class Database:
    def __init__(self, url: str | SecretStr, *, engine: Engine | None = None):
        raw = url.get_secret_value() if isinstance(url, SecretStr) else url
        self.engine = engine or _make_engine(raw)

    def create_all(self) -> None:
        metadata.create_all(self.engine)

    # --- writes ------------------------------------------------------------------------

    def _ensure_case(self, conn: Connection, case_id: str) -> None:
        safe_part(case_id, "case id")
        if conn.execute(select(cases.c.case_id).where(cases.c.case_id == case_id)).first():
            return
        conn.execute(insert(cases).values(case_id=case_id))

    def upsert_case(self, case_id: str, *, as_of: date | None = None, status: str | None = None):
        with self.engine.begin() as conn:
            self._ensure_case(conn, case_id)
            values: dict[str, Any] = {"updated_at": datetime.now()}
            if as_of is not None:
                values["as_of"] = as_of
            if status is not None:
                values["status"] = status
            conn.execute(update(cases).where(cases.c.case_id == case_id).values(**values))

    def add_document(
        self,
        case_id: str,
        name: str,
        storage_key: str,
        size: int,
        content_type: str | None = None,
        *,
        original_name: str | None = None,
    ) -> None:
        """Record an uploaded document; uploading the same name again replaces the row.
        name is the stored (server-side) name; original_name the uploader's, for display."""
        safe_part(name)
        values = {
            "storage_key": storage_key,
            "size": size,
            "content_type": content_type,
            "original_name": original_name,
        }
        with self.engine.begin() as conn:
            self._ensure_case(conn, case_id)
            where = (documents.c.case_id == case_id) & (documents.c.name == name)
            if conn.execute(select(documents.c.id).where(where)).first():
                conn.execute(
                    update(documents).where(where).values(**values, uploaded_at=datetime.now())
                )
            else:
                conn.execute(insert(documents).values(case_id=case_id, name=name, **values))

    def set_status(self, case_id: str, status: str) -> None:
        self.upsert_case(case_id, status=status)

    def claim_run(self, case_id: str, lease: timedelta = RUN_LEASE) -> str | None:
        """Mark an existing case as running, atomically. Returns the status it had (to
        restore on release), or None when another run holds it (or the case is unknown)."""
        now = datetime.now()
        with self.engine.begin() as conn:
            row = conn.execute(select(cases.c.status).where(cases.c.case_id == case_id)).first()
            if row is None:
                return None
            claimed = conn.execute(
                update(cases)
                .where(cases.c.case_id == case_id)
                .where(or_(cases.c.status != RUNNING, cases.c.updated_at < now - lease))
                .values(status=RUNNING, updated_at=now)
            )
            return row.status if claimed.rowcount == 1 else None

    def add_run(self, case_id: str, run_id: str) -> None:
        with self.engine.begin() as conn:
            self._ensure_case(conn, case_id)
            conn.execute(insert(runs).values(case_id=case_id, run_id=run_id))

    def add_step(self, case_id: str, step: str) -> int:
        """Append a step to the case's run; returns its 1-based sequence number."""
        with self.engine.begin() as conn:
            self._ensure_case(conn, case_id)
            last = conn.execute(
                select(func.max(steps.c.seq)).where(steps.c.case_id == case_id)
            ).scalar()
            seq = (last or 0) + 1
            conn.execute(insert(steps).values(case_id=case_id, seq=seq, step=step))
            return seq

    def clear_steps(self, case_id: str) -> None:
        """A case prepared again starts a new run: forget the old run's steps."""
        with self.engine.begin() as conn:
            conn.execute(steps.delete().where(steps.c.case_id == case_id))

    def save_packet_record(
        self, case_id: str, packet: Packet, readiness: Readiness, location: str
    ) -> None:
        """The approved packet's metadata. Called only by the graph's save_packet node."""
        values = {
            "route": packet.route.value,
            "packet": packet.model_dump(mode="json"),
            "readiness": readiness.model_dump(mode="json"),
            "location": location,
            "saved_at": datetime.now(),
        }
        with self.engine.begin() as conn:
            self._ensure_case(conn, case_id)
            if conn.execute(select(packets.c.case_id).where(packets.c.case_id == case_id)).first():
                conn.execute(update(packets).where(packets.c.case_id == case_id).values(**values))
            else:
                conn.execute(insert(packets).values(case_id=case_id, **values))
            conn.execute(
                update(cases)
                .where(cases.c.case_id == case_id)
                .values(status="saved", updated_at=datetime.now())
            )

    def add_approval(self, case_id: str, approval: Approval) -> None:
        with self.engine.begin() as conn:
            self._ensure_case(conn, case_id)
            conn.execute(
                insert(approvals).values(
                    case_id=case_id,
                    decision=approval.decision.value,
                    reviewer=approval.reviewer,
                    note=approval.note,
                    decided_at=approval.decided_at,
                )
            )

    def add_chat(self, case_id: str, message: ReviewerMessage) -> None:
        with self.engine.begin() as conn:
            self._ensure_case(conn, case_id)
            conn.execute(
                insert(chat).values(
                    case_id=case_id,
                    role=message.role,
                    content=message.content,
                    citations=list(message.citations),
                    created_at=message.at,
                )
            )

    def put_document_text(
        self, document_id: int, sha256: str, page_count: int, pages: list[dict[str, Any]]
    ) -> None:
        """Cache a document's numbered lines; replaces lines read from an older file."""
        values = {
            "sha256": sha256,
            "page_count": page_count,
            "pages": pages,
            "created_at": datetime.now(),
        }
        where = document_text.c.document_id == document_id
        with self.engine.begin() as conn:
            if conn.execute(select(document_text.c.document_id).where(where)).first():
                conn.execute(update(document_text).where(where).values(**values))
            else:
                conn.execute(insert(document_text).values(document_id=document_id, **values))

    # --- reads -------------------------------------------------------------------------

    def get_case(self, case_id: str) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            rows = _rows(conn, select(cases).where(cases.c.case_id == case_id))
        return rows[0] if rows else None

    def list_cases(self) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            return _rows(conn, select(cases).order_by(cases.c.case_id))

    def page_cases(
        self,
        *,
        status: str | None = None,
        q: str | None = None,
        offset: int = 0,
        limit: int | None = 20,
        sort: str = "updated",
        descending: bool = True,
    ) -> tuple[list[dict[str, Any]], int]:
        """Cases for the dashboard and the total matching; by default most recently changed
        first. sort: updated | case | status (case id breaks ties); limit None = every row.
        q matches part of the case id (cases hold no names to search)."""
        where = []
        if status:
            where.append(cases.c.status == status)
        if q:
            where.append(cases.c.case_id.contains(q, autoescape=True))
        column = PAGE_SORT_COLUMNS[sort]
        with self.engine.connect() as conn:
            total = conn.execute(select(func.count()).select_from(cases).where(*where)).scalar()
            q_rows = (
                select(cases)
                .where(*where)
                .order_by(column.desc() if descending else column.asc(), cases.c.case_id)
                .offset(offset)
            )
            if limit is not None:
                q_rows = q_rows.limit(limit)
            return _rows(conn, q_rows), int(total or 0)

    def get_document(self, case_id: str, doc_id: int) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            q = select(documents).where(documents.c.case_id == case_id, documents.c.id == doc_id)
            rows = _rows(conn, q)
        return rows[0] if rows else None

    def get_document_text(self, document_id: int) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            q = select(document_text).where(document_text.c.document_id == document_id)
            rows = _rows(conn, q)
        return rows[0] if rows else None

    def latest_run_id(self, case_id: str) -> str | None:
        with self.engine.connect() as conn:
            q = select(runs.c.run_id).where(runs.c.case_id == case_id).order_by(runs.c.id.desc())
            return conn.execute(q.limit(1)).scalar()

    def list_documents(self, case_id: str) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            q = select(documents).where(documents.c.case_id == case_id)
            return _rows(conn, q.order_by(documents.c.name))

    def list_steps(self, case_id: str) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            return _rows(
                conn, select(steps).where(steps.c.case_id == case_id).order_by(steps.c.seq)
            )

    def get_packet(self, case_id: str) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            rows = _rows(conn, select(packets).where(packets.c.case_id == case_id))
        return rows[0] if rows else None

    def list_approvals(self, case_id: str) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            q = select(approvals).where(approvals.c.case_id == case_id)
            return _rows(conn, q.order_by(approvals.c.id))

    def list_chat(self, case_id: str) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            return _rows(conn, select(chat).where(chat.c.case_id == case_id).order_by(chat.c.id))


def get_database(settings: Settings | None = None) -> Database | None:
    """The metadata database from DATABASE_URL, or None when it is unset (local dev, CLI)."""
    s = settings or get_settings()
    if s.database_url is None or not s.database_url.get_secret_value():
        return None
    db = Database(s.database_url)
    db.create_all()  # idempotent; the schema is small enough to need no migrations yet
    return db


# Register the account tables on `metadata` (they import it from here, so this comes last).
from priorauth.storage import accounts as _accounts  # noqa: E402, F401
