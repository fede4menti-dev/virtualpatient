"""API settings from the environment. There are no defaults: missing config is an error."""

import os

from pydantic import BaseModel, ConfigDict, Field


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    oidc_issuer: str = Field(min_length=1)
    oidc_audience: str = Field(min_length=1)
    oidc_jwks_url: str = Field(min_length=1)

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
        )
