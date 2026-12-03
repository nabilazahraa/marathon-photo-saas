import { cookies } from "next/headers";
import { NextResponse, type NextRequest } from "next/server";
import { withFlash } from "../../../lib/notices.ts";
import { SESSION_COOKIE, cookieOptions, stores } from "../../../server/session.ts";

export const dynamic = "force-dynamic";

/** The API rejected the token: drop the server-side session and ask for a new sign-in. */
export async function GET(request: NextRequest) {
  const jar = await cookies();
  await stores.sessions.destroy(jar.get(SESSION_COOKIE)?.value);
  jar.set(SESSION_COOKIE, "", cookieOptions(0));
  return NextResponse.redirect(new URL(withFlash("/login", { notice: "session_ended" }), request.url), 303);
}
