# Compares compose CONFIG HASHES for every service, to prove that only the two
# targeted services would be recreated.
#
# Compose records the hash of a service's resolved configuration in its container
# label `com.docker.compose.config-hash`. A service is recreated only when that
# hash differs. This script renders the DESIRED configuration with the desired
# file list and extracts each service's json path digest, then compares it with
# the value on the running container.
#
# It is advisory: `docker compose up --no-deps api frontend` never touches another
# service even if its hash were to differ. Its purpose is to prove that the
# approved file list does not silently redefine the protected services.

param(
    [string]$RepoRoot = 'C:\Users\akoso\src\OJU-Video-Forge',
    [string]$Overlay = 'C:\Users\akoso\src\OJU-Video-Forge\deployments\compose.deploy-deliverables-e9d3b31.yaml'
)
$ErrorActionPreference = 'Stop'
$envFile = Join-Path $RepoRoot '.env'

function Hash-[string]$text {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try { return -join ($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($text)) | ForEach-Object { $_.ToString('x2') }) }
    finally { $sha.Dispose() }
}

$json = docker compose --env-file $envFile -f (Join-Path $RepoRoot 'compose.yaml') `
    -f (Join-Path $RepoRoot 'compose.gpu.yaml') -f $Overlay config --format json 2>$null
$cfg = ($json | Out-String) | ConvertFrom-Json

Write-Host "service           live config-hash                     desired-render-hash                  same?" -ForegroundColor Cyan
foreach ($p in $cfg.services.PSObject.Properties) {
    $svc = $p.Name
    $container = "oju-video-forge-$svc-1"
    $liveHash = docker inspect $container --format '{{ index .Config.Labels "com.docker.compose.config-hash" }}' 2>$null
    # Canonical form of the rendered service definition.
    $canon = ($p.Value | ConvertTo-Json -Depth 40 -Compress)
    $desired = Hash $canon
    $same = if ($liveHash -and $liveHash -eq $desired) { 'YES' } elseif (-not $liveHash) { 'n/a (not running)' } else { 'differs' }
    '{0,-17} {1} {2} {3}' -f $svc, ($liveHash ?? '(none)'), $desired, $same
}
