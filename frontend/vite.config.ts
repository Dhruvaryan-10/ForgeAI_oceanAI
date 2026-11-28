import path from "node:path"
import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

// Dev: `npm run dev` serves the UI on :5173 and proxies /api to FastAPI on :8000.
// Prod: `npm run build` writes dist/, which FastAPI serves itself (one container, one URL).
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { "@": path.resolve(import.meta.dirname, "./src") },
  },
  server: {
    port: 5173,
    // FORGE_API_URL overrides the backend address, e.g. when something else already uses :8000.
    proxy: { "/api": { target: process.env.FORGE_API_URL ?? "http://127.0.0.1:8000", changeOrigin: true } },
  },
  build: {
    chunkSizeWarningLimit: 600,
  },
})
