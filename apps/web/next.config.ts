import type { NextConfig } from "next";

// Browsers can apply form-action to the Server Action's external 303 redirect.
// Permit only the configured HTTPS identity-provider origin; never interpolate raw env.
function signInOrigin(): string {
  try {
    const domain = new URL(process.env.MARATHON_COGNITO_DOMAIN ?? "");
    return domain.protocol === "https:" && !domain.username && !domain.password ? ` ${domain.origin}` : "";
  } catch { return ""; }
}

// P5-012: the PayFast simulation's form is posted to this site, which relays it to the API
// (src/lib/payment-simulator-relay.ts): the hosted site is built without its runtime
// settings, so this header cannot name the API. A real gateway's fixed address can be added
// here when it is integrated. The relayed pretend-PayFast pages get the API's strict policy
// (no script at all); a header set here wins over the one a route handler returns, so it is
// set here, after the site-wide rule.
const simulatorPagePolicy =
  "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'";

const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  // P6-066: other sites still get no referrer. It cannot be no-referrer: browsers then send
  // "Origin: null" with a plain form post (scripts off, or not loaded yet), and Next refuses
  // the server action as a cross-site request. Never allow the origin "null" instead.
  { key: "Referrer-Policy", value: "same-origin" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Content-Security-Policy", value: `frame-ancestors 'none'; base-uri 'self'; form-action 'self'${signInOrigin()}; object-src 'none'` },
  // P4-003: camera=(self) on every page, not only the selfie page. Browsers fix the policy
  // when a document first loads and keep it across in-app (soft) navigation, so a per-page
  // rule would block the camera for anyone who clicks through from another page. Only this
  // site's own pages may ask (nothing is framed: DENY above), and only the selfie form does.
  { key: "Permissions-Policy", value: "camera=(self), microphone=(), geolocation=(), payment=()" },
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
      {
        source: "/v1/payment-simulator/:path*",
        headers: [
          { key: "Content-Security-Policy", value: simulatorPagePolicy },
          { key: "Cache-Control", value: "no-store" },
        ],
      },
      { source: "/dashboard/:path*", headers: [{ key: "Cache-Control", value: "no-store" }] },
      { source: "/auth/:path*", headers: [{ key: "Cache-Control", value: "no-store" }] },
      { source: "/login", headers: [{ key: "Cache-Control", value: "no-store" }] },
      { source: "/invitations", headers: [{ key: "Cache-Control", value: "no-store" }] },
    ];
  },
};

export default config;
