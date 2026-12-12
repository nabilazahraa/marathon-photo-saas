// P4-012 bib on a runner: the exact infrastructure additions accepted on top of the frozen
// MS04/MS05/MS06 evidence, P3-021 and P4-008 (owner nabilazahraa, code only, 12 December 2026;
// deployment needs production_aws decisions). The worker may call rekognition:DetectLabels in
// us-east-1 (Person labels only, enforced in the worker), and RuntimeBoundary carries the same
// ceiling as its own PersonLabels statement. Comparisons with the current state add exactly these;
// comparisons with frozen hashes remove exactly these and assert their shape, so any other drift
// still fails. Apply after acceptP4008 and remove before withoutP4008 / foundationWithoutP4008.
import assert from 'node:assert/strict';

type Doc = Record<string, any>;
export const P4012_WORKER_POLICY = 'WorkerRoleDefaultPolicy1750E153';
const REGION = { StringEquals: { 'aws:RequestedRegion': 'us-east-1' } };
const WORKER_PERSON: Doc = { Action: 'rekognition:DetectLabels', Condition: REGION, Effect: 'Allow', Resource: '*' };
const BOUNDARY_PERSON: Doc = {
  Sid: 'PersonLabels', Effect: 'Allow', Action: ['rekognition:DetectLabels'], Resource: '*', Condition: REGION,
};
const actions = (s: Doc): string[] => (Array.isArray(s.Action) ? s.Action : [s.Action]);

// The P4-008 face statement; P4-012 follows it in a fresh (not live) synthesis.
function faces(statements: Doc[]): number {
  const found = statements.flatMap((s, i) => (actions(s).includes('rekognition:IndexFaces') ? [i] : []));
  assert.equal(found.length, 1, 'exactly one face collection statement');
  return found[0]!;
}

/** Add the accepted P4-012 change to an expected resource (already P4-008 accepted); returns allowances. */
export function acceptP4012(id: string, expected: Doc): string[] {
  if (id !== P4012_WORKER_POLICY) return [];
  const statements = expected.Properties.PolicyDocument.Statement;
  statements.splice(faces(statements) + 1, 0, structuredClone(WORKER_PERSON));
  return ['P4-012 worker Rekognition DetectLabels (person detection) in us-east-1'];
}

/** Remove exactly the accepted P4-012 change from a current resource (frozen hash checks). */
export function withoutP4012(id: string, actual: Doc): void {
  if (id !== P4012_WORKER_POLICY) return;
  const statements = actual.Properties.PolicyDocument.Statement;
  const i = faces(statements);
  assert.deepEqual(statements[i + 1], WORKER_PERSON);
  statements.splice(i + 1, 1);
}

/** Remove exactly the P4-012 RuntimeBoundary statement from a bootstrap foundation template. */
export function foundationWithoutP4012(foundation: Doc): Doc {
  const copy = structuredClone(foundation);
  const statements = copy.Resources.RuntimeBoundary.Properties.PolicyDocument.Statement;
  const found = statements.flatMap((s: Doc, i: number) => (s.Sid === 'PersonLabels' ? [i] : []));
  assert.equal(found.length, 1, 'exactly one PersonLabels statement');
  assert.deepEqual(statements[found[0]], BOUNDARY_PERSON);
  statements.splice(found[0], 1);
  return copy;
}

/** Resolved characters the PersonLabels statement adds to RuntimeBoundary (quota evidence). */
export function p4012BoundaryCharacters(policy: Doc): number {
  const s = policy.Statement.find((x: Doc) => x.Sid === 'PersonLabels');
  assert.ok(s);
  return JSON.stringify(s).replace(/\s/g, '').length + 1;
}
