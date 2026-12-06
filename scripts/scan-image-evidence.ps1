param(
    [Parameter(Mandatory = $true)][string]$Image,
    [Parameter(Mandatory = $true)][string]$Name
)
# Save + Trivy-scan a local image and print HIGH/CRITICAL counts. Evidence helper.
$ErrorActionPreference = "Stop"
$repo = (Get-Location).Path.Replace('\', '/')
$art = Join-Path (Get-Location) 'scan_artifacts'
New-Item -ItemType Directory -Force -Path $art | Out-Null
$tar = Join-Path $art "$Name.tar"
$json = Join-Path $art "$Name.trivy.json"
docker save $Image --output $tar
if ($LASTEXITCODE -ne 0) { throw "docker save failed (exit $LASTEXITCODE)" }
docker run --rm -v "${repo}/scan_artifacts:/scan" aquasec/trivy:0.76.2 `
    image --input "/scan/$Name.tar" --format json --output "/scan/$Name.trivy.json" `
    --exit-code 0 --severity HIGH,CRITICAL | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Trivy scan failed (exit $LASTEXITCODE)" }
$data = Get-Content $json -Raw | ConvertFrom-Json
$vulns = @()
foreach ($result in $data.Results) { if ($result.Vulnerabilities) { $vulns += $result.Vulnerabilities } }
$high = ($vulns | Where-Object { $_.Severity -eq 'HIGH' }).Count
$crit = ($vulns | Where-Object { $_.Severity -eq 'CRITICAL' }).Count
$imageId = docker inspect $Image --format '{{.Id}}'
if ($LASTEXITCODE -ne 0) { throw "docker inspect failed (exit $LASTEXITCODE)" }
Write-Output "image=$Image imageId=$imageId HIGH=$high CRITICAL=$crit total=$($vulns.Count) report=$json"
$vulns | Group-Object PkgName | Sort-Object Count -Descending |
    ForEach-Object { Write-Output ("  {0,-28} {1,3}  {2}" -f $_.Name, $_.Count, (($_.Group | Select-Object -ExpandProperty InstalledVersion -Unique) -join ',')) }
