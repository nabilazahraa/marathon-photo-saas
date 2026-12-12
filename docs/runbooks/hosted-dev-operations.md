# Hosted development stack: operations

How to check, change and roll back the hosted development stack (account 089296488629,
us-east-1). Every change needs a recorded `production_aws` decision for that change (AGENTS.md).
This runbook shows how to do a change, not whether you may.

## Access

- Operate as your own IAM identity through the `marathon-dev` profile (`aws login`). Never use
  another person's credentials.
- `aws login` credentials last 15 minutes and the CLI renews them at about 300 s left.
- On the original operator machine the CLI sometimes stalls with no output. Always pass short
  timeouts so a stall turns into an error:

```bash
export AWS_PROFILE=marathon-dev AWS_REGION=us-east-1
T="--cli-connect-timeout 5 --cli-read-timeout 20"
```

- **Amplify Gen3** (`aws amplifygen3-api`) hangs where IPv6 to `amplifygen3.us-east-1.api.aws`
  is broken. Use the Amplify console, or a signed IPv4 request:

```bash
eval "$(aws configure export-credentials --format env)"   # never echo these
B=https://amplifygen3.us-east-1.api.aws/apps/marathon-photo-dev-web/environments/production
# Credentials go to curl on stdin (-K -), not on the command line, so they stay out of `ps`.
printf 'user = "%s:%s"\nheader = "x-amz-security-token: %s"\n' \
  "$AWS_ACCESS_KEY_ID" "$AWS_SECRET_ACCESS_KEY" "$AWS_SESSION_TOKEN" |
  curl -4 -s -K - --aws-sigv4 "aws:amz:us-east-1:amplifygen3" \
  "$B/aliases"                       # or "$B/deployments/<id>"
```

## Health

```bash
API=https://api.fotosho.co   # P6-012; the execute-api address of the same stage also answers
WEB=https://fotosho.co
for u in $API/health/live $API/health/ready $WEB/; do
  curl -s -o /dev/null -w "%{http_code} $u\n" --max-time 20 "$u"; done
```

All three must print 200. A single cold-start timeout is normal; repeat once before acting.

## Components and their switches

| Component | Where | Read back |
| --- | --- | --- |
| API | ECS service `marathon-photo-dev-api` in cluster `marathon-photo-dev`; stack `MarathonPhotoDevHostedRuntime` parameter `Phase4ActivateApi` | `aws ecs describe-services $T --cluster marathon-photo-dev --services marathon-photo-dev-api --query 'services[0].[taskDefinition,deployments[0].rolloutState]'` |
| Web | Amplify Gen3 app `marathon-photo-dev-web`, environment and alias `production` | alias routing shows exactly one deployment at weight 100 |
| Participant forwarding | stack `MarathonPhotoDevHostedWebSessions` parameter `ParticipantForwardedHops` (currently 1) | `describe-stacks` parameters |
| Login email | stack `MarathonPhotoDevSes` parameter `SendingEnabled`; configuration set `marathon-photo-dev-login` | `aws sesv2 get-configuration-set $T --configuration-set-name marathon-photo-dev-login --query SendingOptions.SendingEnabled` |
| SES account | sandbox or production access | `aws sesv2 get-account $T --query ProductionAccessEnabled` |
| Downloads | role `MarathonPhotoDev-Download` (SecurityFoundation); API variable `MARATHON_DOWNLOAD_ROLE_ARN` (HostedRuntime). Off: `Phase4ActivateApi=false` returns the service to the revision without it ([P5-007 runbook](p5-007-download-role.md)) | `aws iam get-role $T --role-name MarathonPhotoDev-Download --query Role.Arn` |

The sender address lives in the `marathon-photo/dev/ses-settings` secret. Read it into a variable
and never print it.

## Changing a stack parameter

Use a change set, review it, then execute it. The stacks have execution roles; reuse the stack's
current `RoleARN` and current template unless the decision covers a new template.

```bash
S=MarathonPhotoDevSes
ROLE=$(aws cloudformation describe-stacks $T --stack-name $S --query 'Stacks[0].RoleARN' --output text)
aws cloudformation create-change-set $T --stack-name $S --change-set-name <name> \
  --change-set-type UPDATE --use-previous-template --role-arn "$ROLE" --capabilities CAPABILITY_NAMED_IAM \
  --parameters ParameterKey=SendingEnabled,ParameterValue=false \
    ParameterKey=ConfigurationSetName,UsePreviousValue=true ...   # every other parameter, see below
aws cloudformation describe-change-set $T --stack-name $S --change-set-name <name> \
  --query 'Changes[].ResourceChange.[Action,LogicalResourceId,Replacement]'
aws cloudformation execute-change-set $T --stack-name $S --change-set-name <name>
aws cloudformation wait stack-update-complete $T --stack-name $S
```

List every template parameter: the one you change with `ParameterValue`, all others with
`UsePreviousValue=true`. A missing parameter fails the change set or falls back to its default.
Get the list with
`aws cloudformation describe-stacks $T --stack-name $S --query 'Stacks[0].Parameters[].ParameterKey'`.

Execute only if the listed changes are exactly what the decision covers. Afterwards read the
component back and run the health check.

## Web deployment

1. Confirm the new deployment is SUCCEEDED and its source is a prebuilt artifact.
2. Route the `production` alias 100% to it, all at once.
3. Read back the alias (one route at weight 100), then run health.

Rollback: route the alias back to the previous deployment ID (write it down before you change it).

## Rollback order (whole release)

1. Ses stack `SendingEnabled=false`; read back `false`.
2. HostedRuntime stack `Phase4ActivateApi=false`; the API service returns to the rollback task
   definition.
3. Amplify `production` alias to the previous deployment.
4. Restore the sender identity's previous configuration set and feedback forwarding.
5. Health.

Database migrations are forward-only; a rollback does not reverse them.

## Records

Record every change with its decision reference, time, command or console action and read-back
result in the task's record (`tasks/P<n>-NNN.yaml`) or its PR. Never record codes, cookies,
credentials, secret values, the sender address or participant data.
