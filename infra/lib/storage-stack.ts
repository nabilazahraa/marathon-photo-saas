import { CfnResource, StackProps, Tags, Fn, Duration, RemovalPolicy, ArnFormat, Aws, CfnParameter, CfnCondition, aws_ec2 as ec2, aws_rds as rds, aws_secretsmanager as secretsmanager, aws_s3 as s3, aws_sqs as sqs, aws_iam as iam } from 'aws-cdk-lib';
import { Construct } from 'constructs';
import { DevelopmentStack, publishValues, importValue, cleanupRuleArn } from './stack-contracts';
import { gen3Origin } from './runtime-origin';

export class StorageStack extends DevelopmentStack {
  constructor(scope: Construct, id = 'MarathonPhotoDevStorage', props: StackProps & { hostedUploadOrigin?: string } = {}) {
    if (id !== 'MarathonPhotoDevStorage') throw new Error('Storage stack name is fixed');
    super(scope, id, props);
    const bucket = (name: string): s3.Bucket => {
      const result = new s3.Bucket(this, name, {
        bucketName: Fn.sub(`marathonphotodev-${name.toLowerCase()}-\${AWS::AccountId}-us-east-1-v1`),
        blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
        encryption: s3.BucketEncryption.S3_MANAGED,
        objectOwnership: s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
        enforceSSL: true, minimumTLSVersion: 1.2,
        versioned: false, removalPolicy: RemovalPolicy.RETAIN,
        lifecycleRules: [{ id: 'AbortAbandonedMultipart', abortIncompleteMultipartUploadAfter: Duration.days(1) }],
      });
      // Retaining only the bucket would otherwise remove its TLS denies on stack deletion.
      result.policy!.applyRemovalPolicy(RemovalPolicy.RETAIN);
      return result;
    };
    const originals = bucket('Originals');
    // Browser part uploads (P3-024): one exact dashboard origin, PUT only, only the signed
    // checksum header (browsers set Content-Length themselves), ETag readable for completion.
    // Empty by default: no CORS rule exists until the owner-approved origin is supplied.
    const uploadOrigin = new CfnParameter(this, 'UploadOrigin', {
      type: 'String', default: '',
      allowedPattern: '^$|^https://[a-z0-9]([a-z0-9-]*[a-z0-9])?(\\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+(:[0-9]{1,5})?$|^http://localhost(:[0-9]{1,5})?$',
      description: 'Exact dashboard origin allowed to PUT presigned original parts (https, or http://localhost for local development). Empty disables browser uploads.',
    });
    const browserUploads = new CfnCondition(this, 'BrowserUploadsEnabled', {
      expression: Fn.conditionNot(Fn.conditionEquals(uploadOrigin.valueAsString, '')),
    });
    (originals.node.defaultChild as s3.CfnBucket).addPropertyOverride('CorsConfiguration', Fn.conditionIf(
      browserUploads.logicalId,
      { CorsRules: [{ Id: 'BrowserPartUploads', AllowedMethods: ['PUT'], AllowedOrigins: [uploadOrigin.valueAsString, ...(props.hostedUploadOrigin ? [gen3Origin(props.hostedUploadOrigin)] : [])],
        AllowedHeaders: ['x-amz-checksum-sha256'], ExposedHeaders: ['ETag'], MaxAge: 600 }] },
      Aws.NO_VALUE,
    ));
    const previews = bucket('Previews');
    // No S3 notifications: only the authorized complete API enqueues jobs (#24).

    publishValues(this, 'Storage', { OriginalsBucketName: originals.bucketName, OriginalsBucketArn: originals.bucketArn,
      PreviewsBucketName: previews.bucketName, PreviewsBucketArn: previews.bucketArn });
  }
}
