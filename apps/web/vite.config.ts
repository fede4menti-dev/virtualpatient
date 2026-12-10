import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    // The API runs separately; the browser only ever talks to /api on the same origin.
    proxy: { "/api": "http://localhost:8000", "/health": "http://localhost:8000" },
  },
});
