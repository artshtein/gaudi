import path from "node:path"
import type { NextConfig } from "next"

const API = process.env.API_INTERNAL_URL ?? "http://localhost:8000"

const nextConfig: NextConfig = {
  output: "standalone",
  devIndicators: false,
  turbopack: { root: path.resolve(__dirname, "../..") },
  // Один origin для фронта и API: cookie сессии первого лица, без CORS.
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${API}/api/v1/:path*` }]
  },
}

export default nextConfig
