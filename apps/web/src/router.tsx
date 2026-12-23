import { createBrowserRouter, Link } from "react-router";

import { CALLBACK_PATH } from "./auth/oidc";
import { Layout } from "./components/Layout";
import { AuthCallback } from "./pages/AuthCallback";
import { ComparePage } from "./pages/Compare";
import { ReportsPage } from "./pages/Reports";
import { ValidationPage } from "./pages/Validation";
import { Evidence } from "./pages/Evidence";
import { Home } from "./pages/Home";
import { NotBuilt } from "./pages/NotBuilt";
import { Patients } from "./pages/Patients";
import { Regimens } from "./pages/Regimens";
import { Simulate } from "./pages/Simulate";
import { NAV } from "./routes";

const PAGES: Record<string, React.ReactNode> = {
  "/evidence": <Evidence />,
  "/simulate": <Simulate />,
  "/patients": <Patients />,
  "/regimens": <Regimens />,
  "/compare": <ComparePage />,
  "/validate": <ValidationPage />,
  "/reports": <ReportsPage />,
};

export const router = createBrowserRouter([
  {
    path: "/",
    element: <Layout />,
    children: [
      { index: true, element: <Home /> },
      ...NAV.map((item) => ({
        path: item.path.slice(1),
        element: PAGES[item.path] ?? <NotBuilt item={item} />,
      })),
      { path: CALLBACK_PATH.slice(1), element: <AuthCallback /> },
      { path: "*", element: <NotFound /> },
    ],
  },
]);

function NotFound() {
  // A dead end with no way forward was one of the faults found in testing: the page now
  // says what happened and lists the screens that do exist.
  return (
    <section aria-labelledby="page-title" className="space-y-4">
      <h1 id="page-title" className="text-2xl font-semibold">
        Page not found
      </h1>
      <p className="max-w-prose">
        There is no screen at{" "}
        <code className="font-mono">{window.location.pathname}</code>. It may
        have been a typed address, or a link from an older version of the app.
      </p>
      <nav aria-label="Screens that exist" className="vp-panel p-4">
        <h2 className="mb-2 font-semibold">Go to a screen that exists</h2>
        <ul className="grid gap-2 sm:grid-cols-2">
          <li>
            <Link to="/" className="underline">
              Home
            </Link>
          </li>
          {NAV.filter((item) => item.status === "ready").map((item) => (
            <li key={item.path}>
              <Link to={item.path} className="underline">
                {item.label}
              </Link>
              <span className="text-ink-2"> - {item.purpose}</span>
            </li>
          ))}
        </ul>
      </nav>
    </section>
  );
}
