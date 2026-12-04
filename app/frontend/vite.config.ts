import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

/**
 * The front end never hardcodes the API host: in development Vite proxies `/api` to the
 * FastAPI server, in production the page is served from the same origin. Two overrides, both
 * from a `.env` file or the shell:
 *   VITE_API_TARGET  where the dev proxy forwards /api (default 127.0.0.1:8000)
 *   VITE_API_URL     an absolute API base used by the app itself (see src/api.ts)
 */
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", "VITE_");
  return {
    plugins: [react(), tailwindcss()],
    server: {
      port: 5173,
      proxy: {
        "/api": {
          target: env.VITE_API_TARGET || "http://127.0.0.1:8000",
          changeOrigin: true,
        },
      },
    },
    test: {
      environment: "jsdom",
      globals: true,
      setupFiles: ["./src/test/setup.ts"],
      css: false,
    },
  };
});
