import type { NextConfig } from "next";

// Browsers can apply form-action to the Server Action's external 303 redirect.
// Permit only the configured HTTPS identity-provider origin; never interpolate raw env.
function signInOrigin(): string {
  try {
    const domain = new URL(process.env.MARATHON_COGNITO_DOMAIN ?? "");
    return domain.protocol === "https:" && !domain.username && !domain.password ? ` ${domain.origin}` : "";
  } catch { return ""; }
}

// P5-012: the PayFast simulation's payment page is served by our own API and opened by a
// form post from the runner's browser. Only development stacks run it, so only they allow
// forms to be sent to the configured API origin: https, or plain http on this computer.
// The same rule is paymentApiOrigin in src/lib/orders.ts (kept apart: this file is loaded
// before the application's modules).
const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1", "[::1]"]);
function paymentFormOrigin(): string {
  if (process.env.MARATHON_ENVIRONMENT !== "development") return "";
  try {
    const api = new URL(process.env.MARATHON_API_BASE_URL ?? "");
    const usable =
      (api.protocol === "https:" || (api.protocol === "http:" && LOCAL_HOSTS.has(api.hostname))) && !api.username && !api.password;
    return usable ? ` ${api.origin}` : "";
  } catch { return ""; }
}

const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "no-referrer" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Content-Security-Policy", value: `frame-ancestors 'none'; base-uri 'self'; form-action 'self'${signInOrigin()}${paymentFormOrigin()}; object-src 'none'` },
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
      { source: "/dashboard/:path*", headers: [{ key: "Cache-Control", value: "no-store" }] },
      { source: "/auth/:path*", headers: [{ key: "Cache-Control", value: "no-store" }] },
      { source: "/login", headers: [{ key: "Cache-Control", value: "no-store" }] },
      { source: "/invitations", headers: [{ key: "Cache-Control", value: "no-store" }] },
    ];
  },
};

export default config;
