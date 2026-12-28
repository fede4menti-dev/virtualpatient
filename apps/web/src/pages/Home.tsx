import { Link } from "react-router";

import { SavedPatients } from "../components/SavedPatients";
import { NAV } from "../routes";

/** The steps of one run, in order (a real sequence, so they are numbered). */
const STEPS = [
  {
    n: 1,
    to: "/patients",
    title: "Describe the patient",
    text: "Sex, age and kidney function, typed in or imported from a FHIR record.",
  },
  {
    n: 2,
    to: "/regimens",
    title: "Check the regimen",
    text: "Interaction and HLA pre-checks before anything is simulated.",
  },
  {
    n: 3,
    to: "/simulate",
    title: "Simulate",
    text: "1,000 virtual patients like this one; every number comes with its 90% range.",
  },
  {
    n: 4,
    to: "/simulate",
    title: "Compare and report",
    text: "Change one thing and compare, or download a report with its sources.",
  },
];

export function Home() {
  return (
    <section aria-labelledby="home-title" className="space-y-8">
      <div className="max-w-3xl space-y-3">
        <h1
          id="home-title"
          className="text-2xl font-semibold tracking-tight md:text-2xl"
        >
          VirtualPatient
        </h1>
        <p className="text-lg text-ink-2">
          Predicts what a drug regimen does in one patient's body, with the
          uncertainty and the evidence behind every number. A research
          prototype: results are grade D and are not for clinical decisions.
        </p>
      </div>

      <ol className="grid gap-px overflow-hidden rounded-md border border-line bg-line sm:grid-cols-2 lg:grid-cols-4">
        {STEPS.map((s) => (
          <li key={s.n} className="bg-surface">
            <Link
              to={s.to}
              className="block h-full space-y-2 p-4 hover:bg-accent-soft"
            >
              <span className="block text-2xl font-semibold text-accent">
                {s.n}
              </span>
              <span className="block text-lg font-semibold">{s.title}</span>
              <span className="block text-ink-2">{s.text}</span>
            </Link>
          </li>
        ))}
      </ol>

      <div className="max-w-4xl">
        <SavedPatients compact />
      </div>

      <div className="max-w-4xl space-y-3">
        <h2 className="text-xl font-semibold">What each section does today</h2>
        <table className="w-full border-collapse">
          <caption className="sr-only">Sections and their status</caption>
          <thead>
            <tr className="border-b border-line-strong text-left">
              <th scope="col" className="py-2 pr-4">
                Section
              </th>
              <th scope="col" className="py-2 pr-4">
                Purpose
              </th>
              <th scope="col" className="py-2">
                Status
              </th>
            </tr>
          </thead>
          <tbody>
            {NAV.map((n) => (
              <tr key={n.path} className="border-b border-line align-top">
                <td className="py-2 pr-4">
                  <Link
                    to={n.path}
                    className="font-semibold underline decoration-line-strong underline-offset-4"
                  >
                    {n.label}
                  </Link>
                </td>
                <td className="py-2 pr-4">{n.purpose}</td>
                <td className="py-2 text-ink-2">
                  {n.status === "ready"
                    ? "Working (demo)"
                    : n.status === "elsewhere"
                      ? "Inside Simulate"
                      : `Planned, ${n.phase}`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
