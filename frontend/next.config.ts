import type { NextConfig } from "next";

const config: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  async rewrites() {
    return { beforeFiles: [{
      source: "/api/v1/browser/sessions/:id/stream/:mode(observe|control)",
      destination: `${process.env.BACKEND_URL ?? "http://backend:8000"}/api/v1/browser/sessions/:id/stream/:mode`,
    }, {
      source: "/api/v1/private-browser/sessions/:id/stream/control/:application",
      destination: `${process.env.BACKEND_URL ?? "http://backend:8000"}/api/v1/private-browser/sessions/:id/stream/control/:application`,
    }, {
      source: "/api/v1/private-browser/sessions/:id/stream/observe",
      destination: `${process.env.BACKEND_URL ?? "http://backend:8000"}/api/v1/private-browser/sessions/:id/stream/observe`,
    }] };
  },
  async headers() {
    return [{
      source: "/:path*",
      headers: [
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "X-Frame-Options", value: "DENY" },
        { key: "Referrer-Policy", value: "same-origin" },
        { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
        { key: "Content-Security-Policy", value: "frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self'" },
      ],
    }];
  },
};
export default config;
