# Run in an Administrator PowerShell. Updates local tooling only; no AWS API calls.
[CmdletBinding()]
param()
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$download = Join-Path $env:TEMP ('marathon-awscli-' + [guid]::NewGuid().ToString('N') + '.msi')
Invoke-WebRequest -Uri 'https://awscli.amazonaws.com/AWSCLIV2.msi' -OutFile $download
$signature = Get-AuthenticodeSignature -LiteralPath $download
if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'O="?(Amazon Web Services, Inc\.|Amazon\.com Services LLC|Amazon\.com, Inc\.)"?(,|$)') {
    throw 'AWS installer signature/publisher verification failed; installer not run'
}
$installer = Start-Process -FilePath msiexec.exe -ArgumentList @('/i', ('"' + $download + '"'), '/qn', '/norestart') -Wait -PassThru -WindowStyle Hidden
if ($installer.ExitCode -notin @(0, 3010)) { throw 'AWS CLI installer failed; inspect Windows installer status' }
$aws = Join-Path $env:ProgramFiles 'Amazon/AWSCLIV2/aws.exe'
if (!(Test-Path -LiteralPath $aws)) { throw 'Installed AWS CLI executable not found' }
& $aws --version
if ($LASTEXITCODE) { throw 'AWS CLI version check failed' }
# Local command-schema check: --generate-cli-skeleton input does not call AWS.
& $aws amplifygen3-api get-app --generate-cli-skeleton input | Out-Null
if ($LASTEXITCODE) { throw 'Installed AWS CLI lacks Gen3; do not deploy' }
Write-Output 'aws_cli_updated_gen3_schema_verified: true'
# Keep the signed installer for local verification; it contains no credentials.
