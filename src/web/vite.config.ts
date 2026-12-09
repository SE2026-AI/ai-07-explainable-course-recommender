import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Backend FastAPI chạy ở 127.0.0.1:8000 (xem docs/setup.md); dev server và `vite preview` chuyển /v1, /v2 về đó.
// `changeOrigin: false` giữ nguyên Host của trang web như reverse proxy production. Nếu Host bị đổi thành
// 127.0.0.1:8000, API so Origin của trang với Host đó và chặn mọi request ghi /v2 bằng 403 (CSRF, hợp đồng v2 §2.2).
const api = { target: "http://127.0.0.1:8000", changeOrigin: false };
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/v1": api, "/v2": api },
    // Test đọc docs/architecture/api-contract.md để so mock với ví dụ của hợp đồng.
    fs: { allow: [".", "../../docs"] },
  },
  test: { exclude: ["e2e/**", "node_modules/**", "dist/**"], environment: "jsdom", setupFiles: ["./src/test/setup.ts"] },
});
