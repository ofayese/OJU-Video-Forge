<#
.SYNOPSIS
    Initialize OJU Video Forge model storage on a new host.

.DESCRIPTION
    New-host bootstrap for the llama.cpp GGUF model environment. Delegates all
    provisioning to Provision-LlamaCppModels.ps1 rather than reimplementing the
    integrity rules.

    Deliberately does NOT start inference services. A successful run means the model
    storage is ready for a separate, explicitly authorized runtime qualification.

.PARAMETER SourceDirectory
    Optional directory holding already-verified GGUF shards (offline import path).
    When omitted the bootstrap only verifies/reports; it never downloads unless
    -AllowDownload is supplied.

.PARAMETER AllowDownload
    Explicitly permit acquiring artifacts from the pinned upstream revision.

.EXAMPLE
    # Fresh host, transfer bundle mounted at D:\transfer
    .\Initialize-OjuForgeModelStorage.ps1 -SourceDirectory 'D:\transfer\qwen2.5-7B-Instruct-GGUF'

.EXAMPLE
    # Verify an existing installation, change nothing
    .\Initialize-OjuForgeModelStorage.ps1 -VerifyOnly
#>
[CmdletBinding()]
param(
    [string]$ManifestPath = (Join-Path $PSScriptRoot '..\config\models\llama-cpp-models.yaml'),
    [string]$ModelId,
    [string]$SourceDirectory,
    [string]$DockerVolume = 'oju-llama-cpp-models',
    [switch]$AllowDownload,
    [switch]$VerifyOnly,
    [switch]$DryRun,
    [string]$ReportPath = 'oju-model-readiness.json',
    [int]$MinimumFreeGiB = 8
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$startedAt = Get-Date
$checks = [ordered]@{}
$status = 'unknown'

function Write-Check([string]$Name, [bool]$Ok, [string]$Detail = '') {
    $checks[$Name] = [ordered]@{ ok = $Ok; detail = $Detail }
    $color = if ($Ok) { 'Green' } else { 'Red' }
    $label = if ($Ok) { 'PASS' } else { 'FAIL' }
    Write-Host ("[{0}] {1}{2}" -f $label, $Name, $(if ($Detail) { " ($Detail)" } else { '' })) -ForegroundColor $color
}

function Get-FreeGiB([string]$Path) {
    $full = [System.IO.Path]::GetFullPath($Path)
    while (-not (Test-Path -LiteralPath $full)) {
        $parent = Split-Path -Parent $full
        if (-not $parent) { break }
        $full = $parent
    }
    $drive = [System.IO.DriveInfo]::new([System.IO.Path]::GetPathRoot($full))
    return [math]::Round($drive.AvailableFreeSpace / 1GB, 2)
}

Write-Host ''
Write-Host 'OJU Video Forge - model storage bootstrap' -ForegroundColor Cyan
Write-Host "manifest : $ManifestPath"
Write-Host "volume   : $DockerVolume"
Write-Host ''

$exitCode = 0

try {
    # 1. Docker connectivity
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        Write-Check 'docker_cli' $false 'docker not on PATH'
        throw 'Docker CLI not found. Install Docker Desktop or Docker Engine.'
    }
    $serverVersion = (& docker info --format '{{.ServerVersion}}' 2>$null | Out-String).Trim()
    Write-Check 'docker_engine' ($LASTEXITCODE -eq 0 -and $serverVersion) $serverVersion
    if ($LASTEXITCODE -ne 0) { throw 'Docker engine unreachable.' }

    # 2. Engine mode / platform / architecture
    $osType = (& docker info --format '{{.OSType}}' | Out-String).Trim()
    Write-Check 'linux_containers' ($osType -eq 'linux') $osType
    if ($osType -ne 'linux') { throw "This workflow requires the Linux container backend (found '$osType')." }

    $arch = (& docker info --format '{{.Architecture}}' | Out-String).Trim()
    $archOk = $arch -in @('x86_64', 'amd64', 'aarch64', 'arm64')
    Write-Check 'architecture' $archOk $arch
    if (-not $archOk) { throw "Unsupported architecture '$arch'." }

    # 3. Storage space
    $freeGiB = Get-FreeGiB ([System.IO.Path]::GetTempPath())
    Write-Check 'free_space' ($freeGiB -ge $MinimumFreeGiB) "$freeGiB GiB free (need $MinimumFreeGiB)"
    if ($freeGiB -lt $MinimumFreeGiB) { throw 'Insufficient free space for provisioning.' }

    # 4. Manifest validity
    $py = if ($env:OJU_PYTHON) { $env:OJU_PYTHON } else { 'python' }
    $engine = Join-Path $PSScriptRoot 'model_provisioning.py'
    $manifestProbe = @($engine, '--manifest', $ManifestPath, '--mode', 'validate')
    if ($ModelId) { $manifestProbe += @('--model-id', $ModelId) }
    & $py @manifestProbe | Out-Null
    $manifestOk = ($LASTEXITCODE -eq 0)
    Write-Check 'manifest_valid' $manifestOk
    if (-not $manifestOk) { throw 'Model manifest failed validation.' }

    # 5. Volume resolution / creation
    $existing = (& docker volume ls --format '{{.Name}}' | Where-Object { $_ -eq $DockerVolume })
    if ($existing) {
        Write-Check 'volume_present' $true $DockerVolume
    }
    elseif ($VerifyOnly) {
        Write-Check 'volume_present' $false "$DockerVolume missing"
        throw 'Volume is missing and -VerifyOnly forbids creating it.'
    }
    elseif ($DryRun) {
        Write-Check 'volume_present' $true "would create $DockerVolume"
    }
    else {
        & docker volume create $DockerVolume | Out-Null
        Write-Check 'volume_present' ($LASTEXITCODE -eq 0) "created $DockerVolume"
    }

    # 6/8/9. Import + verify via the provisioning script (single implementation)
    $provision = Join-Path $PSScriptRoot 'Provision-LlamaCppModels.ps1'
    # Use a hashtable so named parameters bind by name. Passing an array spreads the
    # values positionally, which makes -Mode consume the next token as its value.
    $provisionArgs = @{
        DockerVolume = $DockerVolume
        ManifestPath = $ManifestPath
        CheckGguf    = $true
    }
    if ($ModelId) { $provisionArgs['ModelId'] = $ModelId }
    if ($DryRun) { $provisionArgs['DryRun'] = $true }

    if ($VerifyOnly) {
        $provisionArgs['Mode'] = 'Verify'
    }
    elseif ($SourceDirectory) {
        $provisionArgs['Mode'] = 'Import'
        $provisionArgs['SourceDirectory'] = $SourceDirectory
    }
    elseif ($AllowDownload) {
        Write-Check 'download_supported' $false 'download import is not implemented in this build'
        throw 'Provide -SourceDirectory with verified artifacts (see the provisioning doc for offline transfer).'
    }
    else {
        $provisionArgs['Mode'] = 'Verify'
    }

    & $provision @provisionArgs
    $provisionExit = $LASTEXITCODE
    Write-Check 'provision_verified' ($provisionExit -eq 0) "exit $provisionExit"
    if ($provisionExit -ne 0) { throw "Provisioning verification failed (exit $provisionExit)." }

    # 11. Compose model path matches the manifest entry point
    $composeFile = Join-Path $PSScriptRoot '..\compose.llamacpp.yaml'
    $composeText = Get-Content -LiteralPath $composeFile -Raw
    $entry = 'qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf'
    $composeOk = $composeText -match [regex]::Escape($entry) -and $composeText -match 'oju-llama-cpp-models'
    Write-Check 'compose_model_path' $composeOk $entry
    if (-not $composeOk) { throw 'compose.llamacpp.yaml does not reference the manifest entry point / volume.' }

    $status = if ($DryRun) { 'dry_run' } else { 'ready_for_runtime_authorization' }
}
catch {
    Write-Host ''
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
    $status = 'failed'
    $exitCode = 1
}
finally {
    $report = [ordered]@{
        schema_version    = 1
        operation_id      = [guid]::NewGuid().ToString('N')
        host              = [System.Environment]::MachineName
        platform          = [System.Runtime.InteropServices.RuntimeInformation]::OSDescription
        manifest          = $ManifestPath
        model_id          = $ModelId
        docker_volume     = $DockerVolume
        source_directory  = $SourceDirectory
        started_at        = $startedAt.ToUniversalTime().ToString('o')
        finished_at       = (Get-Date).ToUniversalTime().ToString('o')
        duration_seconds  = [math]::Round(((Get-Date) - $startedAt).TotalSeconds, 1)
        status            = $status
        inference_started = $false
        checks            = $checks
    }
    $report | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $ReportPath -Encoding utf8

    Write-Host ''
    Write-Host "status        : $status"
    Write-Host "readiness     : $ReportPath"
    Write-Host 'inference     : NOT started (requires separate runtime authorization)'
}

exit $exitCode
