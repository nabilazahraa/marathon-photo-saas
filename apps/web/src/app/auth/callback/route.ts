import { cookies } from "next/headers";
import { NextResponse, type NextRequest } from "next/server";
import { getAuthAdapter } from "../../../lib/auth/adapter.ts";
import { finishSignIn } from "../../../lib/auth/flow.ts";
import { readConfig } from "../../../lib/config.ts";
import { withFlash } from "../../../lib/notices.ts";
import { PENDING_COOKIE, SESSION_COOKIE, cookieOptions, stores } from "../../../server/session.ts";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  const origin = readConfig().webOrigin;
  const jar = await cookies();
  const pendingId = jar.get(PENDING_COOKIE)?.value;
  jar.delete(PENDING_COOKIE);
  if (!origin) {
    stores.pending.take(pendingId);
    return NextResponse.redirect(new URL(withFlash("/login", { notice: "signin_unavailable" }), request.url), 303);
  }
  const result = await finishSignIn(
    getAuthAdapter(),
    stores.pending,
    stores.sessions,
    pendingId,
    request.nextUrl.searchParams,
    `${origin}/auth/callback`,
  );
  if (!result.ok) {
    return NextResponse.redirect(new URL(withFlash("/login", { notice: result.reason }), origin), 303);
  }
  // Replace any earlier session so a fixed cookie cannot survive sign-in.
  stores.sessions.destroy(jar.get(SESSION_COOKIE)?.value);
  jar.set(SESSION_COOKIE, result.sessionId, cookieOptions(result.maxAgeSeconds));
  return NextResponse.redirect(new URL("/dashboard", origin), 303);
}
