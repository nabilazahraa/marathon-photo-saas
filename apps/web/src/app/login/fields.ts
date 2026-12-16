// Staff sign-in field props (P6-016). Kept apart from the page so tests can check them directly:
// every input gets its form name (the server actions read it) and a matching id for its label.

export const FLASH_ID = "auth-flash";

// The fields a refusal is about: they are marked invalid and described by the message.
const INVALID_FIELDS: Record<string, readonly string[]> = {
  signin_failed: ["email", "password"],
  password_rejected: ["newPassword", "confirmPassword"],
  passwords_differ: ["newPassword", "confirmPassword"],
  reset_code_rejected: ["code"],
};

/** The fields to mark invalid: only while the refusal's message is shown, never on an expired step. */
export function invalidFieldsFor(code: string, noticeShown: boolean, ended: boolean): readonly string[] {
  return noticeShown && !ended ? INVALID_FIELDS[code] ?? [] : [];
}

export interface FieldProps {
  id: string;
  name: string;
  "aria-invalid"?: true;
  "aria-describedby"?: string;
}

/** Props for one input: its name and id, marked invalid and described by the message when the refusal is about it. */
export function fieldProps(name: string, invalidFields: readonly string[], hintId?: string): FieldProps {
  const invalid = invalidFields.includes(name);
  const describedBy = [invalid ? FLASH_ID : null, hintId ?? null].filter(Boolean).join(" ");
  return {
    id: `auth-${name}`,
    name,
    ...(invalid ? { "aria-invalid": true as const } : {}),
    ...(describedBy ? { "aria-describedby": describedBy } : {}),
  };
}
