import react from "@vitejs/plugin-react";
import type { Connect, Plugin } from "vite";
import { defineConfig } from "vitest/config";

/** The public pages have files of their own. nginx.conf gives them the same addresses. */
const publicPages = (): Plugin => {
  const name: Connect.NextHandleFunction = (request, _response, next) => {
    request.url = request.url?.replace(/^\/(welcome|next)(?=$|\?)/, "/$1.html");
    next();
  };
  return {
    name: "public-pages",
    configureServer: ({ middlewares }) => void middlewares.use(name),
    configurePreviewServer: ({ middlewares }) => void middlewares.use(name),
  };
};

export default defineConfig({
  plugins: [react(), publicPages()],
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
  build: {
    assetsInlineLimit: 0,
    // three.js is larger than the usual limit. Only the lock scene loads it, after the text.
    chunkSizeWarningLimit: 800,
    rolldownOptions: { input: ["index.html", "welcome.html", "next.html"] },
  },
  test: {
    environment: "jsdom",
    setupFiles: "./src/test/setup.ts",
    restoreMocks: true,
  },
});
