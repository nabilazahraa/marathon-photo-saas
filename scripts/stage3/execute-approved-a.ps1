# Approved Stage 3 A operations only. Default performs fresh read-only checks.
param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[a-f0-9]{64}$')]
    [string]$ExecutionManifestSha256,
    [switch]$SubmitApprovedOperations
)
$ErrorActionPreference = 'Stop'
Set-Location 'E:\marathon\marathon_photo_fix'
$python = 'E:\marathon\marathon_photo_fix\apps\api\.venv\Scripts\python.exe'
$engine = Join-Path $PSScriptRoot 'execute_approved_a.py'
$engineArgs = @('--manifest-sha256', $ExecutionManifestSha256)
if ($SubmitApprovedOperations) {
    # Existing manual deployment contract requires an attended operator and distinct verifier.
    # Labels are entered locally, never credentials; this does not request new AWS approval.
    $operatorLabel = Read-Host 'Attended operator label'
    $verifierLabel = Read-Host 'Distinct verifier label'
    $engineArgs += @('--submit-approved-operations', '--operator-label', $operatorLabel,
                     '--verifier-label', $verifierLabel)
}
& $python $engine @engineArgs
if ($LASTEXITCODE -ne 0) {
    throw 'Stage3 A stopped; preserve audit/intent files and inspect without retrying submissions'
}
# STOP: no boundary EXECUTE, SQL mutation, task launch, cleanup or processing activation.
