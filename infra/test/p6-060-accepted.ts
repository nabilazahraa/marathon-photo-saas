// P6-060: the exact infrastructure change accepted on top of the frozen MS04/MS06 evidence
// (nabilazahraa's decision, tasks/P6-060.yaml): the development database keeps automated
// backups (point-in-time restore) for 7 days instead of 1. Comparisons with the current state
// add exactly this change; comparisons with frozen hashes remove exactly this change, so any
// other drift still fails.
import assert from 'node:assert/strict';

type Doc = Record<string, any>;
export const P6060_DATABASE = 'DatabaseB269D8BB';
const BEFORE = 1;
const AFTER = 7;

/** Add the accepted P6-060 change to an expected resource; returns allowances. */
export function acceptP6060(id: string, expected: Doc): string[] {
  if (id !== P6060_DATABASE) return [];
  assert.equal(expected.Properties.BackupRetentionPeriod, BEFORE);
  expected.Properties.BackupRetentionPeriod = AFTER;
  return ['P6-060 database automated backup retention 1 -> 7 days'];
}

/** Remove exactly the accepted P6-060 change from a current resource (frozen hash checks). */
export function withoutP6060(id: string, actual: Doc): void {
  if (id !== P6060_DATABASE) return;
  assert.equal(actual.Properties.BackupRetentionPeriod, AFTER);
  actual.Properties.BackupRetentionPeriod = BEFORE;
}
