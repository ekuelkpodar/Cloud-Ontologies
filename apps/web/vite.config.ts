import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In production the API is same-origin (the Python server serves dist/). In development the
// vite server proxies /v1 to the loopback API started with `aci serve --port 8765`.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/v1": { target: "http://127.0.0.1:8765", changeOrigin: false } } },
  build: { outDir: "dist", sourcemap: false, chunkSizeWarningLimit: 900 },
});
