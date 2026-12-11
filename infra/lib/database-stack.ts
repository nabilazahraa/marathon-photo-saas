import { CfnResource, StackProps, Tags, Fn, Duration, RemovalPolicy, ArnFormat, Aws, CfnParameter, CfnCondition, aws_ec2 as ec2, aws_rds as rds, aws_secretsmanager as secretsmanager, aws_s3 as s3, aws_sqs as sqs, aws_iam as iam } from 'aws-cdk-lib';
import { Construct } from 'constructs';
import { DevelopmentStack, publishValues, importValue, cleanupRuleArn } from './stack-contracts';

export class DatabaseStack extends DevelopmentStack {
  constructor(scope: Construct, id = 'MarathonPhotoDevDatabase', props: StackProps = {}) {
    if (id !== 'MarathonPhotoDevDatabase') throw new Error('Database stack name is fixed');
    super(scope, id, props);
    // Imported views are immutable; Network owns every security group and rule.
    const vpc = ec2.Vpc.fromVpcAttributes(this, 'NetworkView', {
      vpcId: importValue('Network', 'VpcId'),
      availabilityZones: [importValue('Network', 'DatabaseSubnet1Az'), importValue('Network', 'DatabaseSubnet2Az')],
      isolatedSubnetIds: [importValue('Network', 'DatabaseSubnet1Id'), importValue('Network', 'DatabaseSubnet2Id')],
    });
    const dbSg = ec2.SecurityGroup.fromSecurityGroupId(this, 'DatabaseNetworkView',
      importValue('Network', 'DatabaseSecurityGroupId'), { mutable: false });
    const subnetGroup = new rds.SubnetGroup(this, 'DatabaseSubnetGroup', {
      vpc, vpcSubnets: { subnetType: ec2.SubnetType.PRIVATE_ISOLATED },
      subnetGroupName: 'marathonphotodev-subnets-v1', description: 'Subnet group for Database database',
    });
    (subnetGroup.node.defaultChild as CfnResource).overrideLogicalId('DatabaseSubnetGroup7D60F180');
    const db = new rds.DatabaseInstance(this, 'Database', {
      instanceIdentifier: 'marathonphotodev-database-v1', subnetGroup,
      vpc, vpcSubnets: { subnetType: ec2.SubnetType.PRIVATE_ISOLATED }, securityGroups: [dbSg],
      engine: rds.DatabaseInstanceEngine.postgres({ version: rds.PostgresEngineVersion.of('17.11', '17') }),
      instanceType: ec2.InstanceType.of(ec2.InstanceClass.T4G, ec2.InstanceSize.MICRO),
      databaseName: 'marathon_photo_dev', port: 5432, multiAz: false,
      publiclyAccessible: false, storageEncrypted: true, storageType: rds.StorageType.GP3,
      allocatedStorage: 20, maxAllocatedStorage: 30,
      credentials: rds.Credentials.fromGeneratedSecret('marathon_bootstrap', { secretName: 'marathon-photo/dev/bootstrap' }),
      parameterGroup: new rds.ParameterGroup(this, 'DatabaseParameters', {
        engine: rds.DatabaseInstanceEngine.postgres({ version: rds.PostgresEngineVersion.of('17.11', '17') }),
        parameters: {
          'rds.force_ssl': '1', 'log_statement': 'none',
          // SQL and parameter values can contain personal data. Do not export database logs.
          'log_min_error_statement': 'panic', 'log_min_duration_statement': '-1',
          'log_min_messages': 'fatal', 'log_error_verbosity': 'terse',
          'log_parameter_max_length_on_error': '0',
        },
      }),
      backupRetention: Duration.days(7), deleteAutomatedBackups: false,
      deletionProtection: true, removalPolicy: RemovalPolicy.SNAPSHOT,
      autoMinorVersionUpgrade: true, allowMajorVersionUpgrade: false,
      enablePerformanceInsights: false,
    });
    db.secret?.applyRemovalPolicy(RemovalPolicy.RETAIN);
    // db.secret is a target attachment; retain the generated Secret itself as well.
    (db.node.findChild('Secret') as rds.DatabaseSecret).applyRemovalPolicy(RemovalPolicy.RETAIN);

    // Generate independent passwords without ever resolving them at synth or into Lambda env.
    // Secret creation does NOT create PostgreSQL roles or apply grants; see the bootstrap runbook.
    const loginSecrets = Object.fromEntries(['app', 'identity', 'worker', 'public'].map(component => {
      const secret = new secretsmanager.Secret(this, `${component}Login`, {
        secretName: `marathon-photo/dev/${component}`,
        description: `Dev ${component} LOGIN only; bootstrap must bind it to marathon_${component}_role`,
        generateSecretString: {
          secretStringTemplate: JSON.stringify({ username: `marathon_${component}`, dbname: 'marathon_photo_dev' }),
          generateStringKey: 'password', passwordLength: 40, excludePunctuation: true,
        },
      });
      secret.applyRemovalPolicy(RemovalPolicy.RETAIN);
      return [component, secret];
    })) as Record<'app' | 'identity' | 'worker' | 'public', secretsmanager.Secret>;

    (this.node.findChild('DatabaseParameters').node.defaultChild as CfnResource).addPropertyOverride(
      'DBParameterGroupName', 'marathonphotodev-postgres17-v1');
    (db.node.findChild('Secret').node.defaultChild as CfnResource).overrideLogicalId(
      'MarathonPhotoDevDatabaseSecret25E106533fdaad7efa858a3daf9490cf0a702aeb');
    publishValues(this, 'Database', { Identifier: db.instanceIdentifier, EndpointAddress: db.dbInstanceEndpointAddress,
      EndpointPort: db.dbInstanceEndpointPort, DatabaseName: 'marathon_photo_dev', WorkerSecretArn: loginSecrets.worker.secretArn,
      AppSecretArn: loginSecrets.app.secretArn, IdentitySecretArn: loginSecrets.identity.secretArn,
      PublicSecretArn: loginSecrets.public.secretArn });
  }
}
