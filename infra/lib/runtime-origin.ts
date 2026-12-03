/** One exact origin must configure Amplify, API origin checks and original-bucket CORS. */
export function runtimeOrigin(value: string): string {
  const url = new URL(value);
  if (url.protocol !== 'https:' || url.username || url.password || url.origin !== value
    || !/^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$/.test(url.hostname)
    || url.hostname.includes('..') || !url.hostname.includes('.')) {
    throw new Error('An exact HTTPS dashboard origin is required');
  }
  return url.origin;
}

export function runtimeOriginInputs(value: string) {
  const origin = runtimeOrigin(value);
  return {
    StorageParameters: [{ ParameterKey: 'UploadOrigin', ParameterValue: origin }],
    HostedParameters: [{ ParameterKey: 'DashboardOrigin', ParameterValue: origin }],
    CorsConfiguration: { CORSRules: [{
      ID: 'BrowserPartUploads', AllowedOrigins: [origin], AllowedMethods: ['PUT'],
      AllowedHeaders: ['x-amz-checksum-sha256'], ExposeHeaders: ['ETag'], MaxAgeSeconds: 600,
    }] },
  };
}
