# P3 002 fifth deployment resource inventory and permission matrix

**Current R1 implementation:** the exact authorized patch adds only the two
recovery list actions on Worker/DemoApi root roles in identity and boundary.
Sid-only compaction plus that grant yields a 5,977-character boundary; EP3 is
4,257. All 75 application resources remain identical. Current JSON policy catalog,
sizes and boundary references are refreshed; `Statement[0]` through `Statement[5]`
are exact zero-based boundary references, not fabricated statement Sids. Historical
Sid labels have an explicit alias map. The new R1 scope adds no provider action or
speculative grant. [Implementation/proof](../p3-002-r1-local-implementation-2026-11-24.md).
All 37 tests and 1,029 scope cases pass; fresh independent review remains pending.
F2 remains partly resolved, not closed; see the later independent live review and
the residual-risk register for the five remaining applicability uncertainties.

**Historical F1/F2 remediation:** F1 is locally corrected by DashboardTagging; the
execution boundary is unchanged. F2 remains open. See the complete
[183-row disposition table](lifecycle-dispositions.md) and
[machine-readable evidence](lifecycle-dispositions.json) for current category,
missing evidence and validation method. The generated JSON matrix has refreshed
identity/boundary references and per-resource context assessments. The original
inventory and schema-declaration tables below remain traceability evidence;
action-name presence alone is not an authorization pass. Historical AWS results
are not fresh observations by this remediation session.

Per-resource authorization coverage of the source candidate: **UNVERIFIED**. Overall fifth-deployment readiness: **FAIL** because the live execution policy lacks the mapping tag statement; see the [audit report](README.md). All 75 application resources are enumerated below. The full per-resource create/read/update/delete/list API/action, supported ARN types/conditions, existing allow/deny/boundary statements and synthetic scope probes are in [permission-matrix.json](permission-matrix.json). No row is a live authorization pass.

Full provider handler declarations are feature supersets. A missing action is an actual local grant gap, but its invocation for this model can be conditional. Collection list handlers are shown separately from read/stabilization. Empty update handlers generally mean replacement, not permission-free modification. Tagging APIs are identified separately in each profile.

## Inventory

| # | CloudFormation logical ID | Resource type | Delete / replace | Profile |
|---|---|---|---|---|
| 1 | `Network1C6012B5` | `AWS::EC2::VPC` | Delete / Delete | [assessment](#aws-ec2-vpc) |
| 2 | `NetworkegressSubnet1SubnetDD9141E9` | `AWS::EC2::Subnet` | Delete / Delete | [assessment](#aws-ec2-subnet) |
| 3 | `NetworkegressSubnet1RouteTable785C18D9` | `AWS::EC2::RouteTable` | Delete / Delete | [assessment](#aws-ec2-routetable) |
| 4 | `NetworkegressSubnet1RouteTableAssociation99474F35` | `AWS::EC2::SubnetRouteTableAssociation` | Delete / Delete | [assessment](#aws-ec2-subnetroutetableassociation) |
| 5 | `NetworkegressSubnet1DefaultRoute6B128370` | `AWS::EC2::Route` | Delete / Delete | [assessment](#aws-ec2-route) |
| 6 | `NetworkegressSubnet1EIP83D80161` | `AWS::EC2::EIP` | Delete / Delete | [assessment](#aws-ec2-eip) |
| 7 | `NetworkegressSubnet1NATGateway471A9240` | `AWS::EC2::NatGateway` | Delete / Delete | [assessment](#aws-ec2-natgateway) |
| 8 | `NetworkegressSubnet2Subnet5FB97FE1` | `AWS::EC2::Subnet` | Delete / Delete | [assessment](#aws-ec2-subnet) |
| 9 | `NetworkegressSubnet2RouteTable9D1BC20A` | `AWS::EC2::RouteTable` | Delete / Delete | [assessment](#aws-ec2-routetable) |
| 10 | `NetworkegressSubnet2RouteTableAssociation38A7DCAA` | `AWS::EC2::SubnetRouteTableAssociation` | Delete / Delete | [assessment](#aws-ec2-subnetroutetableassociation) |
| 11 | `NetworkegressSubnet2DefaultRouteC1AA2A20` | `AWS::EC2::Route` | Delete / Delete | [assessment](#aws-ec2-route) |
| 12 | `NetworkworkerSubnet1SubnetF4DF6598` | `AWS::EC2::Subnet` | Delete / Delete | [assessment](#aws-ec2-subnet) |
| 13 | `NetworkworkerSubnet1RouteTable9D2BFAC1` | `AWS::EC2::RouteTable` | Delete / Delete | [assessment](#aws-ec2-routetable) |
| 14 | `NetworkworkerSubnet1RouteTableAssociationA3061155` | `AWS::EC2::SubnetRouteTableAssociation` | Delete / Delete | [assessment](#aws-ec2-subnetroutetableassociation) |
| 15 | `NetworkworkerSubnet1DefaultRouteD04A10A4` | `AWS::EC2::Route` | Delete / Delete | [assessment](#aws-ec2-route) |
| 16 | `NetworkworkerSubnet2SubnetF1BCAEE3` | `AWS::EC2::Subnet` | Delete / Delete | [assessment](#aws-ec2-subnet) |
| 17 | `NetworkworkerSubnet2RouteTable5BD945D7` | `AWS::EC2::RouteTable` | Delete / Delete | [assessment](#aws-ec2-routetable) |
| 18 | `NetworkworkerSubnet2RouteTableAssociation488C1BFD` | `AWS::EC2::SubnetRouteTableAssociation` | Delete / Delete | [assessment](#aws-ec2-subnetroutetableassociation) |
| 19 | `NetworkworkerSubnet2DefaultRouteD90B188F` | `AWS::EC2::Route` | Delete / Delete | [assessment](#aws-ec2-route) |
| 20 | `NetworkdatabaseSubnet1SubnetE06A12D6` | `AWS::EC2::Subnet` | Delete / Delete | [assessment](#aws-ec2-subnet) |
| 21 | `NetworkdatabaseSubnet1RouteTable92720FEF` | `AWS::EC2::RouteTable` | Delete / Delete | [assessment](#aws-ec2-routetable) |
| 22 | `NetworkdatabaseSubnet1RouteTableAssociation7461A8DA` | `AWS::EC2::SubnetRouteTableAssociation` | Delete / Delete | [assessment](#aws-ec2-subnetroutetableassociation) |
| 23 | `NetworkdatabaseSubnet2Subnet71245F70` | `AWS::EC2::Subnet` | Delete / Delete | [assessment](#aws-ec2-subnet) |
| 24 | `NetworkdatabaseSubnet2RouteTable5DEE142D` | `AWS::EC2::RouteTable` | Delete / Delete | [assessment](#aws-ec2-routetable) |
| 25 | `NetworkdatabaseSubnet2RouteTableAssociationDD50C99E` | `AWS::EC2::SubnetRouteTableAssociation` | Delete / Delete | [assessment](#aws-ec2-subnetroutetableassociation) |
| 26 | `NetworkIGW094D9CE3` | `AWS::EC2::InternetGateway` | Delete / Delete | [assessment](#aws-ec2-internetgateway) |
| 27 | `NetworkVPCGWDA581511` | `AWS::EC2::VPCGatewayAttachment` | Delete / Delete | [assessment](#aws-ec2-vpcgatewayattachment) |
| 28 | `NetworkS3C0D10ADE` | `AWS::EC2::VPCEndpoint` | Delete / Delete | [assessment](#aws-ec2-vpcendpoint) |
| 29 | `WorkerNetwork4867F29F` | `AWS::EC2::SecurityGroup` | Delete / Delete | [assessment](#aws-ec2-securitygroup) |
| 30 | `WorkerNetworktoMarathonPhotoDevDatabaseNetworkE4CACEEE5432C7C34177` | `AWS::EC2::SecurityGroupEgress` | Delete / Delete | [assessment](#aws-ec2-securitygroupegress) |
| 31 | `DemoApiNetwork965FA5F7` | `AWS::EC2::SecurityGroup` | Delete / Delete | [assessment](#aws-ec2-securitygroup) |
| 32 | `DemoApiNetworktoMarathonPhotoDevDatabaseNetworkE4CACEEE54326DB86CFD` | `AWS::EC2::SecurityGroupEgress` | Delete / Delete | [assessment](#aws-ec2-securitygroupegress) |
| 33 | `DatabaseNetwork56A0AE36` | `AWS::EC2::SecurityGroup` | Delete / Delete | [assessment](#aws-ec2-securitygroup) |
| 34 | `DatabaseNetworkfromMarathonPhotoDevWorkerNetwork0382E0ED54325DAA256E` | `AWS::EC2::SecurityGroupIngress` | Delete / Delete | [assessment](#aws-ec2-securitygroupingress) |
| 35 | `DatabaseNetworkfromMarathonPhotoDevDemoApiNetwork6B32EE3854325032735D` | `AWS::EC2::SecurityGroupIngress` | Delete / Delete | [assessment](#aws-ec2-securitygroupingress) |
| 36 | `Originals63BA965B` | `AWS::S3::Bucket` | Retain / Retain | [assessment](#aws-s3-bucket) |
| 37 | `OriginalsPolicyF3AD4964` | `AWS::S3::BucketPolicy` | Retain / Retain | [assessment](#aws-s3-bucketpolicy) |
| 38 | `Previews34B4C4F9` | `AWS::S3::Bucket` | Retain / Retain | [assessment](#aws-s3-bucket) |
| 39 | `PreviewsPolicy713A1F85` | `AWS::S3::BucketPolicy` | Retain / Retain | [assessment](#aws-s3-bucketpolicy) |
| 40 | `ProcessingDeadLetter7ECE3777` | `AWS::SQS::Queue` | Retain / Retain | [assessment](#aws-sqs-queue) |
| 41 | `ProcessingDeadLetterPolicy1EE9E753` | `AWS::SQS::QueuePolicy` | Retain / Retain | [assessment](#aws-sqs-queuepolicy) |
| 42 | `Processing8219A923` | `AWS::SQS::Queue` | Retain / Retain | [assessment](#aws-sqs-queue) |
| 43 | `ProcessingPolicyB583F103` | `AWS::SQS::QueuePolicy` | Retain / Retain | [assessment](#aws-sqs-queuepolicy) |
| 44 | `DatabaseParameters4609B2CF` | `AWS::RDS::DBParameterGroup` | Delete / Delete | [assessment](#aws-rds-dbparametergroup) |
| 45 | `DatabaseSubnetGroup7D60F180` | `AWS::RDS::DBSubnetGroup` | Delete / Delete | [assessment](#aws-rds-dbsubnetgroup) |
| 46 | `MarathonPhotoDevDatabaseSecret25E106533fdaad7efa858a3daf9490cf0a702aeb` | `AWS::SecretsManager::Secret` | Retain / Retain | [assessment](#aws-secretsmanager-secret) |
| 47 | `DatabaseSecretAttachmentE5D1B020` | `AWS::SecretsManager::SecretTargetAttachment` | Retain / Retain | [assessment](#aws-secretsmanager-secrettargetattachment) |
| 48 | `DatabaseB269D8BB` | `AWS::RDS::DBInstance` | Snapshot / Snapshot | [assessment](#aws-rds-dbinstance) |
| 49 | `appLoginEA07F744` | `AWS::SecretsManager::Secret` | Retain / Retain | [assessment](#aws-secretsmanager-secret) |
| 50 | `identityLoginF78D7171` | `AWS::SecretsManager::Secret` | Retain / Retain | [assessment](#aws-secretsmanager-secret) |
| 51 | `workerLoginADE03208` | `AWS::SecretsManager::Secret` | Retain / Retain | [assessment](#aws-secretsmanager-secret) |
| 52 | `publicLogin851F0C1F` | `AWS::SecretsManager::Secret` | Retain / Retain | [assessment](#aws-secretsmanager-secret) |
| 53 | `DemoApiRole645D9D3A` | `AWS::IAM::Role` | Delete / Delete | [assessment](#aws-iam-role) |
| 54 | `DemoApiRoleDefaultPolicy5BF8A044` | `AWS::IAM::Policy` | Delete / Delete | [assessment](#aws-iam-policy) |
| 55 | `UploadRole66CFAE20` | `AWS::IAM::Role` | Delete / Delete | [assessment](#aws-iam-role) |
| 56 | `UploadRoleDefaultPolicy918CA478` | `AWS::IAM::Policy` | Delete / Delete | [assessment](#aws-iam-policy) |
| 57 | `WorkerRole8DD27D41` | `AWS::IAM::Role` | Delete / Delete | [assessment](#aws-iam-role) |
| 58 | `WorkerRoleDefaultPolicy1750E153` | `AWS::IAM::Policy` | Delete / Delete | [assessment](#aws-iam-policy) |
| 59 | `WorkerLogsC1193B08` | `AWS::Logs::LogGroup` | Delete / Delete | [assessment](#aws-logs-loggroup) |
| 60 | `Worker11F36D0F` | `AWS::Lambda::Function` | Delete / Delete | [assessment](#aws-lambda-function) |
| 61 | `WorkerSqsEventSourceMarathonPhotoDevProcessingE03DEBBDB78E8661` | `AWS::Lambda::EventSourceMapping` | Delete / Delete | [assessment](#aws-lambda-eventsourcemapping) |
| 62 | `UploadCleanup938E33F2` | `AWS::Lambda::Function` | Delete / Delete | [assessment](#aws-lambda-function) |
| 63 | `UploadCleanupSchedule66CEE25C` | `AWS::Events::Rule` | Delete / Delete | [assessment](#aws-events-rule) |
| 64 | `UploadCleanupScheduleAllowEventRuleMarathonPhotoDevUploadCleanupDA273ECA6D61366F` | `AWS::Lambda::Permission` | Delete / Delete | [assessment](#aws-lambda-permission) |
| 65 | `Alerts91F83244` | `AWS::SNS::Topic` | Retain / Retain | [assessment](#aws-sns-topic) |
| 66 | `AlertsPolicy425C338D` | `AWS::SNS::TopicPolicy` | Retain / Retain | [assessment](#aws-sns-topicpolicy) |
| 67 | `ApprovedAlertSubscription` | `AWS::SNS::Subscription` | Retain / Retain | [assessment](#aws-sns-subscription) |
| 68 | `DeadLetterVisibleBA204BF6` | `AWS::CloudWatch::Alarm` | Delete / Delete | [assessment](#aws-cloudwatch-alarm) |
| 69 | `QueueAge68CAA7D9` | `AWS::CloudWatch::Alarm` | Delete / Delete | [assessment](#aws-cloudwatch-alarm) |
| 70 | `WorkerErrorsDD2E3D24` | `AWS::CloudWatch::Alarm` | Delete / Delete | [assessment](#aws-cloudwatch-alarm) |
| 71 | `CleanupErrorsA90E0E15` | `AWS::CloudWatch::Alarm` | Delete / Delete | [assessment](#aws-cloudwatch-alarm) |
| 72 | `WorkerThrottles52093378` | `AWS::CloudWatch::Alarm` | Delete / Delete | [assessment](#aws-cloudwatch-alarm) |
| 73 | `DatabaseLowStorage136FF46B` | `AWS::CloudWatch::Alarm` | Delete / Delete | [assessment](#aws-cloudwatch-alarm) |
| 74 | `DatabaseCpuAA74764B` | `AWS::CloudWatch::Alarm` | Delete / Delete | [assessment](#aws-cloudwatch-alarm) |
| 75 | `Operations993AC38D` | `AWS::CloudWatch::Dashboard` | Delete / Delete | [assessment](#aws-cloudwatch-dashboard) |

## Resource type permission profiles

### AWS::CloudWatch::Alarm

Seven named alarms; PutMetricAlarm/DescribeAlarms/Tag/Untag/ListTags/DeleteAlarms present on alarm prefix. SNS publish is service resource-policy permission, not an execution-role Publish grant.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-cloudwatch-alarm.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `cloudwatch:PutMetricAlarm`, `cloudwatch:DescribeAlarms`, `cloudwatch:TagResource`, `cloudwatch:ListTagsForResource` | No action-name gap; resource/condition/live checks still apply |
| read | `cloudwatch:DescribeAlarms`, `cloudwatch:ListTagsForResource` | No action-name gap; resource/condition/live checks still apply |
| update | `cloudwatch:PutMetricAlarm`, `cloudwatch:DescribeAlarms`, `cloudwatch:TagResource`, `cloudwatch:UntagResource`, `cloudwatch:ListTagsForResource` | No action-name gap; resource/condition/live checks still apply |
| delete | `cloudwatch:DeleteAlarms`, `cloudwatch:DescribeAlarms` | No action-name gap; resource/condition/live checks still apply |
| list | `cloudwatch:DescribeAlarms` | No action-name gap; resource/condition/live checks still apply |

**Tag and tag-read APIs:** `cloudwatch:ListTagsForResource`, `cloudwatch:TagResource`, `cloudwatch:UntagResource`

**Authorization references:** [cloudwatch](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazoncloudwatch.html)

### AWS::CloudWatch::Dashboard

Global dashboard ARN with empty region and exact account-specific name. F1 is
locally corrected by DashboardTagging for TagResource, UntagResource and
ListTagsForResource through us-east-1. Put/Get/Delete remain covered and the
execution boundary is unchanged. ListDashboards is absent but collection-only.
Resource-specific positive/negative tests cover endpoint and identity/boundary
intersection; no live authorization pass is claimed.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-cloudwatch-dashboard.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `cloudwatch:PutDashboard`, `cloudwatch:GetDashboard`, `cloudwatch:TagResource` | No action-name gap; resource/condition/live checks still apply |
| read | `cloudwatch:GetDashboard`, `cloudwatch:ListTagsForResource` | No action-name gap; resource/condition/live checks still apply |
| update | `cloudwatch:PutDashboard`, `cloudwatch:TagResource`, `cloudwatch:UntagResource`, `cloudwatch:ListTagsForResource` | No action-name gap; resource/condition/live checks still apply |
| delete | `cloudwatch:DeleteDashboards`, `cloudwatch:GetDashboard` | No action-name gap; resource/condition/live checks still apply |
| list | `cloudwatch:ListDashboards` | `cloudwatch:ListDashboards` |

**Tag and tag-read APIs:** `cloudwatch:ListTagsForResource`, `cloudwatch:TagResource`, `cloudwatch:UntagResource`

**Authorization references:** [cloudwatch](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazoncloudwatch.html)

### AWS::EC2::EIP

Allocation tagging is present. AcceptAddressTransfer and instance association are not configured. Do not add address-transfer rights from the schema superset.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-ec2-eip.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `ec2:AllocateAddress`, `ec2:AcceptAddressTransfer`, `ec2:DescribeAddresses`, `ec2:AssociateAddress`, `ec2:CreateTags` | `ec2:AcceptAddressTransfer`, `ec2:AssociateAddress` |
| read | `ec2:DescribeAddresses` | No action-name gap; resource/condition/live checks still apply |
| update | `ec2:DescribeAddresses`, `ec2:DisassociateAddress`, `ec2:DeleteTags`, `ec2:CreateTags`, `ec2:AssociateAddress` | `ec2:DisassociateAddress`, `ec2:DeleteTags`, `ec2:AssociateAddress` |
| delete | `ec2:ReleaseAddress`, `ec2:DescribeAddresses`, `ec2:DisassociateAddress` | `ec2:DisassociateAddress` |
| list | `ec2:DescribeAddresses` | No action-name gap; resource/condition/live checks still apply |

**Tag and tag-read APIs:** `ec2:CreateTags`, `ec2:DeleteTags`

**Authorization references:** [ec2](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonec2.html)

### AWS::EC2::InternetGateway

Attach/detach apply to tagged VPC and gateway resources. DeleteTags/update retagging are intentionally unavailable.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-ec2-internetgateway.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `ec2:CreateInternetGateway`, `ec2:CreateTags`, `ec2:DescribeInternetGateways` | No action-name gap; resource/condition/live checks still apply |
| read | `ec2:DescribeInternetGateways` | No action-name gap; resource/condition/live checks still apply |
| update | `ec2:DeleteTags`, `ec2:CreateTags`, `ec2:DescribeInternetGateways` | `ec2:DeleteTags` |
| delete | `ec2:DeleteInternetGateway`, `ec2:DescribeInternetGateways` | No action-name gap; resource/condition/live checks still apply |
| list | `ec2:DescribeInternetGateways` | No action-name gap; resource/condition/live checks still apply |

**Tag and tag-read APIs:** `ec2:CreateTags`, `ec2:DeleteTags`

**Authorization references:** [ec2](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonec2.html)

### AWS::EC2::NatGateway

Public NAT with one EIP. Creation/tagging/deletion actions exist; quota, EIP readiness and EC2 multi-resource/tag context remain live checks. Private/multi-address update branches are not configured.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-ec2-natgateway.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `ec2:CreateNatGateway`, `ec2:DescribeNatGateways`, `ec2:CreateTags` | No action-name gap; resource/condition/live checks still apply |
| read | `ec2:DescribeNatGateways` | No action-name gap; resource/condition/live checks still apply |
| update | `ec2:DescribeNatGateways`, `ec2:CreateTags`, `ec2:DeleteTags`, `ec2:AssociateNatGatewayAddress`, `ec2:DisassociateNatGatewayAddress`, `ec2:AssignPrivateNatGatewayAddress`, `ec2:UnassignPrivateNatGatewayAddress` | `ec2:DeleteTags`, `ec2:AssociateNatGatewayAddress`, `ec2:DisassociateNatGatewayAddress`, `ec2:AssignPrivateNatGatewayAddress`, `ec2:UnassignPrivateNatGatewayAddress` |
| delete | `ec2:DeleteNatGateway`, `ec2:DescribeNatGateways` | No action-name gap; resource/condition/live checks still apply |
| list | `ec2:DescribeNatGateways` | No action-name gap; resource/condition/live checks still apply |

**Tag and tag-read APIs:** `ec2:CreateTags`, `ec2:DeleteTags`

**Authorization references:** [ec2](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonec2.html)

### AWS::EC2::Route

IAM scope is the parent tagged route table, not a route ARN. IGW/NAT destination references do not grant destination management.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-ec2-route.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `ec2:CreateRoute`, `ec2:DescribeRouteTables`, `ec2:DescribeNetworkInterfaces` | No action-name gap; resource/condition/live checks still apply |
| read | `ec2:DescribeRouteTables` | No action-name gap; resource/condition/live checks still apply |
| update | `ec2:ReplaceRoute`, `ec2:DescribeRouteTables`, `ec2:DescribeNetworkInterfaces` | No action-name gap; resource/condition/live checks still apply |
| delete | `ec2:DeleteRoute`, `ec2:DescribeRouteTables` | No action-name gap; resource/condition/live checks still apply |
| list | `ec2:DescribeRouteTables` | No action-name gap; resource/condition/live checks still apply |

**Tag and tag-read APIs:** None declared

**Authorization references:** [ec2](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonec2.html)

### AWS::EC2::RouteTable

Create and read are covered by action; mutations require project/env tags. Ordinary retagging/DeleteTags are deliberately unavailable.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-ec2-routetable.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `ec2:CreateRouteTable`, `ec2:CreateTags`, `ec2:DescribeRouteTables` | No action-name gap; resource/condition/live checks still apply |
| read | `ec2:DescribeRouteTables` | No action-name gap; resource/condition/live checks still apply |
| update | `ec2:CreateTags`, `ec2:DeleteTags`, `ec2:DescribeRouteTables` | `ec2:DeleteTags` |
| delete | `ec2:DescribeRouteTables`, `ec2:DeleteRouteTable` | No action-name gap; resource/condition/live checks still apply |
| list | `ec2:DescribeRouteTables` | No action-name gap; resource/condition/live checks still apply |

**Tag and tag-read APIs:** `ec2:CreateTags`, `ec2:DeleteTags`

**Authorization references:** [ec2](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonec2.html)

### AWS::EC2::SecurityGroup

Inline egress and separate ingress resources. Description-update APIs and DescribeInstances rollback dependency are absent. Tag conditions must hold on every authorized group.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-ec2-securitygroup.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `ec2:CreateSecurityGroup`, `ec2:DescribeSecurityGroups`, `ec2:RevokeSecurityGroupEgress`, `ec2:AuthorizeSecurityGroupEgress`, `ec2:AuthorizeSecurityGroupIngress`, `ec2:CreateTags` | No action-name gap; resource/condition/live checks still apply |
| read | `ec2:DescribeSecurityGroups` | No action-name gap; resource/condition/live checks still apply |
| update | `ec2:RevokeSecurityGroupEgress`, `ec2:RevokeSecurityGroupIngress`, `ec2:DescribeSecurityGroups`, `ec2:AuthorizeSecurityGroupEgress`, `ec2:AuthorizeSecurityGroupIngress`, `ec2:UpdateSecurityGroupRuleDescriptionsIngress`, `ec2:UpdateSecurityGroupRuleDescriptionsEgress`, `ec2:CreateTags`, `ec2:DeleteTags` | `ec2:UpdateSecurityGroupRuleDescriptionsIngress`, `ec2:UpdateSecurityGroupRuleDescriptionsEgress`, `ec2:DeleteTags` |
| delete | `ec2:DescribeSecurityGroups`, `ec2:DeleteSecurityGroup`, `ec2:DescribeInstances` | `ec2:DescribeInstances` |
| list | `ec2:DescribeSecurityGroups` | No action-name gap; resource/condition/live checks still apply |

**Tag and tag-read APIs:** `ec2:CreateTags`, `ec2:DeleteTags`

**Authorization references:** [ec2](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonec2.html)

### AWS::EC2::SecurityGroupEgress

Scope is the destination group. UpdateSecurityGroupRuleDescriptionsEgress is absent. Existing TLS and DB-only egress are unchanged.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-ec2-securitygroupegress.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `ec2:AuthorizeSecurityGroupEgress`, `ec2:RevokeSecurityGroupEgress`, `ec2:DescribeSecurityGroupRules` | No action-name gap; resource/condition/live checks still apply |
| read | `ec2:DescribeSecurityGroupRules` | No action-name gap; resource/condition/live checks still apply |
| update | `ec2:UpdateSecurityGroupRuleDescriptionsEgress` | `ec2:UpdateSecurityGroupRuleDescriptionsEgress` |
| delete | `ec2:RevokeSecurityGroupEgress`, `ec2:DescribeSecurityGroupRules` | No action-name gap; resource/condition/live checks still apply |
| list | `ec2:DescribeSecurityGroupRules` | No action-name gap; resource/condition/live checks still apply |

**Tag and tag-read APIs:** None declared

**Authorization references:** [ec2](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonec2.html)

### AWS::EC2::SecurityGroupIngress

Scope is the destination group. UpdateSecurityGroupRuleDescriptionsIngress is absent. No broad ingress or new network changes are introduced.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-ec2-securitygroupingress.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `ec2:DescribeSecurityGroupRules`, `ec2:AuthorizeSecurityGroupIngress` | No action-name gap; resource/condition/live checks still apply |
| read | `ec2:DescribeSecurityGroups`, `ec2:DescribeSecurityGroupRules` | No action-name gap; resource/condition/live checks still apply |
| update | `ec2:UpdateSecurityGroupRuleDescriptionsIngress` | `ec2:UpdateSecurityGroupRuleDescriptionsIngress` |
| delete | `ec2:DescribeSecurityGroupRules`, `ec2:RevokeSecurityGroupIngress` | No action-name gap; resource/condition/live checks still apply |
| list | `ec2:DescribeSecurityGroupRules` | No action-name gap; resource/condition/live checks still apply |

**Tag and tag-read APIs:** None declared

**Authorization references:** [ec2](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonec2.html)

### AWS::EC2::Subnet

VPC/subnet resources and tag context matter. DescribeNetworkAcls is absent. IPv6 association branches are not configured. New tag editing is intentionally not authorized.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-ec2-subnet.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `ec2:DescribeSubnets`, `ec2:CreateSubnet`, `ec2:CreateTags`, `ec2:ModifySubnetAttribute` | No action-name gap; resource/condition/live checks still apply |
| read | `ec2:DescribeSubnets`, `ec2:DescribeNetworkAcls` | `ec2:DescribeNetworkAcls` |
| update | `ec2:DescribeSubnets`, `ec2:ModifySubnetAttribute`, `ec2:CreateTags`, `ec2:DeleteTags`, `ec2:AssociateSubnetCidrBlock`, `ec2:DisassociateSubnetCidrBlock` | `ec2:DeleteTags`, `ec2:AssociateSubnetCidrBlock`, `ec2:DisassociateSubnetCidrBlock` |
| delete | `ec2:DescribeSubnets`, `ec2:DeleteSubnet` | No action-name gap; resource/condition/live checks still apply |
| list | `ec2:DescribeSubnets`, `ec2:DescribeNetworkAcls` | `ec2:DescribeNetworkAcls` |

**Tag and tag-read APIs:** `ec2:CreateTags`, `ec2:DeleteTags`

**Authorization references:** [ec2](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonec2.html)

### AWS::EC2::SubnetRouteTableAssociation

Associate/Disassociate require authorization on parent route table/subnet. ReplaceRouteTableAssociation is declared by create handler but absent; retry/recovery path needs confirmation. No update handler: replacement.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-ec2-subnetroutetableassociation.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `ec2:AssociateRouteTable`, `ec2:ReplaceRouteTableAssociation`, `ec2:DescribeSubnets`, `ec2:DescribeRouteTables` | `ec2:ReplaceRouteTableAssociation` |
| read | `ec2:DescribeRouteTables` | No action-name gap; resource/condition/live checks still apply |
| update | No handler declared | No action-name gap; resource/condition/live checks still apply |
| delete | `ec2:DisassociateRouteTable`, `ec2:DescribeSubnets`, `ec2:DescribeRouteTables` | No action-name gap; resource/condition/live checks still apply |
| list | `ec2:DescribeRouteTables` | No action-name gap; resource/condition/live checks still apply |

**Tag and tag-read APIs:** None declared

**Authorization references:** [ec2](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonec2.html)

### AWS::EC2::VPC

Create-time tags are present. Missing schema-declared DescribeNetworkAcls/DescribeVpcEncryptionControls need handler-path confirmation. VPC encryption-control create and tenancy update are not configured.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-ec2-vpc.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `ec2:CreateTags`, `ec2:CreateVpc`, `ec2:CreateVpcEncryptionControl`, `ec2:DescribeVpcAttribute`, `ec2:DescribeVpcs`, `ec2:ModifyVpcAttribute` | `ec2:CreateVpcEncryptionControl` |
| read | `ec2:DescribeNetworkAcls`, `ec2:DescribeSecurityGroups`, `ec2:DescribeVpcAttribute`, `ec2:DescribeVpcEncryptionControls`, `ec2:DescribeVpcs` | `ec2:DescribeNetworkAcls`, `ec2:DescribeVpcEncryptionControls` |
| update | `ec2:CreateTags`, `ec2:ModifyVpcAttribute`, `ec2:DescribeVpcAttribute`, `ec2:DeleteTags`, `ec2:ModifyVpcTenancy` | `ec2:DeleteTags`, `ec2:ModifyVpcTenancy` |
| delete | `ec2:DeleteVpc`, `ec2:DescribeVpcs` | No action-name gap; resource/condition/live checks still apply |
| list | `ec2:DescribeVpcEncryptionControls`, `ec2:DescribeVpcs` | `ec2:DescribeVpcEncryptionControls` |

**Tag and tag-read APIs:** `ec2:CreateTags`, `ec2:DeleteTags`

**Authorization references:** [ec2](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonec2.html)

### AWS::EC2::VPCEndpoint

S3 Gateway endpoint, not Lattice or multi-region service. ec2:DeleteTags is absent; initial/recovery tag reconciliation is not proven. Do not add Lattice/vpce rights blindly.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-ec2-vpcendpoint.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `ec2:CreateVpcEndpoint`, `ec2:DescribeVpcEndpoints`, `ec2:DescribeSubnets`, `ec2:DescribeSecurityGroups`, `vpc-lattice:CreateServiceNetworkVpcEndpointAssociation`, `vpc-lattice:DescribeServiceNetworkVpcEndpointAssociation`, `ec2:CreateTags`, `ec2:DeleteTags`, `vpce:AllowMultiRegion`, `ec2:DescribeVpcs` | `vpc-lattice:CreateServiceNetworkVpcEndpointAssociation`, `vpc-lattice:DescribeServiceNetworkVpcEndpointAssociation`, `ec2:DeleteTags`, `vpce:AllowMultiRegion` |
| read | `ec2:DescribeVpcEndpoints`, `ec2:DescribeSubnets`, `ec2:DescribeSecurityGroups`, `vpc-lattice:DescribeServiceNetworkVpcEndpointAssociation`, `ec2:DescribeVpcs` | `vpc-lattice:DescribeServiceNetworkVpcEndpointAssociation` |
| update | `ec2:ModifyVpcEndpoint`, `ec2:DescribeVpcEndpoints`, `ec2:DescribeSubnets`, `ec2:DescribeSecurityGroups`, `vpc-lattice:CreateServiceNetworkVpcEndpointAssociation`, `vpc-lattice:DescribeServiceNetworkVpcEndpointAssociation`, `ec2:CreateTags`, `ec2:DeleteTags`, `vpce:AllowMultiRegion`, `ec2:DescribeVpcs` | `vpc-lattice:CreateServiceNetworkVpcEndpointAssociation`, `vpc-lattice:DescribeServiceNetworkVpcEndpointAssociation`, `ec2:DeleteTags`, `vpce:AllowMultiRegion` |
| delete | `ec2:DeleteVpcEndpoints`, `ec2:DescribeVpcEndpoints`, `ec2:DescribeSubnets`, `ec2:DescribeSecurityGroups`, `vpc-lattice:DescribeServiceNetworkVpcEndpointAssociation`, `ec2:CreateTags`, `ec2:DeleteTags`, `vpce:AllowMultiRegion`, `ec2:DescribeVpcs` | `vpc-lattice:DescribeServiceNetworkVpcEndpointAssociation`, `ec2:DeleteTags`, `vpce:AllowMultiRegion` |
| list | `ec2:DescribeVpcEndpoints`, `ec2:DescribeSubnets`, `ec2:DescribeSecurityGroups`, `vpc-lattice:DescribeServiceNetworkVpcEndpointAssociation`, `ec2:DescribeVpcs` | `vpc-lattice:DescribeServiceNetworkVpcEndpointAssociation` |

**Tag and tag-read APIs:** `ec2:CreateTags`, `ec2:DeleteTags`

**Authorization references:** [ec2](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonec2.html), [vpc-lattice](https://servicereference.us-east-1.amazonaws.com/v1/vpc-lattice/vpc-lattice.json), [vpce](https://servicereference.us-east-1.amazonaws.com/v1/vpce/vpce.json)

### AWS::EC2::VPCGatewayAttachment

InternetGatewayId is configured; VPN gateway branch permissions are inapplicable. Attach/detach and parent VPC/gateway tag context require live validation.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-ec2-vpcgatewayattachment.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `ec2:AttachInternetGateway`, `ec2:AttachVpnGateway`, `ec2:DescribeInternetGateways`, `ec2:DescribeVpnGateways` | `ec2:AttachVpnGateway`, `ec2:DescribeVpnGateways` |
| read | `ec2:DescribeInternetGateways`, `ec2:DescribeVpnGateways` | `ec2:DescribeVpnGateways` |
| update | `ec2:AttachInternetGateway`, `ec2:AttachVpnGateway`, `ec2:DetachInternetGateway`, `ec2:DetachVpnGateway`, `ec2:DescribeInternetGateways`, `ec2:DescribeVpnGateways` | `ec2:AttachVpnGateway`, `ec2:DetachVpnGateway`, `ec2:DescribeVpnGateways` |
| delete | `ec2:DetachInternetGateway`, `ec2:DetachVpnGateway`, `ec2:DescribeInternetGateways`, `ec2:DescribeVpnGateways` | `ec2:DetachVpnGateway`, `ec2:DescribeVpnGateways` |
| list | `ec2:DescribeInternetGateways`, `ec2:DescribeVpnGateways` | `ec2:DescribeVpnGateways` |

**Tag and tag-read APIs:** None declared

**Authorization references:** [ec2](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonec2.html)

### AWS::Events::Rule

Disabled cleanup rule. PutTargets is exact cleanup Lambda only with ForAllValues:ArnEquals plus non-null TargetArn; AddPermission is separately bounded. EventBridge DLQ send is resource-policy authorized. ListRules is a collection operation, not per-resource stabilization.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-events-rule.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `iam:PassRole`, `events:DescribeRule`, `events:PutRule`, `events:PutTargets`, `events:TagResource` | No action-name gap; resource/condition/live checks still apply |
| read | `iam:PassRole`, `events:DescribeRule`, `events:ListTargetsByRule`, `events:ListTagsForResource` | No action-name gap; resource/condition/live checks still apply |
| update | `iam:PassRole`, `events:DescribeRule`, `events:PutRule`, `events:RemoveTargets`, `events:PutTargets`, `events:UntagResource`, `events:TagResource` | No action-name gap; resource/condition/live checks still apply |
| delete | `iam:PassRole`, `events:DescribeRule`, `events:DeleteRule`, `events:RemoveTargets`, `events:ListTargetsByRule` | No action-name gap; resource/condition/live checks still apply |
| list | `events:ListRules` | `events:ListRules` |

**Tag and tag-read APIs:** `events:ListTagsForResource`, `events:TagResource`, `events:UntagResource`

**Authorization references:** [events](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazoneventbridge.html), [iam](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsidentityandaccessmanagementiam.html)

### AWS::IAM::Policy

Inline policies attached to Roles only, scoped to exact runtime role ARNs. User/group policy branches are not configured. No standalone read/list handler; GetRolePolicy is already present.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-iam-policy.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `iam:GetUserPolicy`, `iam:GetRolePolicy`, `iam:GetGroupPolicy`, `iam:PutUserPolicy`, `iam:PutRolePolicy`, `iam:PutGroupPolicy` | `iam:GetUserPolicy`, `iam:GetGroupPolicy`, `iam:PutUserPolicy`, `iam:PutGroupPolicy` |
| read | No handler declared | No action-name gap; resource/condition/live checks still apply |
| update | `iam:PutUserPolicy`, `iam:PutRolePolicy`, `iam:PutGroupPolicy`, `iam:DeleteRolePolicy`, `iam:DeleteUserPolicy`, `iam:DeleteGroupPolicy` | `iam:PutUserPolicy`, `iam:PutGroupPolicy`, `iam:DeleteUserPolicy`, `iam:DeleteGroupPolicy` |
| delete | `iam:DeleteRolePolicy`, `iam:DeleteUserPolicy`, `iam:DeleteGroupPolicy` | `iam:DeleteUserPolicy`, `iam:DeleteGroupPolicy` |
| list | No handler declared | No action-name gap; resource/condition/live checks still apply |

**Tag and tag-read APIs:** None declared

**Authorization references:** [iam](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsidentityandaccessmanagementiam.html)

### AWS::IAM::Role

Exact three runtime names and paths, immutable pre-existing RuntimeBoundary. CreateRole/PutRolePermissionsBoundary require that boundary; PassRole worker-only to Lambda. Attach/Detach managed policies and boundary removal stay denied; this model has no managed role policy attachments. UpdateRoleDescription is absent; description changes need follow-up. Execution role can edit allowed runtime-role trust, so external-access monitoring/change-set review remain mandatory.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-iam-role.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `iam:CreateRole`, `iam:PutRolePolicy`, `iam:AttachRolePolicy`, `iam:GetRolePolicy`, `iam:TagRole`, `iam:UntagRole`, `iam:GetRole` | `iam:AttachRolePolicy` |
| read | `iam:GetRole`, `iam:ListAttachedRolePolicies`, `iam:ListRolePolicies`, `iam:GetRolePolicy` | No action-name gap; resource/condition/live checks still apply |
| update | `iam:UpdateRole`, `iam:UpdateRoleDescription`, `iam:UpdateAssumeRolePolicy`, `iam:DetachRolePolicy`, `iam:AttachRolePolicy`, `iam:DeleteRolePermissionsBoundary`, `iam:PutRolePermissionsBoundary`, `iam:DeleteRolePolicy`, `iam:PutRolePolicy`, `iam:TagRole`, `iam:UntagRole` | `iam:UpdateRoleDescription`, `iam:DetachRolePolicy`, `iam:AttachRolePolicy`, `iam:DeleteRolePermissionsBoundary` |
| delete | `iam:DeleteRole`, `iam:DetachRolePolicy`, `iam:DeleteRolePolicy`, `iam:GetRole`, `iam:ListAttachedRolePolicies`, `iam:ListRolePolicies`, `iam:TagRole`, `iam:UntagRole` | `iam:DetachRolePolicy` |
| list | `iam:ListRoles` | `iam:ListRoles` |

**Tag and tag-read APIs:** `iam:TagRole`, `iam:UntagRole`

**Authorization references:** [iam](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsidentityandaccessmanagementiam.html)

### AWS::Lambda::EventSourceMapping

Disabled SQS mapping. Create/read/update/delete keep exact worker FunctionArn. Tag/Untag/ListTags use mapping ARN and region only; FunctionArn is not supported on those tag APIs. KMS filter-encryption branch is not configured; ListEventSourceMappings handler is not a normal per-resource read.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-lambda-eventsourcemapping.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `lambda:CreateEventSourceMapping`, `lambda:GetEventSourceMapping`, `lambda:TagResource`, `kms:DescribeKey`, `kms:GenerateDataKey`, `kms:Decrypt` | `kms:DescribeKey`, `kms:GenerateDataKey`, `kms:Decrypt` |
| read | `lambda:GetEventSourceMapping`, `lambda:ListTags`, `kms:Decrypt` | `kms:Decrypt` |
| update | `lambda:UpdateEventSourceMapping`, `lambda:GetEventSourceMapping`, `lambda:TagResource`, `lambda:UntagResource`, `kms:DescribeKey`, `kms:GenerateDataKey`, `kms:Decrypt` | `kms:DescribeKey`, `kms:GenerateDataKey`, `kms:Decrypt` |
| delete | `lambda:DeleteEventSourceMapping`, `lambda:GetEventSourceMapping`, `kms:Decrypt` | `kms:Decrypt` |
| list | `lambda:ListEventSourceMappings` | `lambda:ListEventSourceMappings` |

**Tag and tag-read APIs:** `lambda:ListTags`, `lambda:TagResource`, `lambda:UntagResource`

**Authorization references:** [kms](https://servicereference.us-east-1.amazonaws.com/v1/kms/kms.json), [lambda](https://docs.aws.amazon.com/service-authorization/latest/reference/list_lambda.html)

### AWS::Lambda::Function

Both functions are inline Python shells with reserved concurrency zero. PassRole is worker-only to Lambda; VPC ENIs use the bounded runtime role. Four extra read-handler configuration APIs are absent; whether absent optional properties suppress calls is not proven. No image, layer, EFS, code-signing, customer KMS or capacity-provider feature is configured.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-lambda-function.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `lambda:CreateFunction`, `lambda:GetFunction`, `lambda:PutFunctionConcurrency`, `iam:PassRole`, `s3:GetObject`, `s3:GetObjectVersion`, `ec2:DescribeSecurityGroups`, `ec2:DescribeSubnets`, `ec2:DescribeVpcs`, `elasticfilesystem:DescribeMountTargets`, `s3files:ListMountTargets`, `kms:CreateGrant`, `kms:Decrypt`, `kms:DescribeKey`, `kms:Encrypt`, `kms:GenerateDataKey`, `lambda:GetCodeSigningConfig`, `lambda:GetFunctionCodeSigningConfig`, `lambda:GetLayerVersion`, `lambda:GetRuntimeManagementConfig`, `lambda:PutRuntimeManagementConfig`, `lambda:TagResource`, `lambda:PutFunctionRecursionConfig`, `lambda:GetFunctionRecursionConfig`, `lambda:PutFunctionScalingConfig`, `lambda:PassCapacityProvider`, `lambda:AssociateRuntimeAlias`, `ecr:BatchGetImage`, `ecr:GetDownloadUrlForLayer` | `elasticfilesystem:DescribeMountTargets`, `s3files:ListMountTargets`, `kms:CreateGrant`, `kms:Decrypt`, `kms:DescribeKey`, `kms:Encrypt`, `kms:GenerateDataKey`, `lambda:GetCodeSigningConfig`, `lambda:GetFunctionCodeSigningConfig`, `lambda:GetLayerVersion`, `lambda:GetRuntimeManagementConfig`, `lambda:PutRuntimeManagementConfig`, `lambda:PutFunctionRecursionConfig`, `lambda:GetFunctionRecursionConfig`, `lambda:PutFunctionScalingConfig`, `lambda:PassCapacityProvider`, `lambda:AssociateRuntimeAlias`, `ecr:BatchGetImage`, `ecr:GetDownloadUrlForLayer` |
| read | `lambda:GetFunction`, `kms:Decrypt`, `lambda:GetFunctionCodeSigningConfig`, `lambda:GetFunctionRecursionConfig`, `lambda:GetRuntimeManagementConfig`, `lambda:GetFunctionScalingConfig` | `kms:Decrypt`, `lambda:GetFunctionCodeSigningConfig`, `lambda:GetFunctionRecursionConfig`, `lambda:GetRuntimeManagementConfig`, `lambda:GetFunctionScalingConfig` |
| update | `lambda:DeleteFunctionConcurrency`, `lambda:GetFunction`, `lambda:PutFunctionConcurrency`, `lambda:TagResource`, `lambda:UntagResource`, `lambda:UpdateFunctionConfiguration`, `lambda:UpdateFunctionCode`, `iam:PassRole`, `s3:GetObject`, `s3:GetObjectVersion`, `ec2:DescribeSecurityGroups`, `ec2:DescribeSubnets`, `ec2:DescribeVpcs`, `elasticfilesystem:DescribeMountTargets`, `s3files:ListMountTargets`, `kms:CreateGrant`, `kms:Decrypt`, `kms:DescribeKey`, `kms:GenerateDataKey`, `lambda:GetRuntimeManagementConfig`, `lambda:PutRuntimeManagementConfig`, `lambda:PutFunctionCodeSigningConfig`, `lambda:DeleteFunctionCodeSigningConfig`, `lambda:GetCodeSigningConfig`, `lambda:GetFunctionCodeSigningConfig`, `lambda:PutFunctionRecursionConfig`, `lambda:GetFunctionRecursionConfig`, `lambda:PutFunctionScalingConfig`, `lambda:PublishVersion`, `lambda:PassCapacityProvider`, `lambda:AssociateRuntimeAlias`, `ecr:BatchGetImage`, `ecr:GetDownloadUrlForLayer` | `elasticfilesystem:DescribeMountTargets`, `s3files:ListMountTargets`, `kms:CreateGrant`, `kms:Decrypt`, `kms:DescribeKey`, `kms:GenerateDataKey`, `lambda:GetRuntimeManagementConfig`, `lambda:PutRuntimeManagementConfig`, `lambda:PutFunctionCodeSigningConfig`, `lambda:DeleteFunctionCodeSigningConfig`, `lambda:GetCodeSigningConfig`, `lambda:GetFunctionCodeSigningConfig`, `lambda:PutFunctionRecursionConfig`, `lambda:GetFunctionRecursionConfig`, `lambda:PutFunctionScalingConfig`, `lambda:PublishVersion`, `lambda:PassCapacityProvider`, `lambda:AssociateRuntimeAlias`, `ecr:BatchGetImage`, `ecr:GetDownloadUrlForLayer` |
| delete | `lambda:DeleteFunction`, `lambda:GetFunction`, `ec2:DescribeNetworkInterfaces` | No action-name gap; resource/condition/live checks still apply |
| list | `lambda:ListFunctions` | `lambda:ListFunctions` |

**Tag and tag-read APIs:** `lambda:TagResource`, `lambda:UntagResource`

**Authorization references:** [ec2](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonec2.html), [ecr](https://servicereference.us-east-1.amazonaws.com/v1/ecr/ecr.json), [elasticfilesystem](https://servicereference.us-east-1.amazonaws.com/v1/elasticfilesystem/elasticfilesystem.json), [iam](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsidentityandaccessmanagementiam.html), [kms](https://servicereference.us-east-1.amazonaws.com/v1/kms/kms.json), [lambda](https://docs.aws.amazon.com/service-authorization/latest/reference/list_lambda.html), [s3](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazons3.html), [s3files](https://servicereference.us-east-1.amazonaws.com/v1/s3files/s3files.json)

### AWS::Lambda::Permission

Cleanup function only; principal events.amazonaws.com and exact rule SourceArn. AddPermission principal condition, GetPolicy and RemovePermission are present. No update handler: replacement.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-lambda-permission.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `lambda:AddPermission` | No action-name gap; resource/condition/live checks still apply |
| read | `lambda:GetPolicy` | No action-name gap; resource/condition/live checks still apply |
| update | No handler declared | No action-name gap; resource/condition/live checks still apply |
| delete | `lambda:RemovePermission` | No action-name gap; resource/condition/live checks still apply |
| list | `lambda:GetPolicy` | No action-name gap; resource/condition/live checks still apply |

**Tag and tag-read APIs:** None declared

**Authorization references:** [lambda](https://docs.aws.amazon.com/service-authorization/latest/reference/list_lambda.html)

### AWS::Logs::LogGroup

Seven-day group for both functions; no KMS, data-protection, field-index, delivery or resource-policy feature. GetDataProtectionPolicy/DescribeIndexPolicies/DescribeResourcePolicies readback are absent; actual regional handler path is not proven.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-logs-loggroup.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `logs:DescribeLogGroups`, `logs:CreateLogGroup`, `logs:PutRetentionPolicy`, `logs:TagResource`, `logs:GetDataProtectionPolicy`, `logs:PutDataProtectionPolicy`, `logs:CreateLogDelivery`, `s3:REST.PUT.OBJECT`, `firehose:TagDeliveryStream`, `logs:PutResourcePolicy`, `logs:DescribeResourcePolicies`, `logs:PutIndexPolicy`, `logs:DescribeIndexPolicies`, `logs:PutBearerTokenAuthentication` | `logs:GetDataProtectionPolicy`, `logs:PutDataProtectionPolicy`, `logs:CreateLogDelivery`, `s3:REST.PUT.OBJECT`, `firehose:TagDeliveryStream`, `logs:PutResourcePolicy`, `logs:DescribeResourcePolicies`, `logs:PutIndexPolicy`, `logs:DescribeIndexPolicies`, `logs:PutBearerTokenAuthentication` |
| read | `logs:DescribeLogGroups`, `logs:ListTagsForResource`, `logs:GetDataProtectionPolicy`, `logs:DescribeIndexPolicies`, `logs:DescribeResourcePolicies` | `logs:GetDataProtectionPolicy`, `logs:DescribeIndexPolicies`, `logs:DescribeResourcePolicies` |
| update | `logs:DescribeLogGroups`, `logs:AssociateKmsKey`, `logs:DisassociateKmsKey`, `logs:PutRetentionPolicy`, `logs:DeleteRetentionPolicy`, `logs:TagResource`, `logs:UntagResource`, `logs:ListTagsForResource`, `logs:GetDataProtectionPolicy`, `logs:PutDataProtectionPolicy`, `logs:CreateLogDelivery`, `s3:REST.PUT.OBJECT`, `firehose:TagDeliveryStream`, `logs:PutIndexPolicy`, `logs:DeleteIndexPolicy`, `logs:PutResourcePolicy`, `logs:DescribeResourcePolicies`, `logs:DeleteResourcePolicy`, `logs:PutLogGroupDeletionProtection`, `logs:PutBearerTokenAuthentication` | `logs:AssociateKmsKey`, `logs:DisassociateKmsKey`, `logs:GetDataProtectionPolicy`, `logs:PutDataProtectionPolicy`, `logs:CreateLogDelivery`, `s3:REST.PUT.OBJECT`, `firehose:TagDeliveryStream`, `logs:PutIndexPolicy`, `logs:DeleteIndexPolicy`, `logs:PutResourcePolicy`, `logs:DescribeResourcePolicies`, `logs:DeleteResourcePolicy`, `logs:PutLogGroupDeletionProtection`, `logs:PutBearerTokenAuthentication` |
| delete | `logs:DescribeLogGroups`, `logs:DeleteLogGroup`, `logs:DeleteDataProtectionPolicy` | `logs:DeleteDataProtectionPolicy` |
| list | `logs:DescribeLogGroups`, `logs:ListTagsForResource` | No action-name gap; resource/condition/live checks still apply |

**Tag and tag-read APIs:** `firehose:TagDeliveryStream`, `logs:ListTagsForResource`, `logs:TagResource`, `logs:UntagResource`

**Authorization references:** [firehose](https://servicereference.us-east-1.amazonaws.com/v1/firehose/firehose.json), [logs](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazoncloudwatchlogs.html), [s3](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazons3.html)

### AWS::RDS::DBInstance

Private encrypted PostgreSQL 17.11, generated credentials, no managed-master-secret, IAM integration roles, replica, restore-input or customer KMS property. AWSServiceRoleForRDS must pre-exist because CreateServiceLinkedRole is explicitly denied. DescribeAccountAttributes is absent; provider/read-path and default aws/rds key access require live verification. Deletion protection and snapshot/retained-backup rollback must be planned.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-rds-dbinstance.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `ec2:DescribeAccountAttributes`, `ec2:DescribeAvailabilityZones`, `ec2:DescribeInternetGateways`, `ec2:DescribeSecurityGroups`, `ec2:DescribeSubnets`, `ec2:DescribeVpcAttribute`, `ec2:DescribeVpcs`, `iam:CreateServiceLinkedRole`, `iam:GetRole`, `iam:ListRoles`, `iam:PassRole`, `kms:CreateGrant`, `kms:DescribeKey`, `rds:AddRoleToDBInstance`, `rds:AddTagsToResource`, `rds:CreateDBInstance`, `rds:CreateDBInstanceReadReplica`, `rds:DescribeDBInstances`, `rds:DescribeDBClusters`, `rds:DescribeDBClusterSnapshots`, `rds:DescribeDBInstanceAutomatedBackups`, `rds:DescribeDBSnapshots`, `rds:DescribeEvents`, `rds:ModifyDBInstance`, `rds:RebootDBInstance`, `rds:RestoreDBInstanceFromDBSnapshot`, `rds:RestoreDBInstanceToPointInTime`, `rds:StartDBInstanceAutomatedBackupsReplication`, `secretsmanager:CreateSecret`, `secretsmanager:TagResource` | `ec2:DescribeAccountAttributes`, `iam:CreateServiceLinkedRole`, `iam:ListRoles`, `kms:CreateGrant`, `kms:DescribeKey`, `rds:AddRoleToDBInstance`, `rds:CreateDBInstanceReadReplica`, `rds:DescribeDBClusters`, `rds:DescribeDBClusterSnapshots`, `rds:DescribeDBInstanceAutomatedBackups`, `rds:DescribeEvents`, `rds:RebootDBInstance`, `rds:RestoreDBInstanceFromDBSnapshot`, `rds:RestoreDBInstanceToPointInTime`, `rds:StartDBInstanceAutomatedBackupsReplication` |
| read | `ec2:DescribeAccountAttributes`, `ec2:DescribeAvailabilityZones`, `ec2:DescribeInternetGateways`, `ec2:DescribeSecurityGroups`, `ec2:DescribeSubnets`, `ec2:DescribeVpcAttribute`, `ec2:DescribeVpcs`, `rds:DescribeDBInstances` | `ec2:DescribeAccountAttributes` |
| update | `ec2:DescribeAccountAttributes`, `ec2:DescribeAvailabilityZones`, `ec2:DescribeInternetGateways`, `ec2:DescribeSecurityGroups`, `ec2:DescribeSubnets`, `ec2:DescribeVpcAttribute`, `ec2:DescribeVpcs`, `iam:CreateServiceLinkedRole`, `iam:GetRole`, `iam:ListRoles`, `iam:PassRole`, `kms:CreateGrant`, `kms:DescribeKey`, `rds:AddRoleToDBInstance`, `rds:AddTagsToResource`, `rds:DescribeDBClusters`, `rds:DescribeDBEngineVersions`, `rds:DescribeDBInstances`, `rds:DescribeDBParameterGroups`, `rds:DescribeDBInstanceAutomatedBackups`, `rds:DescribeEvents`, `rds:ModifyDBInstance`, `rds:PromoteReadReplica`, `rds:RebootDBInstance`, `rds:RemoveRoleFromDBInstance`, `rds:RemoveTagsFromResource`, `rds:StartDBInstanceAutomatedBackupsReplication`, `rds:StopDBInstanceAutomatedBackupsReplication`, `secretsmanager:CreateSecret`, `secretsmanager:TagResource` | `ec2:DescribeAccountAttributes`, `iam:CreateServiceLinkedRole`, `iam:ListRoles`, `kms:CreateGrant`, `kms:DescribeKey`, `rds:AddRoleToDBInstance`, `rds:DescribeDBClusters`, `rds:DescribeDBInstanceAutomatedBackups`, `rds:DescribeEvents`, `rds:PromoteReadReplica`, `rds:RebootDBInstance`, `rds:RemoveRoleFromDBInstance`, `rds:StartDBInstanceAutomatedBackupsReplication`, `rds:StopDBInstanceAutomatedBackupsReplication` |
| delete | `rds:AddTagsToResource`, `rds:CreateDBSnapshot`, `rds:DeleteDBInstance`, `rds:DescribeDBInstances` | No action-name gap; resource/condition/live checks still apply |
| list | `rds:DescribeDBInstances` | No action-name gap; resource/condition/live checks still apply |

**Tag and tag-read APIs:** `rds:AddTagsToResource`, `rds:RemoveTagsFromResource`, `secretsmanager:TagResource`

**Authorization references:** [ec2](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonec2.html), [iam](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsidentityandaccessmanagementiam.html), [kms](https://servicereference.us-east-1.amazonaws.com/v1/kms/kms.json), [rds](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonrds.html), [secretsmanager](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awssecretsmanager.html)

### AWS::RDS::DBParameterGroup

postgres17 group; DescribeEngineDefaultParameters fix and TLS/privacy parameters remain. Service-linked-role prerequisite is not bypassed.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-rds-dbparametergroup.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `iam:CreateServiceLinkedRole`, `rds:AddTagsToResource`, `rds:CreateDBParameterGroup`, `rds:DescribeDBParameterGroups`, `rds:DescribeDBParameters`, `rds:DescribeEngineDefaultParameters`, `rds:ListTagsForResource`, `rds:ModifyDBParameterGroup`, `rds:RemoveTagsFromResource` | `iam:CreateServiceLinkedRole` |
| read | `rds:DescribeDBParameterGroups`, `rds:DescribeDBParameters`, `rds:ListTagsForResource` | No action-name gap; resource/condition/live checks still apply |
| update | `rds:AddTagsToResource`, `rds:DescribeDBParameterGroups`, `rds:DescribeDBParameters`, `rds:DescribeEngineDefaultParameters`, `rds:ListTagsForResource`, `rds:ModifyDBParameterGroup`, `rds:ResetDBParameterGroup`, `rds:RemoveTagsFromResource` | No action-name gap; resource/condition/live checks still apply |
| delete | `rds:DeleteDBParameterGroup` | No action-name gap; resource/condition/live checks still apply |
| list | `rds:DescribeDBParameterGroups` | No action-name gap; resource/condition/live checks still apply |

**Tag and tag-read APIs:** `rds:AddTagsToResource`, `rds:ListTagsForResource`, `rds:RemoveTagsFromResource`

**Authorization references:** [iam](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsidentityandaccessmanagementiam.html), [rds](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonrds.html)

### AWS::RDS::DBSubnetGroup

Private database subnets. RDS service-linked-role creation remains denied; pre-provisioning is a security-operator prerequisite.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-rds-dbsubnetgroup.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `iam:CreateServiceLinkedRole`, `rds:CreateDBSubnetGroup`, `rds:DescribeDBSubnetGroups`, `rds:AddTagsToResource`, `rds:RemoveTagsFromResource`, `rds:ListTagsForResource` | `iam:CreateServiceLinkedRole` |
| read | `rds:DescribeDBSubnetGroups`, `rds:ListTagsForResource` | No action-name gap; resource/condition/live checks still apply |
| update | `rds:ModifyDBSubnetGroup`, `rds:DescribeDBSubnetGroups`, `rds:AddTagsToResource`, `rds:RemoveTagsFromResource`, `rds:ListTagsForResource` | No action-name gap; resource/condition/live checks still apply |
| delete | `rds:DeleteDBSubnetGroup`, `rds:DescribeDBSubnetGroups`, `rds:ListTagsForResource` | No action-name gap; resource/condition/live checks still apply |
| list | `rds:DescribeDBSubnetGroups` | No action-name gap; resource/condition/live checks still apply |

**Tag and tag-read APIs:** `rds:AddTagsToResource`, `rds:ListTagsForResource`, `rds:RemoveTagsFromResource`

**Authorization references:** [iam](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsidentityandaccessmanagementiam.html), [rds](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonrds.html)

### AWS::S3::Bucket

Private SSE-S3 buckets with lifecycle/public-block/ownership controls; original CORS is opt-in. Several schema-declared readback APIs are absent even for unconfigured features: actual handler invocation must be resolved. No replication, object lock, tables, website, versioning, customer KMS or automatic object deletion. Account-relative name-prefix grant without ResourceAccount condition is a pre-existing execution-policy exposure.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-s3-bucket.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `s3:CreateBucket`, `s3:PutBucketTagging`, `s3:TagResource`, `s3:PutBucketAbac`, `s3:PutBucketDefaultStorageClass`, `s3:PutAnalyticsConfiguration`, `s3:PutEncryptionConfiguration`, `s3:PutBucketCORS`, `s3:PutInventoryConfiguration`, `s3:PutLifecycleConfiguration`, `s3:PutMetricsConfiguration`, `s3:PutBucketNotification`, `iam:PassRole`, `s3:PutReplicationConfiguration`, `s3:PutBucketWebsite`, `s3:PutAccelerateConfiguration`, `s3:PutBucketPublicAccessBlock`, `s3:PutObjectAcl`, `s3:PutBucketObjectLockConfiguration`, `s3:GetBucketAcl`, `s3:ListBucket`, `s3:DeleteObject`, `s3:PutBucketLogging`, `s3:PutBucketVersioning`, `s3:PutBucketOwnershipControls`, `s3:PutIntelligentTieringConfiguration`, `s3:GetBucketMetadataTableConfiguration`, `s3:CreateBucketMetadataTableConfiguration`, `s3tables:CreateNamespace`, `s3tables:CreateTable`, `s3tables:CreateTableBucket`, `s3tables:GetTable`, `s3tables:PutTableBucketPolicy`, `s3tables:PutTableEncryption`, `s3tables:PutTablePolicy`, `s3tables:GetTableMetadataLocation`, `s3tables:UpdateTableMetadataLocation` | `s3:TagResource`, `s3:PutBucketAbac`, `s3:PutBucketDefaultStorageClass`, `s3:PutAnalyticsConfiguration`, `s3:PutInventoryConfiguration`, `s3:PutMetricsConfiguration`, `s3:PutBucketNotification`, `s3:PutReplicationConfiguration`, `s3:PutBucketWebsite`, `s3:PutAccelerateConfiguration`, `s3:PutObjectAcl`, `s3:PutBucketObjectLockConfiguration`, `s3:DeleteObject`, `s3:PutBucketLogging`, `s3:PutBucketVersioning`, `s3:PutIntelligentTieringConfiguration`, `s3:GetBucketMetadataTableConfiguration`, `s3:CreateBucketMetadataTableConfiguration`, `s3tables:CreateNamespace`, `s3tables:CreateTable`, `s3tables:CreateTableBucket`, `s3tables:GetTable`, `s3tables:PutTableBucketPolicy`, `s3tables:PutTableEncryption`, `s3tables:PutTablePolicy`, `s3tables:GetTableMetadataLocation`, `s3tables:UpdateTableMetadataLocation` |
| read | `s3:GetAccelerateConfiguration`, `s3:GetLifecycleConfiguration`, `s3:GetBucketPublicAccessBlock`, `s3:GetAnalyticsConfiguration`, `s3:GetBucketCORS`, `s3:GetEncryptionConfiguration`, `s3:GetInventoryConfiguration`, `s3:GetBucketLogging`, `s3:GetMetricsConfiguration`, `s3:GetBucketNotification`, `s3:GetBucketVersioning`, `s3:GetReplicationConfiguration`, `s3:GetBucketWebsite`, `s3:GetBucketObjectLockConfiguration`, `s3:GetBucketTagging`, `s3:ListTagsForResource`, `s3:GetBucketAbac`, `s3:GetBucketOwnershipControls`, `s3:GetIntelligentTieringConfiguration`, `s3:GetBucketMetadataTableConfiguration`, `s3:GetBucketDefaultStorageClass`, `s3:ListBucket` | `s3:GetAccelerateConfiguration`, `s3:GetAnalyticsConfiguration`, `s3:GetInventoryConfiguration`, `s3:GetBucketLogging`, `s3:GetMetricsConfiguration`, `s3:GetBucketNotification`, `s3:GetReplicationConfiguration`, `s3:GetBucketWebsite`, `s3:GetBucketObjectLockConfiguration`, `s3:ListTagsForResource`, `s3:GetBucketAbac`, `s3:GetIntelligentTieringConfiguration`, `s3:GetBucketMetadataTableConfiguration`, `s3:GetBucketDefaultStorageClass` |
| update | `s3:PutBucketAcl`, `s3:PutBucketTagging`, `s3:TagResource`, `s3:UntagResource`, `s3:PutBucketAbac`, `s3:PutBucketDefaultStorageClass`, `s3:PutAnalyticsConfiguration`, `s3:PutEncryptionConfiguration`, `s3:PutBucketCORS`, `s3:PutInventoryConfiguration`, `s3:PutLifecycleConfiguration`, `s3:PutMetricsConfiguration`, `s3:PutBucketNotification`, `iam:PassRole`, `s3:PutReplicationConfiguration`, `s3:PutBucketWebsite`, `s3:PutAccelerateConfiguration`, `s3:GetBucketMetadataTableConfiguration`, `s3:DeleteBucketMetadataTableConfiguration`, `s3:CreateBucketMetadataTableConfiguration`, `s3:UpdateBucketMetadataJournalTableConfiguration`, `s3:UpdateBucketMetadataInventoryTableConfiguration`, `s3:UpdateBucketMetadataAnnotationTableConfiguration`, `s3tables:CreateNamespace`, `s3tables:CreateTable`, `s3tables:CreateTableBucket`, `s3tables:GetTable`, `s3tables:PutTableBucketPolicy`, `s3tables:PutTableEncryption`, `s3tables:PutTablePolicy`, `s3tables:GetTableMetadataLocation`, `s3tables:UpdateTableMetadataLocation`, `s3:PutBucketPublicAccessBlock`, `s3:PutBucketOwnershipControls`, `s3:PutIntelligentTieringConfiguration`, `s3:DeleteBucketWebsite`, `s3:PutBucketLogging`, `s3:PutBucketVersioning`, `s3:PutBucketObjectLockConfiguration`, `s3:ListBucket` | `s3:PutBucketAcl`, `s3:TagResource`, `s3:UntagResource`, `s3:PutBucketAbac`, `s3:PutBucketDefaultStorageClass`, `s3:PutAnalyticsConfiguration`, `s3:PutInventoryConfiguration`, `s3:PutMetricsConfiguration`, `s3:PutBucketNotification`, `s3:PutReplicationConfiguration`, `s3:PutBucketWebsite`, `s3:PutAccelerateConfiguration`, `s3:GetBucketMetadataTableConfiguration`, `s3:DeleteBucketMetadataTableConfiguration`, `s3:CreateBucketMetadataTableConfiguration`, `s3:UpdateBucketMetadataJournalTableConfiguration`, `s3:UpdateBucketMetadataInventoryTableConfiguration`, `s3:UpdateBucketMetadataAnnotationTableConfiguration`, `s3tables:CreateNamespace`, `s3tables:CreateTable`, `s3tables:CreateTableBucket`, `s3tables:GetTable`, `s3tables:PutTableBucketPolicy`, `s3tables:PutTableEncryption`, `s3tables:PutTablePolicy`, `s3tables:GetTableMetadataLocation`, `s3tables:UpdateTableMetadataLocation`, `s3:PutIntelligentTieringConfiguration`, `s3:DeleteBucketWebsite`, `s3:PutBucketLogging`, `s3:PutBucketVersioning`, `s3:PutBucketObjectLockConfiguration` |
| delete | `s3:DeleteBucket`, `s3:ListBucket` | No action-name gap; resource/condition/live checks still apply |
| list | `s3:ListAllMyBuckets` | `s3:ListAllMyBuckets` |

**Tag and tag-read APIs:** `s3:GetBucketTagging`, `s3:ListTagsForResource`, `s3:PutBucketTagging`, `s3:TagResource`, `s3:UntagResource`

**Schema API aliases normalized through AWS operation authorization data:** `s3:PutBucketReplication` -> `iam:PassRole`, `s3:PutReplicationConfiguration`; `s3:PutObjectLockConfiguration` -> `s3:PutBucketObjectLockConfiguration`; `s3:DeleteBucketAnalyticsConfiguration` -> `s3:PutAnalyticsConfiguration`; `s3:DeleteBucketCors` -> `s3:PutBucketCORS`; `s3:DeleteBucketMetricsConfiguration` -> `s3:PutMetricsConfiguration`; `s3:DeleteBucketEncryption` -> `s3:PutEncryptionConfiguration`; `s3:DeleteBucketLifecycle` -> `s3:PutLifecycleConfiguration`; `s3:DeleteBucketReplication` -> `s3:PutReplicationConfiguration`

**Authorization references:** [iam](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsidentityandaccessmanagementiam.html), [s3](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazons3.html), [s3tables](https://servicereference.us-east-1.amazonaws.com/v1/s3tables/s3tables.json)

### AWS::S3::BucketPolicy

Own bucket policy Get/Put/Delete grants exist. TLS denies and retention remain. No object-level permission is required to edit the bucket policy.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-s3-bucketpolicy.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `s3:GetBucketPolicy`, `s3:PutBucketPolicy` | No action-name gap; resource/condition/live checks still apply |
| read | `s3:GetBucketPolicy` | No action-name gap; resource/condition/live checks still apply |
| update | `s3:GetBucketPolicy`, `s3:PutBucketPolicy` | No action-name gap; resource/condition/live checks still apply |
| delete | `s3:GetBucketPolicy`, `s3:DeleteBucketPolicy` | No action-name gap; resource/condition/live checks still apply |
| list | `s3:GetBucketPolicy`, `s3:ListAllMyBuckets` | `s3:ListAllMyBuckets` |

**Tag and tag-read APIs:** None declared

**Authorization references:** [s3](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazons3.html)

### AWS::SNS::Subscription

Topic-scoped Subscribe/Get/Set/Unsubscribe are valid SAR resource types. Private NoEcho email input and explicit outbound-confirmation approval still required. PendingConfirmation is not delivery proof. No confirmation email is sent by this audit.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-sns-subscription.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `iam:GetRole`, `iam:PassRole`, `sns:Subscribe` | No action-name gap; resource/condition/live checks still apply |
| read | `sns:GetSubscriptionAttributes` | No action-name gap; resource/condition/live checks still apply |
| update | `iam:GetRole`, `iam:PassRole`, `sns:SetSubscriptionAttributes` | No action-name gap; resource/condition/live checks still apply |
| delete | `sns:Unsubscribe`, `sns:GetSubscriptionAttributes` | No action-name gap; resource/condition/live checks still apply |
| list | `sns:ListSubscriptions` | `sns:ListSubscriptions` |

**Tag and tag-read APIs:** None declared

**Authorization references:** [iam](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsidentityandaccessmanagementiam.html), [sns](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonsns.html)

### AWS::SNS::Topic

Retained operational topic with private email subscription. Create/Get/Set/Tag/Untag/ListTags/ListSubscriptions are present. GetDataProtectionPolicy readback is absent; no data-protection policy or delivery role is configured.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-sns-topic.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `sns:CreateTopic`, `sns:TagResource`, `sns:Subscribe`, `sns:GetTopicAttributes`, `sns:PutDataProtectionPolicy`, `iam:GetRole`, `iam:PassRole` | `sns:PutDataProtectionPolicy` |
| read | `sns:GetTopicAttributes`, `sns:ListTagsForResource`, `sns:ListSubscriptionsByTopic`, `sns:GetDataProtectionPolicy` | `sns:GetDataProtectionPolicy` |
| update | `sns:SetTopicAttributes`, `sns:TagResource`, `sns:UntagResource`, `sns:Subscribe`, `sns:Unsubscribe`, `sns:GetTopicAttributes`, `sns:ListTagsForResource`, `sns:ListSubscriptionsByTopic`, `sns:GetDataProtectionPolicy`, `sns:PutDataProtectionPolicy`, `iam:GetRole`, `iam:PassRole` | `sns:GetDataProtectionPolicy`, `sns:PutDataProtectionPolicy` |
| delete | `sns:GetTopicAttributes`, `sns:DeleteTopic` | No action-name gap; resource/condition/live checks still apply |
| list | `sns:ListTopics` | `sns:ListTopics` |

**Tag and tag-read APIs:** `sns:ListTagsForResource`, `sns:TagResource`, `sns:UntagResource`

**Authorization references:** [iam](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsidentityandaccessmanagementiam.html), [sns](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonsns.html)

### AWS::SNS::TopicPolicy

Set/GetTopicAttributes on exact operational topic prefix; source-account/alarm-prefix CloudWatch publish and TLS deny remain. Security-alert topic is foundation-owned and explicitly protected.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-sns-topicpolicy.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `sns:SetTopicAttributes` | No action-name gap; resource/condition/live checks still apply |
| read | No handler declared | No action-name gap; resource/condition/live checks still apply |
| update | `sns:SetTopicAttributes` | No action-name gap; resource/condition/live checks still apply |
| delete | `sns:SetTopicAttributes` | No action-name gap; resource/condition/live checks still apply |
| list | No handler declared | No action-name gap; resource/condition/live checks still apply |

**Tag and tag-read APIs:** None declared

**Authorization references:** [sns](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonsns.html)

### AWS::SQS::Queue

SSE-SQS, fixed source queue and generated DLQ. Create/Get/Set/Delete/Tag/Untag/ListQueueTags are present; validate both queue/DLQ resource names and redrive policy. No customer KMS.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-sqs-queue.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `sqs:CreateQueue`, `sqs:GetQueueUrl`, `sqs:GetQueueAttributes`, `sqs:ListQueueTags`, `sqs:TagQueue` | No action-name gap; resource/condition/live checks still apply |
| read | `sqs:GetQueueAttributes`, `sqs:ListQueueTags` | No action-name gap; resource/condition/live checks still apply |
| update | `sqs:SetQueueAttributes`, `sqs:GetQueueAttributes`, `sqs:ListQueueTags`, `sqs:TagQueue`, `sqs:UntagQueue` | No action-name gap; resource/condition/live checks still apply |
| delete | `sqs:DeleteQueue`, `sqs:GetQueueAttributes` | No action-name gap; resource/condition/live checks still apply |
| list | `sqs:ListQueues` | `sqs:ListQueues` |

**Tag and tag-read APIs:** `sqs:ListQueueTags`, `sqs:TagQueue`, `sqs:UntagQueue`

**Authorization references:** [sqs](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonsqs.html)

### AWS::SQS::QueuePolicy

GetQueueAttributes/SetQueueAttributes act on each queue ARN. TLS policy and DLQ direct-send restriction remain retained.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-sqs-queuepolicy.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `sqs:SetQueueAttributes` | No action-name gap; resource/condition/live checks still apply |
| read | No handler declared | No action-name gap; resource/condition/live checks still apply |
| update | `sqs:SetQueueAttributes` | No action-name gap; resource/condition/live checks still apply |
| delete | `sqs:SetQueueAttributes` | No action-name gap; resource/condition/live checks still apply |
| list | No handler declared | No action-name gap; resource/condition/live checks still apply |

**Tag and tag-read APIs:** None declared

**Authorization references:** [sqs](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonsqs.html)

### AWS::SecretsManager::Secret

Five generated named secrets; own prefix plus six-character ARN suffix. Default Secrets Manager key, no replicas or rotation. Plaintext is never fetched by this audit.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-secretsmanager-secret.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `secretsmanager:DescribeSecret`, `secretsmanager:GetRandomPassword`, `secretsmanager:CreateSecret`, `secretsmanager:TagResource`, `secretsmanager:ReplicateSecretToRegions` | `secretsmanager:ReplicateSecretToRegions` |
| read | `secretsmanager:DescribeSecret`, `secretsmanager:GetSecretValue` | No action-name gap; resource/condition/live checks still apply |
| update | `secretsmanager:UpdateSecret`, `secretsmanager:TagResource`, `secretsmanager:UntagResource`, `secretsmanager:GetRandomPassword`, `secretsmanager:GetSecretValue`, `secretsmanager:ReplicateSecretToRegions`, `secretsmanager:RemoveRegionsFromReplication` | `secretsmanager:ReplicateSecretToRegions`, `secretsmanager:RemoveRegionsFromReplication` |
| delete | `secretsmanager:DeleteSecret`, `secretsmanager:DescribeSecret`, `secretsmanager:RemoveRegionsFromReplication` | `secretsmanager:RemoveRegionsFromReplication` |
| list | `secretsmanager:ListSecrets` | `secretsmanager:ListSecrets` |

**Tag and tag-read APIs:** `secretsmanager:TagResource`, `secretsmanager:UntagResource`

**Authorization references:** [secretsmanager](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awssecretsmanager.html)

### AWS::SecretsManager::SecretTargetAttachment

Target type is AWS::RDS::DBInstance; GetSecretValue/PutSecretValue/DescribeDBInstances apply. Redshift, cluster and DocumentDB branches are not configured. Attachment is retained.

[CloudFormation resource documentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-secretsmanager-secrettargetattachment.html); [official regional provider schemas](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/resource-type-schemas.html).

| Phase | Declared IAM actions | Local action-level gaps |
|---|---|---|
| create | `secretsmanager:GetSecretValue`, `secretsmanager:PutSecretValue`, `rds:DescribeDBInstances`, `redshift:DescribeClusters`, `rds:DescribeDBClusters`, `docdb-elastic:GetCluster`, `redshift-serverless:ListWorkgroups`, `redshift-serverless:GetNamespace` | `redshift:DescribeClusters`, `rds:DescribeDBClusters`, `docdb-elastic:GetCluster`, `redshift-serverless:ListWorkgroups`, `redshift-serverless:GetNamespace` |
| read | `secretsmanager:GetSecretValue` | No action-name gap; resource/condition/live checks still apply |
| update | `secretsmanager:GetSecretValue`, `secretsmanager:PutSecretValue`, `rds:DescribeDBInstances`, `redshift:DescribeClusters`, `rds:DescribeDBClusters`, `docdb-elastic:GetCluster`, `redshift-serverless:ListWorkgroups`, `redshift-serverless:GetNamespace` | `redshift:DescribeClusters`, `rds:DescribeDBClusters`, `docdb-elastic:GetCluster`, `redshift-serverless:ListWorkgroups`, `redshift-serverless:GetNamespace` |
| delete | `secretsmanager:GetSecretValue`, `secretsmanager:PutSecretValue` | No action-name gap; resource/condition/live checks still apply |
| list | `secretsmanager:GetSecretValue`, `secretsmanager:ListSecrets` | `secretsmanager:ListSecrets` |

**Tag and tag-read APIs:** None declared

**Authorization references:** [docdb-elastic](https://servicereference.us-east-1.amazonaws.com/v1/docdb-elastic/docdb-elastic.json), [rds](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonrds.html), [redshift](https://servicereference.us-east-1.amazonaws.com/v1/redshift/redshift.json), [redshift-serverless](https://servicereference.us-east-1.amazonaws.com/v1/redshift-serverless/redshift-serverless.json), [secretsmanager](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awssecretsmanager.html)

