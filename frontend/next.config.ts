import type { NextConfig } from "next";
import path from "node:path";

const api = process.env.API_INTERNAL_URL ?? "http://localhost:8000";

// Pages load nothing from other hosts. Next.js writes its bootstrap data into
// inline scripts, which is why they have to be allowed.
const contentSecurityPolicy = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${process.env.NODE_ENV === "development" ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy", value: contentSecurityPolicy },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

const config: NextConfig = {
  output: "standalone",
  outputFileTracingRoot: path.resolve(import.meta.dirname),
  poweredByHeader: false,
  // The browser only ever talks to this origin, so the session cookie stays
  // first-party and the API needs no CORS.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${api}/api/:path*` }];
  },
  async headers() {
    return [
      { source: "/((?!api/).*)", headers: securityHeaders },
      { source: "/scene/:file*", headers: [{ key: "Cache-Control", value: "public, max-age=86400" }] },
    ];
  },
  experimental: { proxyTimeout: 600_000 },
};

export default config;
