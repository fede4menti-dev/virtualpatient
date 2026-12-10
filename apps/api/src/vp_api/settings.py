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
        )
