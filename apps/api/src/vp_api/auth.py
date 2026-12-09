"""Authentication (OIDC bearer JWT) and role-based access control (P0-14, ARCHITECTURE §7).

* Tokens are verified against the IdP's signing keys (Keycloak in dev / default on-prem).
* Only RS256/ES256 are accepted; ``none`` and HMAC algorithms are refused.
* Issuer, audience, expiry and not-before are always checked.
* Roles come from Keycloak's ``realm_access.roles`` claim; unknown roles are ignored, never
  mapped to something else.
* Permissions are an explicit matrix: a permission no role grants is a bug caught by tests.
"""

from collections.abc import Callable
from enum import StrEnum
from typing import Annotated, Any, Protocol

import jwt
from fastapi import Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict

from vp_api.settings import Settings

ALLOWED_ALGORITHMS = ["RS256", "ES256"]


class Role(StrEnum):
    CLINICIAN = "clinician"
    PHARMACIST = "pharmacist"
    CURATOR = "curator"
    VERIFIER = "verifier"
    ADMIN = "admin"


class Permission(StrEnum):
    EVIDENCE_READ = "evidence.read"
    EVIDENCE_WRITE = "evidence.write"
    EVIDENCE_VERIFY = "evidence.verify"
    SIMULATION_RUN = "simulation.run"
    PATIENT_READ = "patient.read"
    PATIENT_WRITE = "patient.write"
    AUDIT_READ = "audit.read"
    ADMIN_MANAGE = "admin.manage"


P = Permission
ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.CLINICIAN: frozenset({P.EVIDENCE_READ, P.SIMULATION_RUN, P.PATIENT_READ, P.PATIENT_WRITE}),
    Role.PHARMACIST: frozenset(
        {P.EVIDENCE_READ, P.SIMULATION_RUN, P.PATIENT_READ, P.PATIENT_WRITE}
    ),
    Role.CURATOR: frozenset({P.EVIDENCE_READ, P.EVIDENCE_WRITE}),
    # Verifier is held in addition to curator; the two-person rule itself is enforced in the DB.
    Role.VERIFIER: frozenset({P.EVIDENCE_READ, P.EVIDENCE_VERIFY}),
    # Admin manages users and reads the audit log. It deliberately has no clinical or
    # evidence-editing permissions: separation of duties.
    Role.ADMIN: frozenset({P.AUDIT_READ, P.ADMIN_MANAGE, P.EVIDENCE_READ}),
}


class Principal(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    subject: str
    username: str
    roles: frozenset[Role]

    @property
    def permissions(self) -> frozenset[Permission]:
        out: set[Permission] = set()
        for r in self.roles:
            out |= ROLE_PERMISSIONS[r]
        return frozenset(out)


class KeyResolver(Protocol):
    def __call__(self, token: str) -> Any: ...  # noqa: ANN401  (key object type depends on alg)


def jwks_key_resolver(jwks_url: str) -> KeyResolver:
    client = jwt.PyJWKClient(jwks_url, cache_keys=True)

    def resolve(token: str) -> Any:  # noqa: ANN401
        return client.get_signing_key_from_jwt(token).key

    return resolve


def _unauthorised(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def decode_principal(token: str, settings: Settings, resolve_key: KeyResolver) -> Principal:
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") not in ALLOWED_ALGORITHMS:
            raise _unauthorised("unsupported token algorithm")
        claims = jwt.decode(
            token,
            key=resolve_key(token),
            algorithms=ALLOWED_ALGORITHMS,
            audience=settings.oidc_audience,
            issuer=settings.oidc_issuer,
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        )
    except jwt.PyJWTError as e:
        raise _unauthorised("invalid token") from e
    raw_roles = claims.get("realm_access", {}).get("roles", [])
    known = {r.value for r in Role}
    roles = frozenset(Role(r) for r in raw_roles if isinstance(r, str) and r in known)
    return Principal(
        subject=str(claims["sub"]),
        username=str(claims.get("preferred_username", claims["sub"])),
        roles=roles,
    )


def current_principal(request: Request) -> Principal:
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise _unauthorised("missing bearer token")
    state = request.app.state
    return decode_principal(token, state.settings, state.resolve_key)


def require(permission: Permission) -> Callable[[Principal], Principal]:
    """FastAPI dependency factory: the caller must hold ``permission``."""

    def check(principal: Annotated[Principal, Depends(current_principal)]) -> Principal:
        if permission not in principal.permissions:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"missing permission {permission.value}",
            )
        return principal

    return check
