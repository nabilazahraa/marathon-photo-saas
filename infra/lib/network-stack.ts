import { CfnResource, StackProps, Tags, Fn, Duration, RemovalPolicy, ArnFormat, Aws, CfnParameter, CfnCondition, aws_ec2 as ec2, aws_rds as rds, aws_secretsmanager as secretsmanager, aws_s3 as s3, aws_sqs as sqs, aws_iam as iam } from 'aws-cdk-lib';
import { Construct } from 'constructs';
import { DevelopmentStack, publishValues, importValue, cleanupRuleArn } from './stack-contracts';

export class NetworkStack extends DevelopmentStack {
  constructor(scope: Construct, id = 'MarathonPhotoDevNetwork', props: StackProps = {}) {
    if (id !== 'MarathonPhotoDevNetwork') throw new Error('Network stack name is fixed');
    super(scope, id, props);
    const vpc = new ec2.Vpc(this, 'Network', {
      ipAddresses: ec2.IpAddresses.cidr('10.42.0.0/16'), maxAzs: 2,
      // Deliberate dev cost/availability tradeoff. S3 bypasses NAT via its free endpoint.
      natGateways: 1,
      subnetConfiguration: [
        { name: 'egress', subnetType: ec2.SubnetType.PUBLIC, cidrMask: 24, mapPublicIpOnLaunch: false },
        { name: 'worker', subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS, cidrMask: 24 },
        { name: 'database', subnetType: ec2.SubnetType.PRIVATE_ISOLATED, cidrMask: 24 },
      ],
      gatewayEndpoints: { S3: { service: ec2.GatewayVpcEndpointAwsService.S3 } },
    });
    const workerSg = new ec2.SecurityGroup(this, 'WorkerNetwork', { vpc, allowAllOutbound: false, description: 'MarathonPhotoDev/WorkerNetwork' });
    const apiSg = new ec2.SecurityGroup(this, 'DemoApiNetwork', { vpc, allowAllOutbound: false, description: 'MarathonPhotoDev/DemoApiNetwork' });
    const dbSg = new ec2.SecurityGroup(this, 'DatabaseNetwork', { vpc, allowAllOutbound: false, description: 'MarathonPhotoDev/DatabaseNetwork' });
    for (const client of [workerSg, apiSg]) {
      client.addEgressRule(ec2.Peer.anyIpv4(), ec2.Port.tcp(443), 'AWS APIs over TLS through NAT/S3 endpoint');
      client.addEgressRule(dbSg, ec2.Port.tcp(5432), 'PostgreSQL TLS');
      dbSg.addIngressRule(client, ec2.Port.tcp(5432), 'Only worker and future private demo API');
    }

    // Preserve baseline Name tags, including NAT/EIP and subnet route tables.
    Tags.of(vpc).add('Name', 'MarathonPhotoDev/Network', { priority: 300 });
    for (const subnet of [...vpc.publicSubnets, ...vpc.privateSubnets, ...vpc.isolatedSubnets]) {
      Tags.of(subnet).add('Name', `MarathonPhotoDev/Network/${subnet.node.id}`, { priority: 350 });
    }
    // CDK embeds the enclosing stack path in peer-rule IDs. Keep traceability IDs fixed.
    for (const item of this.node.findAll()) {
      if (!(item instanceof CfnResource)) continue;
      const worker = item.node.path.includes('WorkerNetwork');
      if (item.cfnResourceType === 'AWS::EC2::SecurityGroupEgress') item.overrideLogicalId(worker
        ? 'WorkerNetworktoMarathonPhotoDevDatabaseNetworkE4CACEEE5432C7C34177'
        : 'DemoApiNetworktoMarathonPhotoDevDatabaseNetworkE4CACEEE54326DB86CFD');
      if (item.cfnResourceType === 'AWS::EC2::SecurityGroupIngress') item.overrideLogicalId(worker
        ? 'DatabaseNetworkfromMarathonPhotoDevWorkerNetwork0382E0ED54325DAA256E'
        : 'DatabaseNetworkfromMarathonPhotoDevDemoApiNetwork6B32EE3854325032735D');
    }
    publishValues(this, 'Network', {
      VpcId: vpc.vpcId,
      WorkerSubnet1Id: vpc.privateSubnets[0]!.subnetId, WorkerSubnet1Az: (vpc.privateSubnets[0]!.node.defaultChild as ec2.CfnSubnet).attrAvailabilityZone,
      WorkerSubnet2Id: vpc.privateSubnets[1]!.subnetId, WorkerSubnet2Az: (vpc.privateSubnets[1]!.node.defaultChild as ec2.CfnSubnet).attrAvailabilityZone,
      DatabaseSubnet1Id: vpc.isolatedSubnets[0]!.subnetId, DatabaseSubnet1Az: (vpc.isolatedSubnets[0]!.node.defaultChild as ec2.CfnSubnet).attrAvailabilityZone,
      DatabaseSubnet2Id: vpc.isolatedSubnets[1]!.subnetId, DatabaseSubnet2Az: (vpc.isolatedSubnets[1]!.node.defaultChild as ec2.CfnSubnet).attrAvailabilityZone,
      WorkerSecurityGroupId: workerSg.securityGroupId, DatabaseSecurityGroupId: dbSg.securityGroupId,
      DemoApiSecurityGroupId: apiSg.securityGroupId,
    });
  }
}
