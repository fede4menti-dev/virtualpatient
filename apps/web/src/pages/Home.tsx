import { Link } from "react-router";

import { SavedPatients } from "../components/SavedPatients";
import { NAV } from "../routes";
import { useModels } from "../sim/models";
import { routeName } from "../ui/routeNames";
import { Loading, Skeleton } from "../ui/Skeleton";

/** The steps of one run, in order (a real sequence, so they are numbered). */
const STEPS = [
  {
    n: 1,
    to: "/patients",
    title: "Describe the patient",
    // Reading a file happens on the doctor screen, not here, so this says where by step
    // number rather than promising an import this screen does not have (F-202).
    text: "Sex, age and kidney function, typed in by hand. To read them from a lab report PDF, a FHIR record or a CSV instead, start at step 3.",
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

/**
 * The drug models this build can run, named on the first screen.
 *
 * Which drugs a pharmacology app covers is the first thing anyone wants to know, and it
 * used to be findable only by opening Simulate and reading two tabs. Both engines are
 * asked, so the list is what the server actually has, not a list kept by hand.
 */
function Models() {
  const load = useModels();
  return (
    <div className="max-w-4xl space-y-3">
      <h2 className="text-xl font-semibold">Drug models in this build</h2>
      {load.kind === "loading" && (
        <Loading label="Loading the drug models">
          <Skeleton className="h-16 w-full" />
        </Loading>
      )}
      {load.kind === "error" && (
        <p className="text-ink-2">
          The server could not be asked which models it has ({load.message}).
          Open Simulate to see what it offers.
        </p>
      )}
      {load.kind === "ready" && load.drugs.length === 0 && (
        <p className="text-ink-2">
          This server has no drug model loaded, so nothing can be simulated on
          it yet.
        </p>
      )}
      {load.kind === "ready" && load.drugs.length > 0 && (
        <>
          <ul className="grid gap-px overflow-hidden rounded-md border border-line bg-line sm:grid-cols-2">
            {load.drugs.map((d) => (
              <li key={d.id} className="space-y-1 bg-surface p-4">
                <span className="block font-semibold">{d.name}</span>
                <span className="block text-sm text-ink-2">{d.engine}</span>
                <span className="block text-sm">
                  {d.routes.length > 0
                    ? d.routes.map(routeName).join(", ")
                    : "No route open yet"}
                </span>
              </li>
            ))}
          </ul>
          <p className="text-ink-2">
            {/* Not "no prediction has been compared with a measured blood level": six study
                arms have been, and the validation screen says so on the same app (F-230). The
                grade is capped for the reason that still holds, which is the unchecked
                records, not for a comparison that has since happened. */}
            Every model here is grade D: the records behind it were extracted
            with AI assistance and nobody has checked them against the papers.
            Predictions have been compared with published exposures for one
            drug, which is a start and not a validation set.{" "}
            <Link
              to="/validate"
              className="vp-hit font-semibold underline decoration-line-strong underline-offset-4"
            >
              What validation would take
            </Link>
          </p>
        </>
      )}
    </div>
  );
}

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

      <Models />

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
                    className="vp-hit font-semibold underline decoration-line-strong underline-offset-4"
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
