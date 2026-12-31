/**
 * The help message form (P6-063, owner decision 1 January 2027): checks what was typed and
 * hands it to the API, which emails it to fotosho's own address and stores nothing. Runs only
 * in the Next.js server; what was typed is never logged.
 */
import { parseUuid } from "./ids.ts";
import { postToApi, type ParticipantApi } from "./participant-auth.ts";
import { SUPPORT_TOPICS, type HelpFormState, type HelpFormValues, type SupportTopic } from "./support-form.ts";

/** One plain ASCII address: the same rule as the API, which uses it as the reply address. */
const EMAIL = /^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$/;
export const MESSAGE_MAX = 4000;
/** The API waits for the email provider, which may take this long with its one retry. */
const SEND_TIMEOUT_MS = 28_000;

function field(form: FormData, name: string, max: number): string {
  const value = form.get(name);
  // One line with ordinary spaces: the API refuses line breaks. The joiners U+200C and U+200D
  // stay, since Urdu words need them.
  return typeof value === "string" ? value.replace(/(?![\u200c\u200d])[\p{Cc}\p{Z}\p{Cf}]+/gu, " ").trim().slice(0, max) : "";
}

export function readHelpForm(form: FormData): HelpFormValues {
  const message = form.get("message");
  return {
    email: field(form, "email", 254),
    topic: field(form, "topic", 20),
    order: field(form, "order", 64),
    event: field(form, "event", 200),
    bib: field(form, "bib", 64),
    // Browsers send line breaks as CR LF, which would count twice towards the limit.
    message: typeof message === "string" ? message.replace(/\r\n?/g, "\n").trim().slice(0, MESSAGE_MAX) : "",
  };
}

const isTopic = (value: string): value is SupportTopic => Object.hasOwn(SUPPORT_TOPICS, value);

export async function sendHelpMessage(api: ParticipantApi | null, form: FormData): Promise<HelpFormState> {
  const values = readHelpForm(form);
  const errors: HelpFormState["errors"] = {};
  if (values.email.length < 6 || !EMAIL.test(values.email)) errors.email = "Enter an email address like name@example.com.";
  if (!isTopic(values.topic)) errors.topic = "Choose what it is about.";
  if (!/[^\s\p{Cc}\p{Cf}]/u.test(values.message)) errors.message = "Tell us what happened.";
  if (Object.keys(errors).length > 0) return { status: "invalid", errors, values };

  const failed: HelpFormState = { status: "failed", errors: {}, values };
  // A field people never see. If it is filled in, say plainly that nothing was sent.
  if (!api || form.get("website")) return failed;
  const eventId = parseUuid(String(form.get("eventId") ?? ""));
  let response: Response;
  try {
    response = await postToApi({ ...api, timeoutMs: api.timeoutMs ?? SEND_TIMEOUT_MS }, "/v1/support/messages", {
      body: {
        email: values.email,
        topic: values.topic,
        message: values.message,
        ...(eventId ? { eventId } : {}),
        ...(values.event ? { eventName: values.event } : {}),
        ...(values.bib ? { bibNumber: values.bib } : {}),
        ...(values.topic === "payment" && values.order ? { orderReference: values.order } : {}),
      },
    });
  } catch (error) {
    // It may still have gone out, so it is not reported as unsent.
    return error instanceof Error && error.name === "TimeoutError" ? { ...failed, status: "unsure" } : failed;
  }
  if (response.status === 204) return { status: "sent", errors: {}, values };
  return response.status === 429 ? { ...failed, status: "limited" } : failed;
}
