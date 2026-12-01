# Compares two service snapshots and reports exactly which services changed.
# Exits non-zero if any service other than the allowed ones changed.
param(
    [Parameter(Mandatory = $true)][string]$Before,
    [Parameter(Mandatory = $true)][string]$After,
    [string[]]$Allowed = @('oju-video-forge-api-1', 'oju-video-forge-frontend-1')
)
$ErrorActionPreference = 'Stop'
$b = Get-Content $Before -Raw | ConvertFrom-Json
$af = Get-Content $After -Raw | ConvertFrom-Json

$bById = @{}; foreach ($r in $b) { $bById[$r.name] = $r }
$changed = New-Object System.Collections.Generic.List[string]
$missing = New-Object System.Collections.Generic.List[string]

Write-Host "service                          container_id_changed  image_changed  started_changed" -ForegroundColor Cyan
foreach ($r in $af) {
    $old = $bById[$r.name]
    if (-not $old) { $missing.Add($r.name) | Out-Null; Write-Host "$($r.name.PadRight(33)) NEW (absent before)" -ForegroundColor Yellow; continue }
    $cid = $old.container_id -ne $r.container_id
    $img = $old.image -ne $r.image
    $st = $old.started_at -ne $r.started_at
    $line = '{0} {1,-21} {2,-14} {3}' -f $r.name.PadRight(33), $cid, $img, $st
    if ($cid -or $img -or $st) {
        Write-Host $line -ForegroundColor Yellow
        $changed.Add($r.name) | Out-Null
    }
    else { Write-Host $line -ForegroundColor Green }
}

Write-Host ""
$unexpected = $changed | Where-Object { $_ -notin $Allowed }
if ($unexpected) {
    Write-Host "UNEXPECTED CHANGES (deployment incident):" -ForegroundColor Red
    $unexpected | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
    exit 1
}
Write-Host "Only approved services changed: $($changed -join ', ')  (others byte-identical in id/image/start)" -ForegroundColor Green
if ($missing) { Write-Host "Services present only after: $($missing -join ', ')" -ForegroundColor Yellow }
exit 0
