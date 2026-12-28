"""Evidence Library endpoints (P0-18, SPEC §6 and §11.3 item 8).

* With a database (``VP_DATABASE_URL``): list, detail and verification actions. Reading needs
  ``evidence.read``; actions need ``evidence.verify``. The actor is the logged-in user, never
  a value from the request body. Integrity rules (two-person rule, comments, deprecated
  records) are the database's and come back as HTTP 409 with the database's message.
* Demo mode without a database: the draft bundles, read-only, no login (they hold no patient
  data). Every draft is unverified; the response says which store answered.
"""

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection, Engine

from vp_api.auth import Permission, Principal, require
from vp_evidence.catalog import (
    CatalogEntry,
    CatalogPage,
    CatalogQuery,
    DatabaseCatalog,
    DraftCatalog,
    EvidenceRuleViolation,
    RecordStatus,
    TypeCount,
    VerificationAction,
)

PREFIX = "/api/v1/evidence"
DRAFT_NOTICE = (
    "Draft records extracted with AI assistance from the cited sources. None has been checked "
    "by a person yet, so every one is unverified and any result using them is capped at grade C."
)
DATABASE_NOTICE = (
    "Knowledge base records. Status is derived from verification events. A dosing-critical "
    "record needs a verifier who is not its extractor, and two different people if it was "
    "drafted with AI assistance."
)


class RecordList(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    items: tuple[CatalogEntry, ...]
    total: int
    store: Literal["draft", "database"]
    notice: str
    can_verify: bool


class TypeList(BaseModel):
    """Options for the Type filter, from the records themselves."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    types: tuple[TypeCount, ...]


class ActionRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    action: VerificationAction
    comment: str | None = Field(default=None, max_length=4000)


def _query(
    q: Annotated[str | None, Query(max_length=200)] = None,
    status_: Annotated[RecordStatus | None, Query(alias="status")] = None,
    entity_type: Annotated[str | None, Query(max_length=64)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> CatalogQuery:
    return CatalogQuery(
        text=q or None, status=status_, entity_type=entity_type, limit=limit, offset=offset
    )


def _list(page: CatalogPage, notice: str, *, can_verify: bool) -> RecordList:
    return RecordList(
        items=page.items, total=page.total, store=page.store, notice=notice, can_verify=can_verify
    )


def draft_router(bundles: list[Path]) -> APIRouter:
    """Demo mode only: read-only draft bundles, no login."""
    catalog = DraftCatalog(bundles)
    r = APIRouter(prefix=PREFIX, tags=["evidence"])

    @r.get("/records")
    def records(query: Annotated[CatalogQuery, Depends(_query)]) -> RecordList:
        return _list(catalog.search(query), DRAFT_NOTICE, can_verify=False)

    @r.get("/record-types")
    def record_types() -> TypeList:
        return TypeList(types=catalog.entity_types())

    @r.get("/records/{entry_id}")
    def record(entry_id: str) -> CatalogEntry:
        e = catalog.get(entry_id)
        if e is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="no such record")
        return e

    return r


def database_router(engine: Engine, *, include_fixtures: bool = False) -> APIRouter:
    catalog = DatabaseCatalog(include_fixtures=include_fixtures)
    r = APIRouter(prefix=PREFIX, tags=["evidence"])

    def conn() -> Iterator[Connection]:
        with engine.begin() as c:
            yield c

    reader: Callable[[Principal], Principal] = require(Permission.EVIDENCE_READ)
    verifier: Callable[[Principal], Principal] = require(Permission.EVIDENCE_VERIFY)

    @r.get("/records")
    def records(
        query: Annotated[CatalogQuery, Depends(_query)],
        principal: Annotated[Principal, Depends(reader)],
        c: Annotated[Connection, Depends(conn)],
    ) -> RecordList:
        can = Permission.EVIDENCE_VERIFY in principal.permissions
        return _list(catalog.search(c, query), DATABASE_NOTICE, can_verify=can)

    @r.get("/record-types")
    def record_types(
        _: Annotated[Principal, Depends(reader)],
        c: Annotated[Connection, Depends(conn)],
    ) -> TypeList:
        return TypeList(types=catalog.entity_types(c))

    @r.get("/records/{entry_id}")
    def record(
        entry_id: str,
        _: Annotated[Principal, Depends(reader)],
        c: Annotated[Connection, Depends(conn)],
    ) -> CatalogEntry:
        e = catalog.get(c, entry_id)
        if e is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="no such record")
        return e

    @r.post("/records/{entry_id}/actions")
    def action(
        entry_id: str,
        body: ActionRequest,
        principal: Annotated[Principal, Depends(verifier)],
        c: Annotated[Connection, Depends(conn)],
    ) -> CatalogEntry:
        if catalog.get(c, entry_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="no such record")
        try:
            return catalog.act(
                c,
                entry_id=entry_id,
                actor=principal.username,
                action=body.action,
                comment=body.comment,
            )
        except EvidenceRuleViolation as e:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e

    return r
