"""FastAPI application factory (P0-18)."""

from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI
from pydantic import BaseModel

from vp_api.auth import (
    KeyResolver,
    Permission,
    Principal,
    current_principal,
    jwks_key_resolver,
    require,
)
from vp_api.settings import Settings

DISCLAIMER = (
    "Decision support only. Not a prescription. Research use only: not validated for clinical use."
)


class Health(BaseModel):
    status: str
    disclaimer: str


class Me(BaseModel):
    subject: str
    username: str
    roles: list[str]
    permissions: list[str]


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

    if settings.demo_mode:
        from vp_api.demo import router as demo_router  # noqa: PLC0415

        app.include_router(demo_router())
        from vp_api.ddi_demo import router as ddi_router  # noqa: PLC0415

        app.include_router(ddi_router())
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
        if settings.physiology_bundle is not None:
            from vp_api.pbpk_demo import router as pbpk_router  # noqa: PLC0415

            app.include_router(pbpk_router(Path(settings.physiology_bundle)))
            if settings.drug_bundle is not None and settings.draft_bundle is not None:
                from vp_api.clinician import router as clinician_router  # noqa: PLC0415

                app.include_router(
                    clinician_router(
                        Path(settings.physiology_bundle),
                        Path(settings.draft_bundle),
                        Path(settings.drug_bundle),
                    )
                )

    if settings.database_url is not None:
        from sqlalchemy import create_engine  # noqa: PLC0415

        from vp_api.evidence import database_router  # noqa: PLC0415

        engine = create_engine(settings.database_url, pool_pre_ping=True)
        app.state.engine = engine
        app.include_router(database_router(engine, include_fixtures=evidence_include_fixtures))
    elif settings.demo_mode and settings.evidence_bundles:
        from vp_api.evidence import draft_router  # noqa: PLC0415

        app.include_router(draft_router([Path(p) for p in settings.evidence_bundles]))

    @app.get("/health")
    def health() -> Health:
        return Health(status="ok", disclaimer=DISCLAIMER)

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
