import { redirect } from "next/navigation";
import { Flash, type SearchParams } from "../../components/Flash.tsx";
import { getAuthAdapter } from "../../lib/auth/adapter.ts";
import { signIn } from "../../server/auth-actions.ts";
import { currentSession } from "../../server/session.ts";

export const dynamic = "force-dynamic";
export const metadata = { title: "Staff sign-in · Marathon Photo" };

export default async function LoginPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  if (await currentSession()) redirect("/dashboard");
  const params = await searchParams;
  const available = getAuthAdapter() !== null;
  return (
    <main className="narrow">
      <h1>Staff sign-in</h1>
      <Flash params={params} />
      {available ? (
        <form action={signIn}>
          <button type="submit">Continue to sign-in</button>
        </form>
      ) : (
        <p className="muted">
          Staff sign-in is not configured yet. The identity provider will be connected later;
          until then the dashboard cannot be opened.
        </p>
      )}
    </main>
  );
}
