import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";

import { completeLogin, loginAvailable } from "../auth/oidc";

/**
 * Landing page after the login server redirects back.
 *
 * Opened directly, this address has nothing to finish: there is no login in progress, and
 * saying so in the login code's own words ("no login in progress in this tab") was a dead
 * end for the reader (docs/FAULT_LIST.md F-186). Where no login server is configured at all,
 * the page is not a failure, so it goes Home.
 */
export function AuthCallback() {
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  const started = useRef(false);
  useEffect(() => {
    if (started.current) return; // StrictMode runs effects twice; the code can be used once
    started.current = true;
    if (!loginAvailable()) {
      navigate("/", { replace: true });
      return;
    }
    completeLogin(window.location.search)
      .then((to) => navigate(to, { replace: true }))
      .catch((e: unknown) =>
        setError(e instanceof Error ? e.message : String(e)),
      );
  }, [navigate]);
  return (
    <section aria-labelledby="page-title" className="max-w-xl space-y-3">
      <h1 id="page-title" className="text-2xl font-semibold tracking-tight">
        Logging in
      </h1>
      {error ? (
        <>
          <p
            role="alert"
            className="vp-notice vp-tone-danger"
            data-urgency="Action needed"
          >
            The login did not finish. This page is where the login server sends
            you back to, so opening it directly has nothing to complete. Nothing
            was signed in and nothing was changed.
          </p>
          <p className="text-sm text-ink-2">Reason given: {error}.</p>
          <p className="flex flex-wrap gap-3">
            <Link to="/" className="vp-btn vp-btn-primary">
              Go to Home
            </Link>
            <button
              type="button"
              className="vp-btn"
              onClick={() => {
                window.location.assign("/");
              }}
            >
              Start again
            </button>
          </p>
        </>
      ) : (
        <p role="status">Finishing login...</p>
      )}
    </section>
  );
}
