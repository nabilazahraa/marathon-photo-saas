export type HostingStage = 'stage1' | 'stage2';
export const LOCAL_DASHBOARD_ORIGIN = 'http://localhost:3000';

export function gen3Origin(value: string): string {
  if (!/^https:\/\/[a-z0-9][a-z0-9-]{0,62}\.amplify\.app$/.test(value)) throw new Error('Exact generated Gen3 origin required');
  return value;
}

/** An HTTP loopback exception exists only for the single approved Stage1 origin. */
export function runtimeOrigin(value: string, stage: HostingStage = 'stage2'): string {
  if (stage === 'stage1') {
    if (value !== LOCAL_DASHBOARD_ORIGIN) throw new Error('Stage1 requires the approved localhost origin');
    return value;
  }
  const url = new URL(value);
  if (url.protocol !== 'https:' || url.username || url.password || url.origin !== value
    || !/^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$/.test(url.hostname)
    || url.hostname.includes('..') || !url.hostname.includes('.')) {
    throw new Error('An exact HTTPS dashboard origin is required');
  }
  return url.origin;
}

export function runtimeOriginInputs(value: string, stage: HostingStage = 'stage2') {
  const origin = runtimeOrigin(value, stage);
  return {
    StorageParameters: [{ ParameterKey: 'UploadOrigin', ParameterValue: origin }],
    HostedParameters: [{ ParameterKey: 'DashboardOrigin', ParameterValue: origin }],
    CorsConfiguration: { CORSRules: [{
      ID: 'BrowserPartUploads', AllowedOrigins: [origin], AllowedMethods: ['PUT'],
      AllowedHeaders: ['x-amz-checksum-sha256'], ExposeHeaders: ['ETag'], MaxAgeSeconds: 600,
    }] },
  };
}
