import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: Number(process.env.VITE_PORT) || 5180,
    proxy: { "/api": process.env.API_TARGET || "http://localhost:8010" },
  },
});
