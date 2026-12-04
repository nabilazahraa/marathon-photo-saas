// P3-021 photo deletion: the exact infrastructure additions accepted on top of the frozen
// MS04/MS05/MS06 evidence (approved by Shaheer Tariq and relayed by nabilazahraa, code only,
// 4 December 2026; deployment needs a production_aws approval by nabilazahraa). Comparisons
// with the current state add exactly these; comparisons with frozen hashes remove exactly these and
// assert their shape, so any other drift still fails.
import assert from 'node:assert/strict';

type Doc = Record<string, any>;
export const P3021_WORKER_POLICY = 'WorkerRoleDefaultPolicy1750E153';
export const P3021_SCHEDULE = 'UploadCleanupSchedule66CEE25C';
const INPUT_BEFORE = '"cleanup_uploads":true,"cleanup_limit":25,"limit":100}';
const INPUT_AFTER = '"cleanup_uploads":true,"cleanup_limit":25,"limit":100,"purge_deleted_photos":true,"purge_limit":25}';

function variantWrite(statements: Doc[]): number {
  const found = statements.flatMap((s, i) => (s.Action === 's3:PutObject' ? [i] : []));
  assert.equal(found.length, 1, 'exactly one variant write statement');
  return found[0]!;
}

function inputParts(resource: Doc): string[] {
  const targets = resource.Properties.Targets;
  assert.equal(targets.length, 1);
  return targets[0].Input['Fn::Join'][1];
}

/** Add the accepted P3-021 change to a pre-P3-021 expected resource; returns allowances. */
export function acceptP3021(id: string, expected: Doc): string[] {
  if (id === P3021_WORKER_POLICY) {
    const statements = expected.Properties.PolicyDocument.Statement;
    const i = variantWrite(statements);
    statements.splice(i + 1, 0, { Action: 's3:DeleteObject', Effect: 'Allow', Resource: structuredClone(statements[i].Resource) });
    return ['P3-021 worker s3:DeleteObject on exactly the previews/* and thumbnails/* variant prefixes'];
  }
  if (id === P3021_SCHEDULE) {
    const parts = inputParts(expected);
    const last = parts.length - 1;
    assert.ok(parts[last]!.endsWith(INPUT_BEFORE));
    parts[last] = parts[last]!.slice(0, -INPUT_BEFORE.length) + INPUT_AFTER;
    return ['P3-021 purge_deleted_photos and purge_limit 25 on the existing disabled cleanup schedule'];
  }
  return [];
}

/** Remove exactly the accepted P3-021 change from a current resource (frozen hash checks). */
export function withoutP3021(id: string, actual: Doc): void {
  if (id === P3021_WORKER_POLICY) {
    const statements = actual.Properties.PolicyDocument.Statement;
    const i = variantWrite(statements);
    assert.deepEqual(statements[i + 1], { Action: 's3:DeleteObject', Effect: 'Allow', Resource: statements[i].Resource });
    statements.splice(i + 1, 1);
  } else if (id === P3021_SCHEDULE) {
    const parts = inputParts(actual);
    const last = parts.length - 1;
    assert.ok(parts[last]!.endsWith(INPUT_AFTER));
    parts[last] = parts[last]!.slice(0, -INPUT_AFTER.length) + INPUT_BEFORE;
  }
}

/** Remove exactly the P3-021 RuntimeBoundary statement from a bootstrap foundation template. */
export function foundationWithoutP3021(foundation: Doc): Doc {
  const copy = structuredClone(foundation);
  const statements = copy.Resources.RuntimeBoundary.Properties.PolicyDocument.Statement;
  const writes = statements.findIndex((s: Doc) => s.Sid === 'VariantWrites');
  assert.ok(writes >= 0);
  const deletes = statements[writes + 1];
  assert.deepEqual(deletes, { ...statements[writes], Sid: 'VariantDeletes', Action: ['s3:DeleteObject'] });
  statements.splice(writes + 1, 1);
  return copy;
}
