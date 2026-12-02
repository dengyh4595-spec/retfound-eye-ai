import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// 开发模式下将 /api 反向代理到后端；生产/预览由后端直接托管构建产物，同源无需代理。
export default defineConfig({
  plugins: [react()],
  server: {
    host: "0.0.0.0",
    port: Number(process.env.FRONTEND_PORT || 5173),
    proxy: {
      "/api": {
        target: process.env.VITE_BACKEND_URL || "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: "dist",
    sourcemap: false,
  },
});
