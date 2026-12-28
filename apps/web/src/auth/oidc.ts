/**
 * Login with OpenID Connect, Authorization Code + PKCE (S256), against Keycloak (P0-14).
 *
 * * No client secret: the web app is a public client.
 * * The access token lives in sessionStorage (this tab only, gone when the tab closes) and is
 *   sent only to our own API (same origin, /api/...).
 * * If VITE_OIDC_AUTHORITY is not set (the local demo), login is simply not offered.
 */

import { noteApiTrouble } from "../sim/health";

const AUTHORITY =
  (import.meta.env.VITE_OIDC_AUTHORITY as string | undefined) ?? "";
const CLIENT_ID =
  (import.meta.env.VITE_OIDC_CLIENT_ID as string | undefined) ?? "";
const TOKEN_KEY = "vp.auth.token";
const PENDING_KEY = "vp.auth.pending";
export const CALLBACK_PATH = "/auth/callback";

interface Discovery {
  authorization_endpoint: string;
  token_endpoint: string;
  end_session_endpoint?: string;
}

export interface Session {
  accessToken: string;
  idToken: string | null;
  expiresAt: number;
}

interface Pending {
  verifier: string;
  state: string;
  returnTo: string;
}

export const loginAvailable = (): boolean =>
  AUTHORITY !== "" && CLIENT_ID !== "";

let discovery: Promise<Discovery> | null = null;
function discover(): Promise<Discovery> {
  discovery ??= fetch(`${AUTHORITY}/.well-known/openid-configuration`).then(
    async (r) => {
      if (!r.ok)
        throw new Error(`login server not reachable (HTTP ${r.status})`);
      return (await r.json()) as Discovery;
    },
  );
  return discovery;
}

function base64url(bytes: Uint8Array): string {
  let s = "";
  for (const b of bytes) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function randomString(bytes = 32): string {
  return base64url(crypto.getRandomValues(new Uint8Array(bytes)));
}

async function challenge(verifier: string): Promise<string> {
  const digest = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(verifier),
  );
  return base64url(new Uint8Array(digest));
}

const redirectUri = () => `${window.location.origin}${CALLBACK_PATH}`;

export function currentSession(): Session | null {
  const raw = sessionStorage.getItem(TOKEN_KEY);
  if (!raw) return null;
  try {
    const s = JSON.parse(raw) as Session;
    if (typeof s.accessToken !== "string" || Date.now() >= s.expiresAt) {
      sessionStorage.removeItem(TOKEN_KEY);
      return null;
    }
    return s;
  } catch {
    sessionStorage.removeItem(TOKEN_KEY);
    return null;
  }
}

export async function login(returnTo: string): Promise<void> {
  const d = await discover();
  const verifier = randomString(48);
  const pending: Pending = { verifier, state: randomString(), returnTo };
  sessionStorage.setItem(PENDING_KEY, JSON.stringify(pending));
  const url = new URL(d.authorization_endpoint);
  url.search = new URLSearchParams({
    response_type: "code",
    client_id: CLIENT_ID,
    redirect_uri: redirectUri(),
    scope: "openid",
    state: pending.state,
    code_challenge: await challenge(verifier),
    code_challenge_method: "S256",
  }).toString();
  window.location.assign(url.toString());
}

/** Finish the redirect from the login server. Returns the path to go back to. */
export async function completeLogin(search: string): Promise<string> {
  const params = new URLSearchParams(search);
  const raw = sessionStorage.getItem(PENDING_KEY);
  sessionStorage.removeItem(PENDING_KEY);
  if (!raw) throw new Error("no login in progress in this tab");
  const pending = JSON.parse(raw) as Pending;
  if (params.get("error"))
    throw new Error(
      params.get("error_description") ?? params.get("error") ?? "login failed",
    );
  const code = params.get("code");
  if (!code || params.get("state") !== pending.state)
    throw new Error("login response did not match this request");
  const d = await discover();
  const r = await fetch(d.token_endpoint, {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "authorization_code",
      code,
      redirect_uri: redirectUri(),
      client_id: CLIENT_ID,
      code_verifier: pending.verifier,
    }),
  });
  if (!r.ok) throw new Error(`login failed (HTTP ${r.status})`);
  const body = (await r.json()) as {
    access_token: string;
    id_token?: string;
    expires_in: number;
  };
  const session: Session = {
    accessToken: body.access_token,
    idToken: body.id_token ?? null,
    expiresAt: Date.now() + body.expires_in * 1000,
  };
  sessionStorage.setItem(TOKEN_KEY, JSON.stringify(session));
  return pending.returnTo.startsWith("/") && !pending.returnTo.startsWith("//")
    ? pending.returnTo
    : "/";
}

export async function logout(): Promise<void> {
  const s = currentSession();
  sessionStorage.removeItem(TOKEN_KEY);
  const d = await discover().catch(() => null);
  if (d?.end_session_endpoint) {
    const url = new URL(d.end_session_endpoint);
    url.search = new URLSearchParams({
      client_id: CLIENT_ID,
      post_logout_redirect_uri: `${window.location.origin}/`,
      ...(s?.idToken ? { id_token_hint: s.idToken } : {}),
    }).toString();
    window.location.assign(url.toString());
  } else {
    window.location.assign("/");
  }
}

/** fetch() for our own API: adds the bearer token when logged in. */
export function apiFetch(
  input: string,
  init: RequestInit = {},
): Promise<Response> {
  if (!input.startsWith("/"))
    throw new Error("apiFetch is for same-origin API paths only");
  const s = currentSession();
  const headers = new Headers(init.headers);
  if (s) headers.set("Authorization", `Bearer ${s.accessToken}`);
  // A call that cannot be reached, or that the server itself fails, re-reads the health badge
  // at once, so the footer never reports "connected" over a screen full of failures (F-110).
  return fetch(input, { ...init, headers }).then(
    (r) => {
      if (r.status >= 500) noteApiTrouble();
      return r;
    },
    (e: unknown) => {
      noteApiTrouble();
      throw e;
    },
  );
}
