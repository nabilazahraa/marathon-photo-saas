// P4-008 hosted face search: the exact infrastructure additions accepted on top of the frozen
// MS04/MS05/MS06 evidence and the P3-021 additions (owner nabilazahraa, code only, 9 December 2026;
// deployment needs production_aws decisions). Comparisons with the current state add exactly these;
// comparisons with frozen hashes remove exactly these and assert their shape, so any other drift still
// fails. Apply after acceptP3021 and remove before withoutP3021 / foundationWithoutP3021.
import assert from 'node:assert/strict';

type Doc = Record<string, any>;
export const P4008_WORKER_POLICY = 'WorkerRoleDefaultPolicy1750E153';
export const P4008_SCHEDULE = 'UploadCleanupSchedule66CEE25C';
const COLLECTIONS = { 'Fn::Sub': 'arn:${AWS::Partition}:rekognition:us-east-1:${AWS::AccountId}:collection/marathon-*' };
const WORKER_FACES: Doc = {
  Action: ['rekognition:CreateCollection', 'rekognition:IndexFaces', 'rekognition:DeleteFaces', 'rekognition:DeleteCollection'],
  Effect: 'Allow', Resource: COLLECTIONS,
};
const BOUNDARY_FACES: Doc = {
  Sid: 'FaceCollections', Effect: 'Allow',
  Action: ['rekognition:CreateCollection', 'rekognition:IndexFaces', 'rekognition:SearchFaces',
    'rekognition:DeleteFaces', 'rekognition:DeleteCollection'],
  Resource: COLLECTIONS,
};
const INPUT_BEFORE = '"purge_deleted_photos":true,"purge_limit":25}';
const INPUT_AFTER = '"purge_deleted_photos":true,"purge_limit":25,"purge_face_data":true}';

function detectText(statements: Doc[]): number {
  const found = statements.flatMap((s, i) => (s.Action === 'rekognition:DetectText' ? [i] : []));
  assert.equal(found.length, 1, 'exactly one DetectText statement');
  return found[0]!;
}

function inputParts(resource: Doc): string[] {
  const targets = resource.Properties.Targets;
  assert.equal(targets.length, 1);
  return targets[0].Input['Fn::Join'][1];
}

/** Add the accepted P4-008 change to an expected resource (already P3-021 accepted); returns allowances. */
export function acceptP4008(id: string, expected: Doc): string[] {
  if (id === P4008_WORKER_POLICY) {
    const statements = expected.Properties.PolicyDocument.Statement;
    statements.splice(detectText(statements) + 1, 0, structuredClone(WORKER_FACES));
    return ['P4-008 worker Rekognition face collection lifecycle on exactly collection/marathon-* in us-east-1'];
  }
  if (id === P4008_SCHEDULE) {
    const parts = inputParts(expected);
    const last = parts.length - 1;
    assert.ok(parts[last]!.endsWith(INPUT_BEFORE));
    parts[last] = parts[last]!.slice(0, -INPUT_BEFORE.length) + INPUT_AFTER;
    return ['P4-008 purge_face_data on the existing disabled cleanup schedule'];
  }
  return [];
}

/** Remove exactly the accepted P4-008 change from a current resource (frozen hash checks). */
export function withoutP4008(id: string, actual: Doc): void {
  if (id === P4008_WORKER_POLICY) {
    const statements = actual.Properties.PolicyDocument.Statement;
    const i = detectText(statements);
    assert.deepEqual(statements[i + 1], WORKER_FACES);
    statements.splice(i + 1, 1);
  } else if (id === P4008_SCHEDULE) {
    const parts = inputParts(actual);
    const last = parts.length - 1;
    assert.ok(parts[last]!.endsWith(INPUT_AFTER));
    parts[last] = parts[last]!.slice(0, -INPUT_AFTER.length) + INPUT_BEFORE;
  }
}

/** Remove exactly the P4-008 RuntimeBoundary statement from a bootstrap foundation template. */
export function foundationWithoutP4008(foundation: Doc): Doc {
  const copy = structuredClone(foundation);
  const statements = copy.Resources.RuntimeBoundary.Properties.PolicyDocument.Statement;
  const found = statements.flatMap((s: Doc, i: number) => (s.Sid === 'FaceCollections' ? [i] : []));
  assert.equal(found.length, 1, 'exactly one FaceCollections statement');
  assert.deepEqual(statements[found[0]], BOUNDARY_FACES);
  statements.splice(found[0], 1);
  return copy;
}

/** Resolved characters the FaceCollections statement adds to RuntimeBoundary (quota evidence). */
export function p4008BoundaryCharacters(policy: Doc): number {
  const s = policy.Statement.find((x: Doc) => x.Sid === 'FaceCollections');
  assert.ok(s);
  return JSON.stringify(s).replace(/\s/g, '').length + 1;
}
