import path from "node:path"
import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vitest/config"

// Relative asset paths, so the built folder works wherever it is served from.
// `npm run dev` passes /api through to the watch page's own server.
export default defineConfig({
  base: "./",
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": path.resolve(import.meta.dirname, "src") } },
  server: { proxy: { "/api": process.env.SCOUT_API ?? "http://127.0.0.1:8765" } },
})
