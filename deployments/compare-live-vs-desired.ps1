# Compares the rendered desired config against the LIVE api/frontend container
# configuration and prints every difference. Read-only; no secrets are printed.
param(
    [string]$RepoRoot = 'C:\Users\akoso\src\OJU-Video-Forge',
    [string]$Overlay = 'C:\Users\akoso\src\OJU-Video-Forge\deployments\compose.deploy-deliverables-e9d3b31.yaml'
)

$ErrorActionPreference = 'Stop'
$envFile = Join-Path $RepoRoot '.env'
$json = docker compose --env-file $envFile -f (Join-Path $RepoRoot 'compose.yaml') `
    -f (Join-Path $RepoRoot 'compose.gpu.yaml') -f $Overlay config --format json 2>$null
if ($LASTEXITCODE -ne 0) { throw 'compose render failed' }
$cfg = ($json | Out-String) | ConvertFrom-Json

$SECRET_NAMES = @('DB_PASSWORD', 'DATABASE_URL', 'DELIVERY_TICKET_KEY', 'FORGE_OPENWEBUI_TOKEN', 'FORGE_CHATGPT_TOKEN')
function Redact($name, $value) {
    if ($SECRET_NAMES -contains $name) { return '<redacted len=' + ([string]$value).Length + '>' }
    return $value
}

foreach ($svc in @('api', 'frontend')) {
    $name = "oju-video-forge-$svc-1"
    Write-Host "`n================ $svc ================" -ForegroundColor Cyan
    $live = docker inspect $name | ConvertFrom-Json

    $desired = $cfg.services.$svc
    if (-not $desired) { Write-Host "  MISSING from rendered config" -ForegroundColor Red; continue }

    # image
    $liveImgId = $live.Image
    $desiredImg = $desired.image
    Write-Host "  image live    : $liveImgId"
    Write-Host "  image desired : $desiredImg"

    # env
    $liveEnv = @{}
    foreach ($e in $live.Config.Env) { $p = $e -split '=', 2; if ($p.Count -eq 2) { $liveEnv[$p[0]] = $p[1] } }
    $desEnv = @{}
    if ($desired.environment) {
        foreach ($p in $desired.environment.PSObject.Properties) { $desEnv[$p.Name] = $p.Value }
    }
    Write-Host "  --- env keys added by desired:" -ForegroundColor Yellow
    $desEnv.Keys | Where-Object { -not $liveEnv.ContainsKey($_) } | ForEach-Object { "      + $_ = $(Redact $_ $desEnv[$_])" }
    Write-Host "  --- env keys lost vs live:" -ForegroundColor Yellow
    $liveEnv.Keys | Where-Object { -not $desEnv.ContainsKey($_) -and $_ -notin @('PATH', 'LANG', 'GPG_KEY', 'PYTHON_VERSION', 'PYTHON_SHA256') } | ForEach-Object { "      - $_" }
    Write-Host "  --- env values changed:" -ForegroundColor Yellow
    $desEnv.Keys | Where-Object { $liveEnv.ContainsKey($_) -and $liveEnv[$_] -ne $desEnv[$_] } | ForEach-Object {
        "      ~ $_ : live=$(Redact $_ $liveEnv[$_]) desired=$(Redact $_ $desEnv[$_])"
    }

    # ports
    Write-Host "  --- ports live:"
    $live.Ports | ForEach-Object { "      $($_.IP):$($_.PublicPort)->$($_.PrivatePort)/$($_.Type)" }

    # mounts
    Write-Host "  --- mounts live:"
    $live.Mounts | ForEach-Object { "      $($_.Type) $($_.Source) -> $($_.Destination) rw=$($_.RW)" }

    # security / resources
    $hc = $live.HostConfig
    Write-Host "  --- live runtime: ReadonlyRootfs=$($hc.ReadonlyRootfs) CapAdd=$($hc.CapAdd -join ',') CapDrop=$($hc.CapDrop -join ',') SecurityOpt=$($hc.SecurityOpt -join ',') Pids=$($hc.PidsLimit) Mem=$($hc.Memory) NanoCpus=$($hc.NanoCpus)"
    Write-Host "  --- desired runtime: ReadonlyRootfs=$($desired.read_only) CapAdd=$($desired.cap_add -join ',') CapDrop=$($desired.cap_drop -join ',') SecurityOpt=$($desired.security_opt -join ',') Pids=$($desired.pids_limit)"
    Write-Host "  --- live networks: $((($live.NetworkSettings.Networks).PSObject.Properties.Name) -join ',')"
    Write-Host "  --- desired networks: $($desired.networks -join ',')"
    Write-Host "  --- live tmpfs: $($hc.Tmpfs.PSObject.Properties.Name -join ',')"
    Write-Host "  --- live restart: $($hc.RestartPolicy.Name)"
    Write-Host "  --- live user: $($live.Config.User)"
    Write-Host "  --- desired user: $($desired.user)"
    Write-Host "  --- live workingdir: $($live.Config.WorkingDir)"
    Write-Host "  --- live entrypoint: $($live.Config.Entrypoint -join ' ')"
    Write-Host "  --- live cmd: $($live.Config.Cmd -join ' ')"
}
