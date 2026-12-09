import { App } from 'aws-cdk-lib';
import { HostedRuntimeStack } from '../lib/hosted-runtime-stack';
import { HostedSecurityAmendment } from '../lib/hosted-security';
import { ApplicationStack } from '../lib/application-stack';
import { HostedWebSessionsStack } from '../lib/hosted-web-sessions';
import { PARTICIPANT_WEB_ORIGIN } from '../lib/p6-001-release';
const app = new App();
const stage = app.node.tryGetContext('hostingStage') ?? 'stage1';
const phase = app.node.tryGetContext('gatewayPhase') ?? 'complete';
if (!['stage1', 'stage2'].includes(stage) || !['repository', 'foundation', 'complete'].includes(phase)) throw new Error('Invalid hosted release stage/phase');
new HostedSecurityAmendment(app, { webSessions: stage === 'stage2' });
// P6-001: the default (stage1, complete) synthesizes the live release templates.
const live = stage === 'stage1' && phase === 'complete';
new ApplicationStack(app, 'MarathonPhotoDevApplication', { runtimeIntegration: true, frontendStage: stage, liveRelease: live });
new HostedRuntimeStack(app, 'MarathonPhotoDevHostedRuntime', { frontendStage: stage, gatewayPhase: phase,
  ...(live ? { liveRelease: true, additionalDashboardOrigin: PARTICIPANT_WEB_ORIGIN } : {}) });
if (stage === 'stage2') new HostedWebSessionsStack(app);
