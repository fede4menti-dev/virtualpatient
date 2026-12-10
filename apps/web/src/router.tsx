import { createBrowserRouter } from "react-router";

import { Layout } from "./components/Layout";
import { Evidence } from "./pages/Evidence";
import { Home } from "./pages/Home";
import { NotBuilt } from "./pages/NotBuilt";
import { NAV } from "./routes";

export const router = createBrowserRouter([
  {
    path: "/",
    element: <Layout />,
    children: [
      { index: true, element: <Home /> },
      ...NAV.map((item) => ({
        path: item.path.slice(1),
        element: item.path === "/evidence" ? <Evidence /> : <NotBuilt item={item} />,
      })),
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
