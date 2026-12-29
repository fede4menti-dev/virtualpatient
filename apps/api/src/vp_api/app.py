"""FastAPI application factory (P0-18)."""

import math
from collections.abc import Awaitable, Callable
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from vp_api import messages
from vp_api.auth import (
    KeyResolver,
    Permission,
    Principal,
    current_principal,
    jwks_key_resolver,
    require,
)
from vp_api.settings import Settings

if TYPE_CHECKING:
    from vp_api.clinician import ClinicianEngine
    from vp_api.ranges import RangesResponse

DISCLAIMER = (
    "Decision support only. Not a prescription. Research use only: not validated for clinical use."
)


class Health(BaseModel):
    status: str
    disclaimer: str
    saves_patients: bool = False
    """Whether this deployment can save patients and runs (a database is configured).

    The web app used to find out by asking /api/v1/patients and reading the 404, which the
    browser logs as a failed request on every page load: it looked like a bug in the console
    of a working app (docs/FAULT_LIST.md F-160).
    """


class Me(BaseModel):
    subject: str
    username: str
    roles: list[str]
    permissions: list[str]


def _clinician_engine(settings: Settings) -> "ClinicianEngine | None":
    """The doctor-screen engine when all three bundles are configured (loaded once)."""
    if settings.physiology_bundle is None or settings.drug_bundle is None:
        return None
    if settings.draft_bundle is None:
        return None
    return _cached_engine(settings.physiology_bundle, settings.draft_bundle, settings.drug_bundle)


@lru_cache(maxsize=4)
def _cached_engine(physiology: str, equations: str, drug: str) -> "ClinicianEngine":
    from vp_api.clinician import build_engine  # noqa: PLC0415

    return build_engine(Path(physiology), Path(equations), Path(drug))


CANNOT_READ = "The server could not read that request."

MAX_BODY_BYTES = 14_000_000  # literal-ok: resource limit, not a clinical value
"""Largest request body this API reads.

Room for a base64 PDF of the largest size the import screen takes (vp_ingest.pdf_text
MAX_BYTES, 10 MB, which grows by a third in base64) plus the JSON around it. Anything past
this is refused with 413 before it is parsed: a 50 MB request used to be accepted and its
whole 50 MB echoed back inside the error message (docs/FAULT_LIST.md F-118). The exact
document limit is enforced by the import endpoint itself, which says so in its own words.
"""


MAX_ECHO_CHARS = 120  # literal-ok: message-size limit, not a clinical value
"""Longest piece of the caller's own input that an error message repeats back."""


def _json_safe(value: object) -> object:
    """The same structure, safe to send back: no non-finite float, no unbounded echo.

    A request carrying the JSON token ``NaN`` or ``Infinity`` is refused with 422, and
    pydantic puts the offending input in the error. Serialising that error then failed,
    because NaN is not JSON, so the reader was sent a 500 for a request the server had
    already understood and refused in words (docs/FAULT_LIST.md F-114). A 50 MB string was
    refused and then handed back in full, which the screen puts into an alert (F-118), so a
    long value comes back as a short excerpt instead.
    """
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, str) and len(value) > MAX_ECHO_CHARS:
        return f"{value[:MAX_ECHO_CHARS]}… ({len(value):,} characters in all)"
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_json_safe(v) for v in value]
    return value


def _mount_demo(app: FastAPI, settings: Settings) -> None:
    """Mount the demo-mode routers, each only when the bundle it reads is configured.

    Separate from ``create_app`` so that adding a demo screen does not make the
    application factory harder to read (and so ruff's statement limit still passes).
    """
    from vp_api.demo import router as demo_router  # noqa: PLC0415

    app.include_router(demo_router())
    from vp_api.ddi_demo import router as ddi_router  # noqa: PLC0415

    app.include_router(ddi_router())
    from vp_api.pd_demo import router as pd_router  # noqa: PLC0415

    app.include_router(pd_router())
    from vp_api.ingest_api import router as ingest_router  # noqa: PLC0415

    app.include_router(ingest_router())
    from vp_api.hla_api import router as hla_router  # noqa: PLC0415

    app.include_router(hla_router())
    if settings.draft_bundle is not None:
        from vp_api.derive import router as derive_router  # noqa: PLC0415

        app.include_router(derive_router(Path(settings.draft_bundle)))
    if settings.pgx_bundle is not None:
        from vp_api.pgx import router as pgx_router  # noqa: PLC0415

        app.include_router(pgx_router(Path(settings.pgx_bundle)))
    # The population models are driven by an eGFR worked out from the patient-equation
    # bundle (A-0046), so both bundles are needed or the screen is not offered at all.
    if settings.poppk_bundle is not None and settings.draft_bundle is not None:
        from vp_api.poppk import router as poppk_router  # noqa: PLC0415

        app.include_router(poppk_router(Path(settings.poppk_bundle), Path(settings.draft_bundle)))
    if settings.published_pd_bundle is not None:
        from vp_api.published_pd import router as published_pd_router  # noqa: PLC0415

        app.include_router(published_pd_router(Path(settings.published_pd_bundle)))
    if settings.physiology_bundle is not None:
        from vp_api.pbpk_demo import router as pbpk_router  # noqa: PLC0415

        app.include_router(pbpk_router(Path(settings.physiology_bundle)))
        ranges_api = _ranges_router(settings)
        app.include_router(ranges_api)
        sim_engine = _clinician_engine(settings)
        if sim_engine is not None:
            from vp_api.clinician import router as clinician_router  # noqa: PLC0415

            # The saved report says which inputs sit outside their usual range, in the
            # screen's own words, so it needs the same ranges the screen was given (F-205).
            app.include_router(clinician_router(sim_engine, _ranges_built(settings)))
            _mount_validation(app, settings, sim_engine)


def _mount_validation(app: FastAPI, settings: Settings, engine: "ClinicianEngine") -> None:
    """The Validation screen, only when the observed data it reports on are configured.

    Without the bundle the screen is not offered at all, rather than offered empty: a
    validation page with nothing behind it is the one thing it must never be.
    """
    if settings.observed_bundle is None:
        return
    from vp_api.validation_api import router as validation_router  # noqa: PLC0415

    bundle = Path(settings.observed_bundle)
    # The engine already holds the loaded drug model, so the ratio comes from there rather
    # than from a second read of the same bundle.
    ratio = engine.drugs["midazolam"].blood_plasma_ratio.to("dimensionless").magnitude
    app.include_router(validation_router(engine, bundle, float(ratio)))


def create_app(
    settings: Settings | None = None,
    resolve_key: KeyResolver | None = None,
    *,
    evidence_include_fixtures: bool = False,
) -> FastAPI:
    """``evidence_include_fixtures`` is for tests only: it shows fixture records in the
    Evidence Library. It is not settable from the environment."""
    settings = settings or Settings.from_env()
    app = FastAPI(title="VirtualPatient API", version="0.0.0", description=DISCLAIMER)
    app.state.settings = settings
    app.state.resolve_key = resolve_key or jwks_key_resolver(settings.oidc_jwks_url)

    # Nothing this API takes is larger than the largest document the import screen reads, so a
    # body past that is refused before it is parsed. A 50 MB request used to be accepted, and
    # its whole 50 MB echoed back inside the error message (docs/FAULT_LIST.md F-118).
    @app.middleware("http")
    async def _cap_body(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        declared = request.headers.get("content-length")
        if declared is not None and declared.isdigit() and int(declared) > MAX_BODY_BYTES:
            return JSONResponse(
                status_code=413,
                content={
                    "detail": (
                        f"That request is larger than this server accepts "
                        f"({MAX_BODY_BYTES // 1_000_000} MB). Nothing was read."
                    )
                },
            )
        return await call_next(request)

    @app.exception_handler(RequestValidationError)
    async def _plain_validation(_r: Request, exc: RequestValidationError) -> JSONResponse:
        """A refused request reads as a sentence, never as a pydantic dump.

        The reader used to be shown the library's own apparatus, Python repr and a
        pydantic.dev URL included, with the field named as the server spells it rather
        than as the screen labels it (docs/FAULT_LIST.md F-058). The structured errors are
        kept alongside, so a client that wants the field path still has it.
        """
        said = [messages.named(e) for e in exc.errors()]
        return JSONResponse(
            status_code=422,
            content={
                "detail": " ".join(s for s in said if s)
                or "The server could not read that request.",
                "fields": _json_safe(jsonable_encoder(exc.errors())),
            },
        )

    if settings.demo_mode:
        _mount_demo(app, settings)

    if settings.database_url is not None:
        from sqlalchemy import create_engine  # noqa: PLC0415

        from vp_api.evidence import database_router  # noqa: PLC0415
        from vp_api.patients import router as patients_router  # noqa: PLC0415

        engine = create_engine(settings.database_url, pool_pre_ping=True)
        app.state.engine = engine
        app.include_router(database_router(engine, include_fixtures=evidence_include_fixtures))
        # Saved patients and runs: database deployments only, behind login. Never in demo mode
        # without a database, so the hosted demo cannot store patient data (H-022).
        app.include_router(patients_router(engine, _clinician_engine(settings)))
    elif settings.demo_mode and settings.evidence_bundles:
        from vp_api.evidence import draft_router  # noqa: PLC0415

        app.include_router(draft_router([Path(p) for p in settings.evidence_bundles]))

    @app.get("/health")
    def health() -> Health:
        return Health(
            status="ok",
            disclaimer=DISCLAIMER,
            saves_patients=settings.database_url is not None,
        )

    @app.get("/api/v1/me")
    def me(principal: Annotated[Principal, Depends(current_principal)]) -> Me:
        return Me(
            subject=principal.subject,
            username=principal.username,
            roles=sorted(r.value for r in principal.roles),
            permissions=sorted(p.value for p in principal.permissions),
        )

    @app.get("/api/v1/audit/ping")
    def audit_ping(
        principal: Annotated[Principal, Depends(require(Permission.AUDIT_READ))],
    ) -> Me:
        """Placeholder protected endpoint until the audit viewer lands; proves RBAC wiring."""
        return me(principal)

    return app


def _ranges_built(settings: Settings) -> "RangesResponse":
    """The ranges the screens are given, built once and shared with the report."""
    from vp_api.ranges import build_response  # noqa: PLC0415
    from vp_evidence.drafts import load_bundle  # noqa: PLC0415
    from vp_patient.reference_body import age_bins_covered  # noqa: PLC0415

    assert settings.physiology_bundle is not None
    physiology = load_bundle(Path(settings.physiology_bundle))
    return build_response(
        Path(settings.reference_bundle) if settings.reference_bundle else None,
        age_bins_covered(r.key for r in physiology.records),
        "Reference physiology bundle in this build",
    )


def _ranges_router(settings: Settings) -> "APIRouter":
    """Input ranges for the screens: reference intervals, plus the ages the model covers."""
    from vp_api.ranges import router as ranges_router  # noqa: PLC0415
    from vp_evidence.drafts import load_bundle  # noqa: PLC0415
    from vp_patient.reference_body import age_bins_covered  # noqa: PLC0415

    assert settings.physiology_bundle is not None
    physiology = load_bundle(Path(settings.physiology_bundle))
    ages = age_bins_covered(r.key for r in physiology.records)
    return ranges_router(
        Path(settings.reference_bundle) if settings.reference_bundle else None,
        ages,
        "Reference physiology bundle in this build",
    )
