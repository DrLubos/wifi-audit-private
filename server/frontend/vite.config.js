import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    // Local development only (`npm run dev` + `uvicorn app.main:app`):
    // in the container stack Caddy does this routing.
    proxy: {
      // the Host stays the page's own, as behind Caddy: the api refuses a write
      // whose Origin is another host (api/app/v2/auth.py same_origin())
      "/api": { target: "http://localhost:8000", changeOrigin: false },
    },
  },
});
