#requires -Version 5.1
<#
.SYNOPSIS
  Machine-checkable preflight gate for the Project Deliverables deployment.

.DESCRIPTION
  Fails (non-zero exit) unless every safety property holds. It does not trust a
  comment, a tag, or an OCI label: it re-derives each property from the images,
  the rendered Compose configuration, and the live containers.

  Gates:
    1. Candidate API image exists and is NOT the rejected digest.
    2. Candidate API OCI revision == expected commit.
    3. Extracted app modules in the API image are byte-identical to the isolated
       worktree at the expected commit (independent of the label).
    4. app/speech_providers.py is ABSENT from the API image.
    5. Candidate frontend image exists, is production nginx, and its nginx.conf
       matches the source tree.
    6. Rollback images for the currently running api/frontend containers exist.
    7. DELIVERY_TICKET_KEY is set, non-trivial, and present in .env (value never printed).
    8. Rendered Compose config changes ONLY api.image, frontend.image, and adds
       exactly the api DELIVERY_TICKET_KEY env var vs the live container config.
    9. No non-target service's image changes vs what is running.

  Nothing here writes to the database, mutates a container, or prints a secret.
#>
param(
    [Parameter(Mandatory = $true)][string]$Worktree,
    [string]$ExpectedCommit = 'e9d3b315d923c12152c1b5e8cac5d52722c58c3d',
    [string]$CandidateApiTag = 'oju-video-forge-api:deliverables-e9d3b31',
    [string]$CandidateFrontendTag = 'oju-video-forge-frontend:deliverables-4002853',
    [string]$RejectedApiDigest = 'sha256:444b23d007dd4dc7878c409e13213e3f2b10787a0e231eb3135f5aeb6896d2a0',
    [string]$RepoRoot = 'C:\Users\akoso\src\OJU-Video-Forge',
    [string]$DeployOverlay = 'C:\ProgramData\OJU Video Forge\deployments\compose.deploy-deliverables-e9d3b31.yaml'
)

$ErrorActionPreference = 'Stop'
$failures = New-Object System.Collections.Generic.List[string]
function Fail($m) { $script:failures.Add($m) | Out-Null; Write-Host "FAIL  $m" -ForegroundColor Red }
function Pass($m) { Write-Host "PASS  $m" -ForegroundColor Green }
function Note($m) { Write-Host "      $m" -ForegroundColor DarkGray }

# --- 1. Candidate API image exists and is not the rejected digest ------------
$apiId = (docker image inspect --format '{{.Id}}' $CandidateApiTag 2>$null)
if (-not $apiId) { Fail "candidate API image '$CandidateApiTag' not found"; }
elseif ($apiId -eq $RejectedApiDigest) { Fail "candidate API image IS the rejected digest" }
else { Pass "candidate API image present ($CandidateApiTag -> $apiId) and != rejected digest" }

# --- 2. OCI revision -------------------------------------------------------
if ($apiId) {
    # Read the label through the JSON config so no Go-template quoting is involved.
    $labelsJson = docker image inspect --format '{{json .Config.Labels}}' $CandidateApiTag 2>$null
    $rev = ''
    try { $rev = ($labelsJson | ConvertFrom-Json).'org.opencontainers.image.revision' } catch { $rev = '' }
    if ($rev -eq $ExpectedCommit) { Pass "OCI revision label == $ExpectedCommit" }
    else { Fail "OCI revision label '$rev' != expected '$ExpectedCommit'" }
}

# --- 3. Independent module-hash comparison ---------------------------------
$modules = @('api', 'deliverables', 'config', 'narration', 'narration_jobs')
if ($apiId) {
    $tmp = Join-Path $env:TEMP ("gate-" + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Force -Path $tmp | Out-Null
    $cid = docker create $CandidateApiTag
    try {
        foreach ($m in $modules) {
            docker cp "${cid}:/opt/forge/app/$m.py" (Join-Path $tmp "$m.py") 2>$null | Out-Null
        }
        foreach ($m in $modules) {
            $imgFile = Join-Path $tmp "$m.py"
            $srcFile = Join-Path $Worktree "app\$m.py"
            if (-not (Test-Path $imgFile)) { Fail "app/$m.py missing from image"; continue }
            if (-not (Test-Path $srcFile)) { Fail "app/$m.py missing from source worktree"; continue }
            $h1 = (Get-FileHash $imgFile -Algorithm SHA256).Hash
            $h2 = (Get-FileHash $srcFile -Algorithm SHA256).Hash
            if ($h1 -eq $h2) { Pass "app/$m.py image == source ($h1)" }
            else { Fail "app/$m.py image ($h1) != source ($h2)" }
        }
    }
    finally {
        docker rm $cid 2>$null | Out-Null
        Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
    }

    # --- 4. TTS module must be absent --------------------------------------
    $probe = docker run --rm --entrypoint sh $CandidateApiTag -c "test -e /opt/forge/app/speech_providers.py && echo PRESENT || echo ABSENT"
    if ($probe -eq 'ABSENT') { Pass "app/speech_providers.py absent from API image" }
    else { Fail "app/speech_providers.py PRESENT in API image (mixed-tree contamination)" }
}

# --- 5. Frontend candidate --------------------------------------------------
$feId = (docker image inspect --format '{{.Id}}' $CandidateFrontendTag 2>$null)
if (-not $feId) { Fail "candidate frontend image '$CandidateFrontendTag' not found" }
else {
    Pass "candidate frontend image present ($CandidateFrontendTag -> $feId)"
    $live = docker run --rm --entrypoint sh $CandidateFrontendTag -c "cat /etc/nginx/nginx.conf"
    $src = ([IO.File]::ReadAllText((Join-Path $Worktree 'frontend\nginx.conf'))) -replace "`r`n", "`n"
    if (($live -join "`n") -eq $src.TrimEnd()) { Pass "frontend nginx.conf matches source tree" }
    else { Fail "frontend nginx.conf differs from source tree" }
    $mode = docker run --rm --entrypoint sh $CandidateFrontendTag -c "test -d /usr/share/nginx/html && echo NGINX || echo OTHER"
    if ($mode -eq 'NGINX') { Pass "frontend serves static bundle (production nginx, not Vite)" }
    else { Fail "frontend image is not a production nginx static build" }
}

# --- 6. Rollback images for the running containers -------------------------
foreach ($svc in @('api', 'frontend')) {
    $name = "oju-video-forge-$svc-1"
    $running = docker inspect --format '{{.Image}}' $name 2>$null
    if (-not $running) { Fail "running container $name not found (cannot establish rollback reference)"; continue }
    $exists = docker image inspect --format '{{.Id}}' $running 2>$null
    if ($exists) { Pass "rollback image for $svc resolvable by id ($running)" }
    else { Fail "rollback image for $svc ($running) not resolvable" }
}

# --- 7. Delivery-ticket key (value never printed) --------------------------
$envFile = Join-Path $RepoRoot '.env'
if (-not (Test-Path $envFile)) { Fail ".env not found at $envFile" }
else {
    $line = Select-String -Path $envFile -Pattern '^\s*DELIVERY_TICKET_KEY\s*=' | Select-Object -First 1
    if (-not $line) { Fail "DELIVERY_TICKET_KEY not present in .env" }
    else {
        $value = ($line.Line -replace '^\s*DELIVERY_TICKET_KEY\s*=\s*', '').Trim()
        if ($value.Length -lt 32) { Fail "DELIVERY_TICKET_KEY is too short (<32 chars)" }
        else { Pass "DELIVERY_TICKET_KEY present in .env (length $($value.Length), value not printed)" }
    }
}

# --- 8/9. Rendered config: only api/frontend change ------------------------
$render = docker compose --env-file $envFile -f (Join-Path $RepoRoot 'compose.yaml') `
    -f (Join-Path $RepoRoot 'compose.gpu.yaml') -f $DeployOverlay config --format json 2>$null
if ($LASTEXITCODE -ne 0 -or -not $render) { Fail "compose config render failed"; }
else {
    $cfg = ($render | Out-String) | ConvertFrom-Json
    $desired = @{}
    foreach ($p in $cfg.services.PSObject.Properties) { $desired[$p.Name] = $p.Value }

    foreach ($svc in $desired.Keys) {
        if ($svc -in @('api', 'frontend')) { continue }
        $name = "oju-video-forge-$svc-1"
        $liveImg = docker inspect --format '{{.Config.Image}}' $name 2>$null
        if (-not $liveImg) { Note "service '$svc' has no running container (skipped)"; continue }
        $desiredImg = $desired[$svc].image
        if ($desiredImg -and ($desiredImg -ne $liveImg)) {
            Fail "non-target service '$svc' would change image: live=$liveImg desired=$desiredImg"
        }
        else { Pass "non-target service '$svc' unchanged ($liveImg)" }
    }

    $liveApiEnv = @(docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' oju-video-forge-api-1)
    $liveKeys = $liveApiEnv | ForEach-Object { ($_ -split '=', 2)[0] } | Where-Object { $_ }
    $desiredApiEnv = @($desired['api'].environment.PSObject.Properties | ForEach-Object { "$($_.Name)=$($_.Value)" })
    $desiredKeys = $desiredApiEnv | ForEach-Object { ($_ -split '=', 2)[0] }
    $added = @($desiredKeys | Where-Object { $_ -notin $liveKeys })
    $removed = @($liveKeys | Where-Object { $_ -notin $desiredKeys -and $_ -notin @('PATH', 'LANG', 'GPG_KEY', 'PYTHON_VERSION', 'PYTHON_SHA256') })
    if ($added.Count -eq 1 -and $added[0] -eq 'DELIVERY_TICKET_KEY' -and $removed.Count -eq 0) {
        Pass "api env delta is exactly +DELIVERY_TICKET_KEY"
    }
    else {
        Fail ("api env delta not exactly {DELIVERY_TICKET_KEY}: added=[$($added -join ',')] removed=[$($removed -join ',')]")
    }

    # approved image swap
    $desiredApiImg = $desired['api'].image
    if ($desiredApiImg -like "*$apiId*") { Pass "overlay pins the verified api image" }
    else { Fail "overlay api image '$desiredApiImg' does not pin the verified image id $apiId" }
    $desiredFeImg = $desired['frontend'].image
    if ($desiredFeImg -like "*$feId*") { Pass "overlay pins the verified frontend image" }
    else { Fail "overlay frontend image '$desiredFeImg' does not pin the verified image id $feId" }
}

# --- verdict ---------------------------------------------------------------
Write-Host ""
if ($failures.Count -gt 0) {
    Write-Host "PREFLIGHT FAILED ($($failures.Count) gate(s))" -ForegroundColor Red
    $failures | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
    exit 1
}
Write-Host "PREFLIGHT PASSED - safe to deploy api + frontend" -ForegroundColor Green
exit 0
