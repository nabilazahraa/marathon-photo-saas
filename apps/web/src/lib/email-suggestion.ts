/**
 * P6-064: "Did you mean name@gmail.com?" for a mistyped email provider. Runs in the browser and
 * compares only the part after the @ with a short list; nothing is sent, stored or logged, and it
 * says nothing about whether the address exists or is registered.
 */

/** The providers a typo is corrected to. */
const PROVIDERS = ["gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "icloud.com"];
/** Real providers that look like a typo of one above. */
const REAL = new Set([
  "mail.com", "email.com", "ymail.com", "rocketmail.com", "googlemail.com", "gmx.com", "mailo.com", "yahya.com", "live.com", "msn.com",
  "me.com", "mac.com", "aol.com", "zoho.com", "cloud.com", "hushmail.com", "tutamail.com", "fastmail.com",
]);
/** Providers with real addresses in other countries, such as yahoo.co.uk; Gmail has none. */
const COUNTRY = /^(?:yahoo|hotmail|outlook)\.(?:(?:co|com)\.[a-z]{2}|(?!co$|cm$|om$)[a-z]{2})$/;

/** Letters to add, drop, change or swap with the next one to turn `a` into `b`. */
function distance(a: string, b: string): number {
  const rows = [Array.from({ length: b.length + 1 }, (_, j) => j)];
  for (let i = 1; i <= a.length; i += 1) {
    const row = [i];
    for (let j = 1; j <= b.length; j += 1) {
      const same = a[i - 1] === b[j - 1] ? 0 : 1;
      let best = Math.min(rows[i - 1]![j]! + 1, row[j - 1]! + 1, rows[i - 1]![j - 1]! + same);
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) best = Math.min(best, rows[i - 2]![j - 2]! + 1);
      row.push(best);
    }
    rows.push(row);
  }
  return rows[a.length]![b.length]!;
}

/** The address with its provider corrected, or null when there is nothing to suggest. */
export function suggestEmail(value: string): string | null {
  const email = value.trim();
  const at = email.lastIndexOf("@");
  if (at < 1 || email.length > 320 || /\s/.test(email)) return null;
  const domain = email.slice(at + 1).toLowerCase();
  if (domain.length < 4 || domain.length > 15) return null;
  if (PROVIDERS.includes(domain) || REAL.has(domain) || COUNTRY.test(domain)) return null;
  const fix = (provider: string) => `${email.slice(0, at)}@${provider}`;
  // "gmail", or the right name with another ending: "gmail.co", "yahoo.con", "gmail.pk".
  const name = domain.split(".")[0];
  const named = PROVIDERS.find((provider) => provider.split(".")[0] === name);
  if (named) return fix(named);
  const [closest, away] = PROVIDERS.map((provider) => [provider, distance(domain, provider)] as const)
    .reduce((best, next) => (next[1] < best[1] ? next : best));
  // Two slips count only from the right first letter: "ismail.com" is not a mistyped "gmail.com".
  return away <= 1 || (away === 2 && domain[0] === closest[0]) ? fix(closest) : null;
}
