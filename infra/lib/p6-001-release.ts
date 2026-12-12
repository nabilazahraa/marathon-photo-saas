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
 * P6-010: the product's public web address (owner decision, 13 December 2026). The API task's
 * MARATHON_ALLOWED_ORIGIN is this exact value: the web server sends it as Origin and the API
 * builds payment return links from it. ParticipantWebOrigin stays a parameter, pinned to the
 * generated Gen3 address, so the pipeline's parameter set is unchanged; it is no longer read.
 */
export const PUBLIC_WEB_ORIGIN = 'https://fotosho.co';
/**
 * Task definition the service keeps while Phase4ActivateApi=false. P5-007 allowed only revision 5;
 * P6-002 part 2 allows any API revision, because the pipeline's dormant step sets it to the
 * revision the service runs (infra/operations/p6-002/pipeline_templates.py).
 */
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

/**
 * P6-009 staff invitations (owner decision, nabilazahraa, 12 December 2026): the API may look
 * up and create invited staff in the dashboard's Cognito pool, and Cognito emails the invitee
 * a temporary password from its own sender (not SES). The API never sends these messages.
 */
export const STAFF_USER_POOL_ID = 'us-east-1_EDbCcjuDb';
export const STAFF_PROVISIONING_ACTIONS = ['cognito-idp:AdminGetUser', 'cognito-idp:AdminCreateUser'];
export const STAFF_PROVISIONING_ENVIRONMENT: [string, string][] = [
  ['MARATHON_STAFF_PROVISIONING', 'cognito'], ['MARATHON_STAFF_INVITE_EMAIL', 'cognito'],
];
