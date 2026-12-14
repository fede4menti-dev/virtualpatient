import { createBrowserRouter } from "react-router";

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
  return (
    <section aria-labelledby="page-title">
      <h1 id="page-title" className="text-2xl font-semibold">
        Page not found
      </h1>
    </section>
  );
}
