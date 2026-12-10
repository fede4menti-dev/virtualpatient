import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";

import { completeLogin } from "../auth/oidc";

/** Landing page after the login server redirects back. */
export function AuthCallback() {
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  const started = useRef(false);
  useEffect(() => {
    if (started.current) return; // StrictMode runs effects twice; the code can be used once
    started.current = true;
    completeLogin(window.location.search)
      .then((to) => navigate(to, { replace: true }))
      .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)));
  }, [navigate]);
  return (
    <section aria-labelledby="page-title" className="max-w-xl space-y-2">
      <h1 id="page-title" className="text-2xl font-semibold">
        Logging in
      </h1>
      {error ? (
        <p role="alert" className="rounded border border-danger p-3 text-danger dark:border-danger-dark dark:text-danger-dark">
          Login did not complete: {error}
        </p>
      ) : (
        <p role="status">Finishing login...</p>
      )}
    </section>
  );
}
