import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// In development, open http://127.0.0.1:5173. API calls go to the backend
// started with `python run.py dev`. Use 127.0.0.1, not localhost: the
// session cookie belongs to 127.0.0.1.
export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
  build: { outDir: "dist", emptyOutDir: true },
});
