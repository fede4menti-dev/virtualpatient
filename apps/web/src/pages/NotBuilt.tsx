import type { NavItem } from "../routes";

export function NotBuilt({ item }: { item: NavItem }) {
  return (
    <section aria-labelledby="page-title" className="max-w-2xl space-y-3">
      <h1 id="page-title" className="text-2xl font-semibold">
        {item.label}
      </h1>
      <p>{item.purpose}</p>
      <p className="rounded border border-neutral-300 p-3 dark:border-neutral-700">
        Not built yet. Planned for {item.phase}.
      </p>
    </section>
  );
}
