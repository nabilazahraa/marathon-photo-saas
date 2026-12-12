import assert from 'node:assert/strict';
import test from 'node:test';
import { App } from 'aws-cdk-lib';
import { Template } from 'aws-cdk-lib/assertions';
import { ApplicationStack } from '../lib/application-stack';
import { HostedRuntimeStack } from '../lib/hosted-runtime-stack';
import { ProcessingStack } from '../lib/processing-stack';
import { securityPolicies } from '../lib/bootstrap-plan';

type Doc = Record<string, any>;
const COLLECTIONS = { 'Fn::Sub': 'arn:${AWS::Partition}:rekognition:us-east-1:${AWS::AccountId}:collection/marathon-*' };
const actions = (s: Doc): string[] => (Array.isArray(s.Action) ? s.Action : [s.Action]);
const statements = (template: Doc): Doc[] => (Object.values(template.Resources) as Doc[])
  .filter(r => r.Type === 'AWS::IAM::Policy').flatMap(r => r.Properties.PolicyDocument.Statement);
const rekognition = (list: Doc[]): Doc[] => list.filter(s => actions(s).some(a => a.startsWith('rekognition:')));

test('P4-008 worker gets face collection lifecycle on marathon-* collections only, DetectText unchanged', () => {
  const found = rekognition(statements(Template.fromStack(new ProcessingStack(new App())).toJSON()));
  assert.deepEqual(found, [
    { Action: 'rekognition:DetectText', Effect: 'Allow', Resource: '*', Condition: { StringEquals: { 'aws:RequestedRegion': 'us-east-1' } } },
    { Action: ['rekognition:CreateCollection', 'rekognition:IndexFaces', 'rekognition:DeleteFaces', 'rekognition:DeleteCollection'],
      Effect: 'Allow', Resource: COLLECTIONS },
    // P4-012: person detection follows (test/p4-012-bib-person.test.ts).
    { Action: 'rekognition:DetectLabels', Effect: 'Allow', Resource: '*', Condition: { StringEquals: { 'aws:RequestedRegion': 'us-east-1' } } },
  ]);
});

test('P4-008 cleanup schedule purges due face data in the same disabled invocation', () => {
  const template = Template.fromStack(new ProcessingStack(new App())).toJSON();
  const rule = template.Resources.UploadCleanupSchedule66CEE25C;
  assert.equal(rule.Properties.State, 'DISABLED');
  const input = JSON.stringify(rule.Properties.Targets[0].Input);
  assert.match(input, /\\"purge_face_data\\":true/);
});

test('P4-008 API role gets IndexFaces, SearchFaces and DeleteFaces only when runtime integration is on', () => {
  const integrated = rekognition(statements(Template.fromStack(
    new ApplicationStack(new App(), 'MarathonPhotoDevApplication', { runtimeIntegration: true })).toJSON()));
  assert.deepEqual(integrated, [{ Action: ['rekognition:IndexFaces', 'rekognition:SearchFaces', 'rekognition:DeleteFaces'],
    Effect: 'Allow', Resource: COLLECTIONS }]);
  const scaffold = rekognition(statements(Template.fromStack(new ApplicationStack(new App())).toJSON()));
  assert.deepEqual(scaffold, []);
});

test('P4-008 RuntimeBoundary ceiling allows the five face actions only on marathon-* collections', () => {
  for (const hostedRuntime of [false, true]) {
    const boundary = securityPolicies({ hostedRuntime }).RuntimeBoundary!;
    const faces = boundary.Statement.filter((s: Doc) => actions(s).some(a => a.startsWith('rekognition:') && a !== 'rekognition:DetectText' && a !== 'rekognition:DetectLabels'));
    assert.deepEqual(faces, [{ Sid: 'FaceCollections', Effect: 'Allow',
      Action: ['rekognition:CreateCollection', 'rekognition:IndexFaces', 'rekognition:SearchFaces', 'rekognition:DeleteFaces', 'rekognition:DeleteCollection'],
      Resource: COLLECTIONS }]);
    assert.ok(!JSON.stringify(boundary).includes('rekognition:*'));
    assert.ok(JSON.stringify(boundary).replace(/\s/g, '').length <= 6144, 'managed policy quota');
  }
});

test('P4-008 hosted API face search defaults off with no threshold', () => {
  const template = Template.fromStack(new HostedRuntimeStack(new App())).toJSON();
  assert.deepEqual(template.Parameters.FaceProvider.AllowedValues, ['disabled', 'rekognition']);
  assert.equal(template.Parameters.FaceProvider.Default, 'disabled');
  assert.equal(template.Parameters.FaceMatchThreshold.Default, '');
  const pattern = new RegExp(template.Parameters.FaceMatchThreshold.AllowedPattern);
  for (const ok of ['', '50', '87.5', '99.99', '100', '100.00']) assert.ok(pattern.test(ok), ok);
  for (const bad of ['49.99', '101', '100.5', '9', '87.555', 'x', ' 90']) assert.ok(!pattern.test(bad), bad);
  const env = template.Resources.ApiTask.Properties.ContainerDefinitions[0].Environment as Doc[];
  assert.ok(env.some(e => e.Name === 'MARATHON_FACE_PROVIDER' && e.Value.Ref === 'FaceProvider'));
  const conditional = env.filter(e => e['Fn::If']);
  assert.deepEqual(conditional, [{ 'Fn::If': ['HasFaceMatchThreshold',
    { Name: 'MARATHON_FACE_MATCH_THRESHOLD', Value: { Ref: 'FaceMatchThreshold' } }, { Ref: 'AWS::NoValue' }] }]);
  const init = template.Resources.InitializationTask.Properties.ContainerDefinitions[0].Environment as Doc[];
  assert.ok(!JSON.stringify(init).includes('MARATHON_FACE'), 'initializer gets no face settings');
});
