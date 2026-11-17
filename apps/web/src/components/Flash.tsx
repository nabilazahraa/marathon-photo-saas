import { readFlash } from "../lib/notices.ts";

export type SearchParams = Record<string, string | string[] | undefined>;

export function Flash({ params }: { params: SearchParams }) {
  const { notice, error } = readFlash(params);
  return (
    <>
      {notice ? <p className="flash notice" role="status">{notice}</p> : null}
      {error ? <p className="flash error" role="alert">{error}</p> : null}
    </>
  );
}
