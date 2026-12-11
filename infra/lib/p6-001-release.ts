/**
 * P6-001 combined release (9 December 2026): the live configuration of the hosted
 * development stack, as recorded by infra/operations/p6-001/release/*.release.template.json.
 * Stacks given `liveRelease: true` synthesize those templates (CDK metadata aside);
 * test/p6-001-release.test.ts holds them to it. Values here are fixed identifiers of
 * existing resources, never addresses or credentials: the sender and the sandbox recipient
 * are NoEcho deployment parameters.
 */
import { Fn } from 'aws-cdk-lib';

export const LIVE_ACCOUNT = '089296488629';
export const PARTICIPANT_WEB_ORIGIN = 'https://marathon-photo-dev-web.amplify.app';
/**
 * Holding and rollback revision while Phase4ActivateApi=false. P5-007 moves it from revision 4
 * (before the P6-001 release) to revision 5, the P6-001 release revision the service runs
 * before the P5-007 deployment (infra/operations/p5-007/download_templates.py).
 */
export const PREVIOUS_API_TASK_ARN = `arn:aws:ecs:us-east-1:${LIVE_ACCOUNT}:task-definition/marathon-photo-dev-api:5`;
export const PREVIOUS_API_TASK_PATTERN = `^arn:aws:ecs:us-east-1:${LIVE_ACCOUNT}:task-definition/marathon-photo-dev-api:[0-9]{1,6}$`;
/**
 * P5-007: role the API assumes to sign entitled original downloads. It lives in the
 * SecurityFoundation stack (deployed by the operator, outside the CDK execution role's reach)
 * and apps/api accepts only this exact name and path.
 */
export const DOWNLOAD_ROLE_NAME = 'marathon-photo/dev/MarathonPhotoDev-Download';
/** P4-006 SES settings secret (sender, configuration set, participant proxy secret). */
export const SES_SETTINGS_SECRET_ARN = `arn:aws:secretsmanager:us-east-1:${LIVE_ACCOUNT}:secret:marathon-photo/dev/ses-settings-BseFEb`;
export const SES_SETTINGS_KEY_ARN = `arn:aws:kms:us-east-1:${LIVE_ACCOUNT}:key/41383b40-e313-4657-8bce-8c9aa981def5`;
export const SES_SETTINGS_KEYS = ['MARATHON_EMAIL_SENDER_ADDRESS', 'MARATHON_SES_CONFIGURATION_SET', 'MARATHON_PARTICIPANT_PROXY_SECRET'];
export const LOGIN_CONFIGURATION_SET = 'marathon-photo-dev-login';
/** Worker activation set in Phase 3 and kept by the release: queue link on, at most 8 at once. */
export const WORKER_MAX_CONCURRENCY = 8;
export const CDK_ASSETS_BUCKET = Fn.sub('cdk-hnb659fds-assets-${AWS::AccountId}-us-east-1');

export const SENDER_ADDRESS_PARAMETER = {
  type: 'String', noEcho: true, minLength: 3, maxLength: 254,
  allowedPattern: "[^@\\s<>\"',;]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}",
  description: 'Plain verified sender, provided privately at deployment; never context, command line, source or evidence.',
};
export const SANDBOX_RECIPIENT_PARAMETER = {
  type: 'String', noEcho: true, default: '', maxLength: 254,
  allowedPattern: "^$|^[^@\\s<>\"',;*?${}]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}$",
  description: 'Development SES sandbox only: one verified recipient identity the API may send login codes to. Empty means none. Supplied at deployment; never committed.',
};

/** Raw intrinsic, kept unmerged exactly as the release template writes it. */
export function sesArn(kind: 'identity' | 'configuration-set', name: unknown): unknown {
  return { 'Fn::Join': ['', ['arn:', { Ref: 'AWS::Partition' }, ':ses:us-east-1:', { Ref: 'AWS::AccountId' }, `:${kind}/`, name]] };
}
