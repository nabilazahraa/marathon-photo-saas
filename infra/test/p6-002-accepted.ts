// P6-002 backups: the exact infrastructure change accepted on top of the frozen MS04/MS05/MS06
// evidence (owner nabilazahraa, 11 December 2026): the development database keeps automated
// backups (point-in-time restore) for 3 days instead of 1. Deployment of the change needs its
// own production_aws decision. Comparisons with the current state add exactly this change;
// comparisons with frozen hashes remove exactly this change, so any other drift still fails.
import assert from 'node:assert/strict';

type Doc = Record<string, any>;
export const P6002_DATABASE = 'DatabaseB269D8BB';
const BEFORE = 1;
const AFTER = 3;

/** Add the accepted P6-002 change to an expected resource; returns allowances. */
export function acceptP6002(id: string, expected: Doc): string[] {
  if (id !== P6002_DATABASE) return [];
  assert.equal(expected.Properties.BackupRetentionPeriod, BEFORE);
  expected.Properties.BackupRetentionPeriod = AFTER;
  return ['P6-002 database automated backup retention 1 -> 3 days'];
}

/** Remove exactly the accepted P6-002 change from a current resource (frozen hash checks). */
export function withoutP6002(id: string, actual: Doc): void {
  if (id !== P6002_DATABASE) return;
  assert.equal(actual.Properties.BackupRetentionPeriod, AFTER);
  actual.Properties.BackupRetentionPeriod = BEFORE;
}
