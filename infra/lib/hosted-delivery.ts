/** Offline, exact-revision delivery grants; these documents do not install roles. */
export function hostedDeliveryPolicies(account: string, initializationTaskArn: string) {
  if (!/^[0-9]{12}$/.test(account) || !new RegExp(
    '^arn:aws:ecs:us-east-1:' + account + ':task-definition/marathon-photo-dev-initialize:[1-9][0-9]*$',
  ).test(initializationTaskArn)) throw new Error('Exact development initializer revision required');
  const repository = `arn:aws:ecr:us-east-1:${account}:repository/marathon-photo-dev-api`;
  const cluster = `arn:aws:ecs:us-east-1:${account}:cluster/marathon-photo-dev`;
  return {
    ImagePublisher: { Version: '2012-10-17', Statement: [
      { Effect: 'Allow', Action: ['ecr:GetAuthorizationToken'], Resource: '*',
        Condition: { StringEquals: { 'aws:RequestedRegion': 'us-east-1' } } },
      { Effect: 'Allow', Action: ['ecr:BatchCheckLayerAvailability', 'ecr:InitiateLayerUpload',
        'ecr:UploadLayerPart', 'ecr:CompleteLayerUpload', 'ecr:PutImage', 'ecr:DescribeImages'],
        Resource: repository },
    ] },
    InitializationOperator: { Version: '2012-10-17', Statement: [
      { Effect: 'Allow', Action: ['ecs:RunTask'], Resource: initializationTaskArn,
        Condition: { ArnEquals: { 'ecs:cluster': cluster } } },
      { Effect: 'Allow', Action: ['ecs:DescribeTasks'], Resource: `arn:aws:ecs:us-east-1:${account}:task/marathon-photo-dev/*` },
      { Effect: 'Allow', Action: ['iam:PassRole'], Resource: ['TaskExecution', 'Initializer'].map(name =>
        `arn:aws:iam::${account}:role/marathon-photo/dev/MarathonPhotoDev-${name}`),
        Condition: { StringEquals: { 'iam:PassedToService': 'ecs-tasks.amazonaws.com' } } },
    ] },
  };
}
