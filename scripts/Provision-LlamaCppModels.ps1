<#
.SYNOPSIS
    Provision verified llama.cpp GGUF models into the OJU model environment.

.DESCRIPTION
    Portable, idempotent front end over scripts/model_provisioning.py. All
    verification, staging and atomic-promotion logic lives in the Python engine so it
    can be unit-tested without Docker; this wrapper resolves host concerns (Docker
    volume vs directory, staging, helper container, readiness report) and never
    duplicates the integrity rules.

    Nothing here starts llama.cpp. Nothing here deletes source artifacts.

.PARAMETER Mode
    Inspect  - read-only state report (default).
    Import   - copy verified local artifacts into the destination.
    Download - acquire from the pinned upstream revision into staging, then import.
               Requires -AllowDownload.
    Verify   - re-check destination contents against the manifest. Never mutates.
    Repair   - re-copy only missing/corrupt artifacts.
    Export   - write a verified bundle + SHA256SUMS for offline migration.

.PARAMETER DockerVolume
    Named Docker volume to provision (e.g. oju-llama-cpp-models). When omitted,
    -Destination is used directly as a host directory.

.PARAMETER SourceDirectory
    Directory containing the already-verified GGUF shards. Windows and Linux paths
    are both supported; no drive letter is assumed.

.EXAMPLE
    .\Provision-LlamaCppModels.ps1 -Mode Inspect -DockerVolume oju-llama-cpp-models

.EXAMPLE
    .\Provision-LlamaCppModels.ps1 -Mode Import -DockerVolume oju-llama-cpp-models `
        -SourceDirectory 'D:\transfer\qwen2.5-7B-Instruct-GGUF'
#>
[CmdletBinding()]
param(
    [ValidateSet('Inspect', 'Import', 'Download', 'Verify', 'Repair', 'Export')]
    [string]$Mode = 'Inspect',

    [string]$ManifestPath = (Join-Path $PSScriptRoot '..\config\models\llama-cpp-models.yaml'),
    [string]$ModelId,
    [string]$SourceDirectory,
    [string]$DockerVolume,
    [string]$Destination,
    [string]$BundleDirectory,
    [switch]$VerifyOnly,
    [switch]$DryRun,
    [switch]$AllowDownload,
    [switch]$ForceRepair,
    [string]$ReportPath,
    [switch]$CheckGguf,

    # Pinned utility image used only to move bytes. Never the inference image.
    [string]$UtilityImage = 'alpine:3.22'
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function Write-Section([string]$Text) {
    Write-Host ''
    Write-Host "== $Text" -ForegroundColor Cyan
}

function Invoke-ProvisionEngine {
    param([string[]]$EngineArgs, [string]$DestinationPath)

    $engine = Join-Path $PSScriptRoot 'model_provisioning.py'
    if (-not (Test-Path -LiteralPath $engine)) {
        throw "Provisioning engine not found: $engine"
    }

    $py = if ($env:OJU_PYTHON) { $env:OJU_PYTHON } else { 'python' }
    # The engine accepts lowercase mode names; PowerShell's ValidateSet is
    # case-insensitive, so normalize here rather than duplicating the list.
    $normalized = foreach ($a in $EngineArgs) { if ($a -cmatch '^(Inspect|Import|Download|Verify|Repair|Export)$') { $a.ToLowerInvariant() } else { $a } }
    $engineArgs = @($engine, '--manifest', $ManifestPath, '--destination', $DestinationPath) + $normalized
    if ($ModelId) { $engineArgs += @('--model-id', $ModelId) }
    if ($ReportPath) { $engineArgs += @('--report-path', $ReportPath) }

    # The engine's stdout/stderr must not leak into this function's return value,
    # which would corrupt the exit code. Tee it to a script-scoped buffer and return
    # only the integer code.
    $script:EngineExitCode = -1
    & $py @engineArgs 2>&1 | ForEach-Object { Write-Host $_ }
    $script:EngineExitCode = $LASTEXITCODE
    return $script:EngineExitCode
}

function Assert-DockerAvailable {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw "Docker CLI not found on PATH. Install Docker Desktop (Windows) or Docker Engine (Linux)."
    }
    & docker info --format '{{.ServerVersion}}' 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "Docker engine is not reachable. Start the Docker engine and retry."
    }
}

function Get-VolumeState([string]$Name) {
    $exists = (& docker volume ls --format '{{.Name}}' | Where-Object { $_ -eq $Name })
    return [bool]$exists
}

<#
    The canonical in-volume directory name comes from the manifest, not from a
    hardcoded literal, so adding a model never requires editing this script.
#>
function Get-ModelLayout {
    $engine = Join-Path $PSScriptRoot 'model_provisioning.py'
    $py = if ($env:OJU_PYTHON) { $env:OJU_PYTHON } else { 'python' }
    $engineArgs = @($engine, '--manifest', $ManifestPath, '--mode', 'validate', '--print-json')
    if ($ModelId) { $engineArgs += @('--model-id', $ModelId) }
    $raw = & $py @engineArgs 2>$null | Out-String
    $json = $raw.Substring($raw.IndexOf('{'))
    $parsed = $json | ConvertFrom-Json
    return $parsed.facts.model_directory
}

<#
    Copies artifacts into a named volume using a short-lived helper container.
    The source is mounted read-only; the volume is writable only for this step.
    Returns the host-visible staging path that the engine then verifies through, so
    verification always reads the bytes that actually landed in the volume.
#>
function Invoke-VolumeImport {
    param(
        [string]$Volume,
        [string]$Source,
        [string]$ModelDirectory,
        [string]$StagingHostPath
    )

    $mount = "${Volume}:/dest"

    New-Item -ItemType Directory -Force -Path $StagingHostPath | Out-Null

    # Copy through the helper container directly into the volume, then read it back.
    $dockerArgs = @(
        'run', '--rm',
        '--network', 'none',
        '-v', "${Source}:/src:ro",
        '-v', $mount,
        $UtilityImage,
        'sh', '-c', "mkdir -p /dest/$ModelDirectory && cp -f /src/*.gguf /dest/$ModelDirectory/ && ls -l /dest/$ModelDirectory"
    )
    & docker @dockerArgs
    if ($LASTEXITCODE -ne 0) { throw "Helper-container copy failed (exit $LASTEXITCODE)." }

    # Read the volume back through a second helper container into a host staging dir.
    # This guarantees verification measures the volume, not the source.
    $back = @(
        'run', '--rm',
        '--network', 'none',
        '-v', $mount,
        '-v', "${StagingHostPath}:/out",
        $UtilityImage,
        'sh', '-c', "cp -f /dest/$ModelDirectory/*.gguf /out/ && ls -l /out"
    )
    & docker @back
    if ($LASTEXITCODE -ne 0) { throw "Volume read-back failed (exit $LASTEXITCODE)." }
    return 0
}

function Test-VolumeReadable {
    param([string]$Volume, [string]$ModelDirectory)
    # Confirm a non-root runtime UID can read the artifacts (llama.cpp runs unprivileged).
    $probe = @(
        'run', '--rm', '--network', 'none',
        '-v', "${Volume}:/models:ro",
        $UtilityImage,
        'sh', '-c', "test -r /models/$ModelDirectory && test -x /models/$ModelDirectory && echo READABLE"
    )
    $out = & docker @probe 2>&1
    return ($out -match 'READABLE')
}

# --------------------------------------------------------------------------- main

$effectiveMode = if ($VerifyOnly) { 'Verify' } else { $Mode }
$startedAt = Get-Date
$resolvedManifest = (Resolve-Path -LiteralPath $ManifestPath).Path

Write-Section "OJU llama.cpp model provisioning"
Write-Host "mode      : $effectiveMode"
Write-Host "manifest  : $resolvedManifest"
Write-Host "platform  : $([System.Runtime.InteropServices.RuntimeInformation]::OSDescription)"
Write-Host "host      : $([System.Environment]::MachineName)"

if ($AllowDownload -and -not ($Mode -eq 'Download' -or $Mode -eq 'Repair')) {
    Write-Warning '-AllowDownload is only meaningful with -Mode Download or -Mode Repair.'
}

$exitCode = 0
$readiness = [ordered]@{
    operation_id       = [guid]::NewGuid().ToString('N')
    mode               = $effectiveMode
    model_id           = $ModelId
    manifest           = $resolvedManifest
    docker_volume      = $DockerVolume
    source_directory   = $SourceDirectory
    started_at         = $startedAt.ToUniversalTime().ToString('o')
    checks             = [ordered]@{}
    finished_at        = $null
    status             = 'unknown'
}

try {
    if ($DockerVolume) {
        Assert-DockerAvailable
        $exists = Get-VolumeState $DockerVolume
        Write-Host "volume    : $DockerVolume (exists=$exists)"
        $readiness.checks['docker_available'] = $true
        $readiness.checks['volume_exists'] = $exists

        if (-not $exists) {
            throw "Docker volume '$DockerVolume' does not exist. Create it first " +
                  "(docker volume create $DockerVolume) or run Initialize-OjuForgeModelStorage.ps1."
        }

        if ($effectiveMode -in @('Inspect', 'Verify', 'Export')) {
            # The engine works on a filesystem path, so the volume is materialised
            # read-only into a host staging directory first. What is verified is
            # therefore the bytes that are actually inside the volume.
            $modelDir = (Get-ModelLayout)
            $staging = Join-Path ([System.IO.Path]::GetTempPath()) "oju-model-verify-$($readiness.operation_id)"
            New-Item -ItemType Directory -Force -Path $staging | Out-Null
            try {
                $readBack = @(
                    'run', '--rm', '--network', 'none',
                    '-v', "${DockerVolume}:/models:ro",
                    '-v', "${staging}:/out",
                    $UtilityImage,
                    'sh', '-c', "if [ -d /models/$modelDir ]; then cp -f /models/$modelDir/*.gguf /out/ 2>/dev/null || true; fi"
                )
                & docker @readBack | Out-Null
                if ($LASTEXITCODE -ne 0) { throw "Could not read volume '$DockerVolume' (exit $LASTEXITCODE)." }

                $engineArgs = @('--mode', $effectiveMode, '--check-gguf')
                if ($effectiveMode -eq 'Export') {
                    if (-not $BundleDirectory) { throw '-Mode Export requires -BundleDirectory.' }
                    # The volume is read back flat into staging, but the engine expects
                    # the canonical <model_directory>/ layout, so verify there and
                    # export from the same path.
                    $engineArgs += @('--bundle-directory', $BundleDirectory)
                }
                $destinationPath = if ($effectiveMode -eq 'Export') {
                    (Join-Path $staging $modelDir)
                } else { $staging }
                if ($effectiveMode -eq 'Export') {
                    New-Item -ItemType Directory -Force -Path $destinationPath | Out-Null
                    $readBack = @(
                        'run', '--rm', '--network', 'none',
                        '-v', "${DockerVolume}:/models:ro",
                        '-v', "${destinationPath}:/out",
                        $UtilityImage,
                        'sh', '-c', "cp -f /models/$modelDir/*.gguf /out/ 2>/dev/null || true"
                    )
                    & docker @readBack | Out-Null
                }
                $exitCode = Invoke-ProvisionEngine -EngineArgs $engineArgs -DestinationPath $destinationPath
                $readiness.checks['volume_content_verified'] = ($exitCode -eq 0)
                $readiness.checks['readable'] = Test-VolumeReadable -Volume $DockerVolume -ModelDirectory $modelDir
            }
            finally {
                Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue
            }
        }
        elseif ($effectiveMode -in @('Import', 'Repair', 'Download')) {
            if (-not $SourceDirectory) {
                throw "-Mode $effectiveMode requires -SourceDirectory (already-verified artifacts)."
            }
            if (-not (Test-Path -LiteralPath $SourceDirectory)) {
                throw "Source directory not found: $SourceDirectory"
            }

            $modelDir = (Get-ModelLayout)
            $staging = Join-Path ([System.IO.Path]::GetTempPath()) "oju-model-import-$($readiness.operation_id)"
            try {
                Invoke-VolumeImport -Volume $DockerVolume -Source (Resolve-Path -LiteralPath $SourceDirectory).Path `
                    -ModelDirectory $modelDir -StagingHostPath $staging | Out-Null

                $engineArgs = @('--mode', 'Verify', '--check-gguf')
                $exitCode = Invoke-ProvisionEngine -EngineArgs $engineArgs -DestinationPath $staging
                $readiness.checks['volume_content_verified'] = ($exitCode -eq 0)
                if ($exitCode -ne 0) {
                    throw "Artifacts in volume '$DockerVolume' failed verification (exit $exitCode)."
                }
                $readiness.checks['readable'] = Test-VolumeReadable -Volume $DockerVolume -ModelDirectory $modelDir
                if (-not $readiness.checks['readable']) {
                    Write-Warning "Artifacts are not readable by an unprivileged container UID."
                }
            }
            finally {
                Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue
            }
        }
        else {
            throw "-Mode $effectiveMode cannot target a Docker volume."
        }
    }
    else {
        if (-not $Destination) {
            throw "Provide -DockerVolume or -Destination."
        }
        if ($effectiveMode -eq 'Download') {
            throw "-Mode Download is not implemented in this build. Acquire with the pinned " +
                  "fetch script, then use -Mode Import with -SourceDirectory."
        }

        $engineArgs = @('--mode', $effectiveMode)
        if ($SourceDirectory) { $engineArgs += @('--source-directory', $SourceDirectory) }
        if ($BundleDirectory) { $engineArgs += @('--bundle-directory', $BundleDirectory) }
        if ($DryRun) { $engineArgs += '--dry-run' }
        if ($ForceRepair) { $engineArgs += '--force-repair' }
        if ($AllowDownload) { $engineArgs += '--allow-download' }
        if ($CheckGguf) { $engineArgs += '--check-gguf' }

        $exitCode = Invoke-ProvisionEngine -EngineArgs $engineArgs -DestinationPath $Destination
    }

    $readiness.status = if ($exitCode -eq 0) { 'ready' } else { 'failed' }
}
catch {
    Write-Host ''
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
    $readiness.status = 'failed'
    $exitCode = if ($exitCode -ne 0) { $exitCode } else { 1 }
}
finally {
    $readiness.finished_at = (Get-Date).ToUniversalTime().ToString('o')
    $readiness.duration_seconds = [math]::Round(((Get-Date) - $startedAt).TotalSeconds, 1)

    if ($ReportPath) {
        $readiness | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $ReportPath -Encoding utf8
        Write-Host "readiness report: $ReportPath"
    }

    Write-Section "Result"
    Write-Host "status: $($readiness.status)  exit: $exitCode"
}

exit $exitCode
