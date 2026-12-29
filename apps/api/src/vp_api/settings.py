"""API settings from the environment. There are no defaults: missing config is an error."""

import os

from pydantic import BaseModel, ConfigDict, Field


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    oidc_issuer: str = Field(min_length=1)
    oidc_audience: str = Field(min_length=1)
    oidc_jwks_url: str = Field(min_length=1)
    demo_mode: bool = False
    """Enables /api/v1/demo/* (typed-in values only: nothing stored, no identifiers). Off
    unless VP_DEMO_MODE=1 is set explicitly."""
    draft_bundle: str | None = None
    """Path to the draft evidence bundle used by /api/v1/demo/derive (demo mode only)."""
    pgx_bundle: str | None = None
    """Path to the CYP2D6 draft bundle used by /api/v1/demo/pgx/cyp2d6 (demo mode only)."""
    physiology_bundle: str | None = None
    """Path to the reference physiology draft bundle used by /api/v1/demo/pbpk (demo only)."""
    drug_bundle: str | None = None
    """Path to the midazolam drug-model draft bundle. With physiology_bundle and draft_bundle it
    enables the doctor screen, /api/v1/demo/clinician (demo only)."""
    database_url: str | None = None
    """PostgreSQL URL (SQLAlchemy form). With it, /api/v1/evidence serves the knowledge base
    behind login. Without it, demo mode serves the draft bundles read-only."""
    poppk_bundle: str | None = None
    """Path to the population-PK draft bundle served by /api/v1/demo/poppk (demo only)."""
    published_pd_bundle: str | None = None
    """Path to the published PK/PD draft bundle served by /api/v1/demo/published-pd (demo only)."""
    observed_bundle: str | None = None
    """Path to the observed-PK bundle the Validation screen is drawn from (demo only)."""
    reference_bundle: str | None = None
    """Path to the reference-interval bundle served by /api/v1/demo/ranges (demo only)."""
    evidence_bundles: tuple[str, ...] = ()
    """Draft bundles shown by the Evidence Library in demo mode when there is no database."""

    @classmethod
    def from_env(cls) -> "Settings":
        missing = [
            k
            for k in ("VP_OIDC_ISSUER", "VP_OIDC_AUDIENCE", "VP_OIDC_JWKS_URL")
            if not os.environ.get(k)
        ]
        if missing:
            raise RuntimeError(f"missing required environment variables: {', '.join(missing)}")
        return cls(
            oidc_issuer=os.environ["VP_OIDC_ISSUER"],
            oidc_audience=os.environ["VP_OIDC_AUDIENCE"],
            oidc_jwks_url=os.environ["VP_OIDC_JWKS_URL"],
            demo_mode=os.environ.get("VP_DEMO_MODE") == "1",
            database_url=os.environ.get("VP_DATABASE_URL") or None,
            draft_bundle=os.environ.get("VP_DRAFT_BUNDLE") or None,
            pgx_bundle=os.environ.get("VP_PGX_BUNDLE") or None,
            physiology_bundle=os.environ.get("VP_PHYSIOLOGY_BUNDLE") or None,
            drug_bundle=os.environ.get("VP_DRUG_BUNDLE") or None,
            poppk_bundle=os.environ.get("VP_POPPK_BUNDLE") or None,
            published_pd_bundle=os.environ.get("VP_PUBLISHED_PD_BUNDLE") or None,
            observed_bundle=os.environ.get("VP_OBSERVED_BUNDLE") or None,
            reference_bundle=os.environ.get("VP_REFERENCE_BUNDLE") or None,
        )
