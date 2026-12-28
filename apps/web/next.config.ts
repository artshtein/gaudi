import path from "node:path"
import type { NextConfig } from "next"

const API = process.env.API_INTERNAL_URL ?? "http://localhost:8000"

// HSTS здесь нет намеренно: он действует на все порты домена, а на стенде рядом чужие
// проекты. Включить на своём домене вместе с запуском.
const SECURITY_HEADERS = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "X-Frame-Options", value: "SAMEORIGIN" },
  { key: "Content-Security-Policy", value: "frame-ancestors 'self'" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
]

const nextConfig: NextConfig = {
  output: "standalone",
  devIndicators: false,
  poweredByHeader: false,
  async headers() {
    return [{ source: "/:path*", headers: SECURITY_HEADERS }]
  },
  turbopack: { root: path.resolve(__dirname, "../..") },
  // Один origin для фронта и API: cookie сессии первого лица, без CORS.
  // без очереди (dev, e2e) проект создаётся прямо в запросе заказа: на занятой машине это дольше
  // стандартных 30 с, и прокси рвал запрос
  experimental: { proxyTimeout: 120_000 },
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${API}/api/v1/:path*` }]
  },
}

export default nextConfig
