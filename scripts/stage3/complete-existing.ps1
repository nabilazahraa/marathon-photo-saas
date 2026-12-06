param(
    [Parameter(Mandatory=$true)][string]$ManifestSha256,
    [switch]$ApproveRestoreVerification,
    [string]$RestoreApprovalReference = '',
    [switch]$ApproveBoundaryExecution,
    [string]$BoundaryApprovalReference = ''
)
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..\..')
$python = Join-Path (Get-Location) 'apps\api\.venv\Scripts\python.exe'
$arguments = @('scripts\stage3\complete_existing.py', '--manifest-sha256', $ManifestSha256)
if ($ApproveRestoreVerification) { $arguments += @('--approve-restore-verification', '--restore-approval-reference', $RestoreApprovalReference) }
if ($ApproveBoundaryExecution) { $arguments += @('--approve-boundary-execution', '--boundary-approval-reference', $BoundaryApprovalReference) }
if ($ApproveRestoreVerification -or $ApproveBoundaryExecution) {
    $operatorLabel = Read-Host 'Attended operator label (e.g. Shaheer.Tariq)'
    $verifierLabel = Read-Host 'Distinct verifier label (e.g. Nabila.Zahra)'
    $arguments += @('--operator-label', $operatorLabel, '--verifier-label', $verifierLabel)
}
& $python @arguments
if ($LASTEXITCODE -ne 0) { throw 'Stage 3 stopped; inspect retained evidence before retrying.' }
