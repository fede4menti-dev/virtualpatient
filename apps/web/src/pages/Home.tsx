import { Link } from "react-router";

import { NAV } from "../routes";

export function Home() {
  return (
    <section aria-labelledby="home-title" className="max-w-3xl space-y-4">
      <h1 id="home-title" className="text-2xl font-semibold">
        VirtualPatient
      </h1>
      <p>
        A pharmacology simulator under construction. No screen produces a clinical result yet. This page lists
        what each section will do and when it is planned.
      </p>
      <table className="w-full border-collapse text-sm">
        <caption className="sr-only">Planned sections</caption>
        <thead>
          <tr className="border-b border-neutral-300 text-left dark:border-neutral-700">
            <th scope="col" className="py-1 pr-4">Section</th>
            <th scope="col" className="py-1 pr-4">Purpose</th>
            <th scope="col" className="py-1">Planned</th>
          </tr>
        </thead>
        <tbody>
          {NAV.map((n) => (
            <tr key={n.path} className="border-b border-neutral-200 dark:border-neutral-800">
              <td className="py-1 pr-4">
                <Link to={n.path} className="underline">
                  {n.label}
                </Link>
              </td>
              <td className="py-1 pr-4">{n.purpose}</td>
              <td className="py-1">{n.phase}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
