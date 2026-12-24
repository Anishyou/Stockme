import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": {
        target: process.env.API_URL ?? "http://127.0.0.1:8000",
        // The Host header stays as the browser sent it, because the API compares it with the
        // Origin header to turn other websites away.
        changeOrigin: false,
      },
    },
  },
  // The content security policy allows no data: addresses.
  build: { assetsInlineLimit: 0 },
  test: {
    environment: "jsdom",
    setupFiles: "./src/test/setup.ts",
    restoreMocks: true,
  },
});
