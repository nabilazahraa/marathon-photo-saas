import { Aws, CfnOutput, CfnParameter, CfnRule, Fn, RemovalPolicy, Stack, Tags,
  aws_dynamodb as dynamodb, aws_iam as iam, aws_kms as kms } from 'aws-cdk-lib';
import { Construct } from 'constructs';
import { RestrictedDevelopmentSynthesizer } from './stack-contracts';

/** Ephemeral SSR identity state only; PostgreSQL remains the application database. */
export class HostedWebSessionsStack extends Stack {
  constructor(scope: Construct) {
    super(scope, 'MarathonPhotoDevHostedWebSessions', { env: { region: 'us-east-1' },
      synthesizer: new RestrictedDevelopmentSynthesizer() });
    Tags.of(this).add('project', 'marathon-photo'); Tags.of(this).add('env', 'dev');
    const account = new CfnParameter(this, 'ApprovedDevAccount', { type: 'String', allowedPattern: '[0-9]{12}' });
    const app = new CfnParameter(this, 'AmplifyAppId', { type: 'String', allowedPattern: 'd[a-z0-9]{1,19}' });
    new CfnRule(this, 'LocalOnly', { assertions: [
      { assert: Fn.conditionEquals(Aws.ACCOUNT_ID, account.valueAsString), assertDescription: 'Exact approved account' },
      { assert: Fn.conditionEquals('LOCAL_ONLY', 'RELEASED'), assertDescription: 'Independent security review and exact-head owner release required' },
    ] });
    const tableName = 'marathon-photo-dev-web-auth';
    const table = new dynamodb.CfnTable(this, 'Sessions', {
      tableName, billingMode: 'PAY_PER_REQUEST', keySchema: [{ attributeName: 'pk', keyType: 'HASH' }],
      attributeDefinitions: [{ attributeName: 'pk', attributeType: 'S' }],
      timeToLiveSpecification: { attributeName: 'ttl', enabled: true },
      sseSpecification: { sseEnabled: true, sseType: 'KMS' }, deletionProtectionEnabled: true,
      pointInTimeRecoverySpecification: { pointInTimeRecoveryEnabled: false },
    });
    table.applyRemovalPolicy(RemovalPolicy.RETAIN);
    const key = new kms.Key(this, 'EnvelopeKey', {
      description: 'Envelope encryption of ephemeral Marathon Photo development SSR identity state',
      enableKeyRotation: true, removalPolicy: RemovalPolicy.RETAIN,
    });
    Tags.of(key).add('component', 'web-session');
    const statements = [
      new iam.PolicyStatement({ actions: ['dynamodb:GetItem', 'dynamodb:PutItem', 'dynamodb:DeleteItem'],
        resources: [table.attrArn], conditions: { 'ForAllValues:StringLike': { 'dynamodb:LeadingKeys': ['session#*', 'pending#*'] },
          Null: { 'dynamodb:LeadingKeys': 'false' } } }),
      new iam.PolicyStatement({ actions: ['kms:GenerateDataKey', 'kms:Decrypt'], resources: [key.keyArn],
        conditions: { StringEquals: { 'kms:EncryptionContext:scope': tableName },
          'ForAllValues:StringEquals': { 'kms:EncryptionContextKeys': ['scope', 'record', 'expires'] },
          Null: { 'kms:EncryptionContext:record': 'false', 'kms:EncryptionContext:expires': 'false' } } }),
    ];
    const boundary = iam.ManagedPolicy.fromManagedPolicyArn(this, 'Boundary', Fn.sub(
      'arn:${AWS::Partition}:iam::${AWS::AccountId}:policy/marathon-photo/dev/WebSessionBoundary'));
    const role = new iam.Role(this, 'ComputeRole', {
      roleName: 'MarathonPhotoDev-WebSession', path: '/marathon-photo/dev/', permissionsBoundary: boundary,
      assumedBy: new iam.ServicePrincipal('amplify.amazonaws.com', { conditions: {
        StringEquals: { 'aws:SourceAccount': Aws.ACCOUNT_ID },
        ArnEquals: { 'aws:SourceArn': this.formatArn({ service: 'amplify', resource: 'apps', resourceName: app.valueAsString }) },
      } }),
      inlinePolicies: { EphemeralSessionsOnly: new iam.PolicyDocument({ statements }) },
    });
    for (const [name, value] of Object.entries({ SessionTableName: table.ref, SessionKeyArn: key.keyArn, SsrComputeRoleArn: role.roleArn }))
      new CfnOutput(this, name, { value });
  }
}
