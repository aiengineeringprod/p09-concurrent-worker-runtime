import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const apiTarget = process.env.P09_API_URL || "http://127.0.0.1:8209";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5209,
    strictPort: true,
    proxy: Object.fromEntries(
      ["/api", "/health", "/openapi.json", "/docs", "/metrics", "/redoc"].map(
        (path) => [path, apiTarget],
      ),
    ),
  },
  preview: { host: "127.0.0.1", port: 5209, strictPort: true },
});
