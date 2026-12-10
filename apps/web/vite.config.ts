import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// In GitHub Codespaces the browser reaches this dev server through GitHub's private port
// forwarding (*.app.github.dev, signed in as the codespace owner). Vite rejects unknown host
// names by default, so that one domain is allowed there and nowhere else.
const env = (globalThis as { process?: { env: Record<string, string | undefined> } }).process?.env ?? {};
const inCodespace = env.CODESPACES === "true";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    // The API runs separately; the browser only ever talks to /api on the same origin.
    proxy: { "/api": "http://localhost:8000", "/health": "http://localhost:8000" },
    ...(inCodespace ? { allowedHosts: [".app.github.dev"] } : {}),
  },
});
