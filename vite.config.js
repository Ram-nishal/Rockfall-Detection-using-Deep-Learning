import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// https://vite.dev/config/
export default defineConfig({
  base: "/Rockfall-Detection-using-Deep-Learning/",
  plugins: [react()],
  optimizeDeps: {
    exclude: ["onnxruntime-web"],
  },
  build: {
    chunkSizeWarningLimit: 1000,
    rollupOptions: {
      output: {
        manualChunks: {
          charts: ["recharts", "react-circular-progressbar"],
          onnx: ["onnxruntime-web/wasm"],
        },
      },
    },
  },
});
