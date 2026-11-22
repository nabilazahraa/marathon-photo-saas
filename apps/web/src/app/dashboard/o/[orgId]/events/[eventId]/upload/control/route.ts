import { createApiClient } from "../../../../../../../../lib/api-client.ts";
import { readConfig } from "../../../../../../../../lib/config.ts";
import { currentSession } from "../../../../../../../../server/session.ts";
import { handleUploadControl } from "../../../../../../../../server/upload-control.ts";

export const dynamic = "force-dynamic";
export async function POST(request: Request, { params }: { params: Promise<{ orgId: string; eventId: string }> }) {
  const config = readConfig();
  return handleUploadControl(request, await params, {
    origin: config.webOrigin,
    client: async () => {
      const current = await currentSession();
      if (!current) return null;
      if (!config.apiBaseUrl) throw new Error("Upload service unavailable");
      return createApiClient({ baseUrl: config.apiBaseUrl, token: current.session.accessToken, timeoutMs: 120_000 });
    },
  });
}
