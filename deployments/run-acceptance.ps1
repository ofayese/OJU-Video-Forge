#requires -Version 5.1
<#
.SYNOPSIS
  Runs the Project Deliverables acceptance with a credential-safe login.

.DESCRIPTION
  Prompts for the password with Windows' hidden input (Read-Host -AsSecureString),
  converts it to plain text only inside this process's memory, and writes it to the
  child Python process's STDIN.

  The password therefore never appears in:
    - shell history           (it is never typed at a prompt that records history)
    - process arguments       (only "--password-stdin" is on the command line)
    - the child environment   (not passed via an env var)
    - logs or reports         (the accept script never prints it)

  The password is not requested, captured, stored, or echoed by the agent.

.PARAMETER BaseUrl
  Application base URL, e.g. http://127.0.0.1:5173

.PARAMETER Username
  Application account username. Default: ojutest. This is never derived from
  $env:USERNAME; the Windows account and the OJU application account are
  different identities.

.PARAMETER Project
  Project identifier (UUID) or project name (e.g. counsel-desk, testproject-1)
  to accept against. The script resolves it from the authenticated account's
  visible projects and refuses projects the account cannot see.

.PARAMETER ExpectedSha256
  Optional expected artifact SHA-256. When supplied (Target A), the approved
  narrated video is selected by that registered hash. When omitted (Target B),
  the approved video is discovered from the project listing and no hash is
  invented.

.PARAMETER OutDir
  Output directory for acceptance artifacts and results.

.EXAMPLE
  .\deployments\run-acceptance.ps1 -Username ojutest -Project counsel-desk `
    -ExpectedSha256 7527f2c64fda1cd368845198047db3d399be3e3586539d13cb7da82bedc27d90

.EXAMPLE
  .\deployments\run-acceptance.ps1 -Username ojutest -Project testproject-1
#>
param(
    [string]$BaseUrl = 'http://127.0.0.1:5173',
    [string]$Username = 'ojutest',
    [string]$Project = 'counsel-desk',
    [string]$ExpectedSha256 = '',
    [string]$OutDir = ''
)

$ErrorActionPreference = 'Stop'

if (-not $PSBoundParameters.ContainsKey('OutDir') -or [string]::IsNullOrWhiteSpace($OutDir)) {
    $OutDir = Join-Path -Path $PSScriptRoot -ChildPath 'evidence-20261129'
}
$script = Join-Path -Path $PSScriptRoot -ChildPath 'accept-deliverables.py'
$json = Join-Path $OutDir 'acceptance-result.json'

if (-not (Test-Path $OutDir)) { New-Item -ItemType Directory -Force -Path $OutDir | Out-Null }

$bindArgs = @(
    '--base-url', $BaseUrl,
    '--username', $Username,
    '--project', $Project,
    '--password-stdin',
    '--out-dir', $OutDir,
    '--json-out', $json
)
if (-not [string]::IsNullOrWhiteSpace($ExpectedSha256)) {
    $bindArgs += @('--expected-sha256', $ExpectedSha256)
}

Write-Host ''
Write-Host 'Project Deliverables acceptance - local sign-in' -ForegroundColor Cyan
Write-Host "  base url  : $BaseUrl"
Write-Host "  user      : $Username"
Write-Host "  project   : $Project"
Write-Host '  password  : typed into a hidden prompt; never recorded'
Write-Host ''

$secure = Read-Host -Prompt "Password for $Username" -AsSecureString
$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
$plain = $null
try {
    $plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
}
finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
}

try {
    # Pass the secret on the child's stdin pipe, never on its command line.
    $plain | & python $script @bindArgs
    $code = $LASTEXITCODE
}
finally {
    $plain = $null
    $secure = $null
    [GC]::Collect()
}

Write-Host ''
if ($code -eq 0) { Write-Host "ACCEPTANCE CHECKS PASSED - results: $json" -ForegroundColor Green }
elseif ($code -eq 2) { Write-Host "ACCEPTANCE CHECKS REPORTED FAILURES - results: $json" -ForegroundColor Red }
else { Write-Host "ACCEPTANCE DID NOT COMPLETE (exit $code) - results: $json" -ForegroundColor Yellow }
exit $code

