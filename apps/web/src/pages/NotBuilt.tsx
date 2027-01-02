import { Link } from "react-router";

import type { NavItem } from "../routes";

export function NotBuilt({ item }: { item: NavItem }) {
  return (
    <section aria-labelledby="page-title" className="max-w-2xl space-y-4">
      <h1 id="page-title" className="text-2xl font-semibold tracking-tight">
        {item.label}
      </h1>
      <p className="text-lg text-ink-2">{item.purpose}</p>
      {item.status === "elsewhere" ? (
        <p className="vp-panel p-4">
          {item.note}{" "}
          <Link
            to="/simulate"
            className="font-semibold text-accent underline underline-offset-4"
          >
            Go to Simulate
          </Link>
        </p>
      ) : (
        <p className="vp-panel p-4">
          Not built yet.{" "}
          {item.phase === "no phase yet"
            ? "No phase has been scheduled for it."
            : `Planned for ${item.phase}.`}
        </p>
      )}
    </section>
  );
}
