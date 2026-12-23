import { useEffect, useState } from "react";
import { useLocation } from "react-router";

import {
  apiFetch,
  currentSession,
  login,
  loginAvailable,
  logout,
} from "./oidc";

interface Me {
  username: string;
  roles: string[];
}

/** Who is logged in, with log in / log out. Hidden entirely when login is not set up (demo). */
export function AuthStatus() {
  const location = useLocation();
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<string | null>(null);
  const token = currentSession()?.accessToken ?? null;

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    apiFetch("/api/v1/me")
      .then(async (r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        const body = (await r.json()) as Me;
        if (!cancelled) setMe(body);
      })
      .catch((e: unknown) => {
        if (!cancelled) setError(e instanceof Error ? e.message : String(e));
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  if (!loginAvailable()) return null;
  const button = "vp-btn vp-btn-sm mt-1 w-full justify-start font-medium";
  if (!token) {
    return (
      <div className="text-sm" data-testid="auth-status">
        <p>Not logged in</p>
        <button
          type="button"
          className={button}
          onClick={() => {
            login(location.pathname + location.search).catch((e: unknown) =>
              setError(e instanceof Error ? e.message : String(e)),
            );
          }}
        >
          Log in
        </button>
        {error && (
          <p role="alert" className="mt-1 text-critical">
            {error}
          </p>
        )}
      </div>
    );
  }
  return (
    <div className="text-sm" data-testid="auth-status">
      <p>
        Logged in as <strong>{me?.username ?? "..."}</strong>
      </p>
      {me && (
        <p className="text-xs text-ink-2">
          Roles: {me.roles.join(", ") || "none"}
        </p>
      )}
      {error && (
        <p role="alert" className="text-critical">
          {error}
        </p>
      )}
      <button type="button" className={button} onClick={() => void logout()}>
        Log out
      </button>
    </div>
  );
}
