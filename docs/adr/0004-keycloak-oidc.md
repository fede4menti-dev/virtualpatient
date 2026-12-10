# ADR-0004: Keycloak for identity; Authorization Code + PKCE in the browser

- Status: accepted
- Date: 2026-12-09 (stack built 2026-12-10)
- Spec: §12 (SSO via OIDC/SAML, RBAC)

## Context
Hospitals need SSO against their own directory, on-premises, with OIDC and SAML. The app must not store passwords.

## Decision
- Keycloak 26 as the identity broker. It federates to the hospital IdP (SAML or OIDC) and issues OIDC tokens to the app.
- The web client is public and uses Authorization Code with PKCE (S256). No client secret lives in the browser.
- The API validates JWTs against the issuer's JWKS. It accepts only RS256/ES256, requires `iss`, `aud=vp-api`, `exp` and `sub`, and maps `realm_access.roles` to permissions in `vp_api.auth`.
- Roles: clinician, pharmacist, curator, verifier, admin.

## Consequences
- One more service to run and patch.
- The dev realm export ships with test users whose password comes from `.env`, never from git.
- The dev-only password-grant client `vp-dev-cli` must not exist in a clinical realm (RISK_REGISTER H-017).
