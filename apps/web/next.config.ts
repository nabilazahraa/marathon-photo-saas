import type { NextConfig } from "next";

// Browsers can apply form-action to the Server Action's external 303 redirect.
// Permit only the configured HTTPS identity-provider origin; never interpolate raw env.
function signInOrigin(): string {
  try {
    const domain = new URL(process.env.MARATHON_COGNITO_DOMAIN ?? "");
    return domain.protocol === "https:" && !domain.username && !domain.password ? ` ${domain.origin}` : "";
  } catch { return ""; }
}

const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "no-referrer" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Content-Security-Policy", value: `frame-ancestors 'none'; base-uri 'self'; form-action 'self'${signInOrigin()}; object-src 'none'` },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=()" },
];

const config: NextConfig = {
  poweredByHeader: false,
  turbopack: { root: import.meta.dirname },
  reactStrictMode: true,
  typedRoutes: false,
  // Authorization codes and OAuth state must not appear in request/fetch logs.
  logging: { incomingRequests: false, fetches: { fullUrl: false }, serverFunctions: false },
  experimental: {
    // Roster CSV (5 MB) and branding images (2 MB) pass through server actions.
    serverActions: { bodySizeLimit: "6mb" },
  },
  async headers() {
    return [
      { source: "/:path*", headers: securityHeaders },
      // P4-003: the selfie page may use this site's own camera for a live selfie; every
      // other page keeps camera=(). A later rule with the same key overrides the earlier one.
      {
        source: "/events/:eventId/me/face",
        headers: [{ key: "Permissions-Policy", value: "camera=(self), microphone=(), geolocation=(), payment=()" }],
      },
      { source: "/dashboard/:path*", headers: [{ key: "Cache-Control", value: "no-store" }] },
      { source: "/auth/:path*", headers: [{ key: "Cache-Control", value: "no-store" }] },
      { source: "/login", headers: [{ key: "Cache-Control", value: "no-store" }] },
      { source: "/invitations", headers: [{ key: "Cache-Control", value: "no-store" }] },
    ];
  },
};

export default config;
