import assert from 'node:assert/strict';

type Doc = Record<string, any>;

export const P6058_ALARMS = ['ApiDown', 'ApiErrors', 'ApiSlow', 'WebsiteErrors', 'WebsiteSlow'];
export const P6058_PARAMETERS = ['HostedApiId', 'HostedApiLoadBalancer', 'HostedApiTargetGroup'];

/**
 * Monitoring without exactly the P6-058 additions, for the MS05/MS06 comparisons with the frozen
 * baseline. Everything else must still match it. p6-058-site-alarms.test.ts checks the additions.
 */
export function withoutP6058(monitoring: Doc): Doc {
  const template = structuredClone(monitoring);
  for (const name of P6058_ALARMS) {
    const found = Object.entries(template.Resources as Doc)
      .filter(([, r]) => r.Type === 'AWS::CloudWatch::Alarm' && r.Properties.AlarmName === `marathon-photo-dev-${name}`);
    assert.equal(found.length, 1, name);
    delete template.Resources[found[0]![0]];
  }
  for (const name of P6058_PARAMETERS) {
    assert.ok(template.Parameters[name], name);
    delete template.Parameters[name];
  }
  return template;
}
