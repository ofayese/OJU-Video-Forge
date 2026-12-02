param([Parameter(Mandatory = $true)][string]$Report)
# Summarise a Trivy JSON report: count fixable vs unfixed and list each CVE.
$data = Get-Content $Report -Raw | ConvertFrom-Json
$vulns = @()
foreach ($r in $data.Results) { if ($r.Vulnerabilities) { $vulns += $r.Vulnerabilities } }
$fixable = $vulns | Where-Object { $_.FixedVersion -and $_.FixedVersion.Trim() -ne "" }
Write-Output ("total={0} fixable={1} unfixed={2}" -f $vulns.Count, $fixable.Count, ($vulns.Count - $fixable.Count))
Write-Output "--- fixable (CVE, pkg, installed -> fixed):"
$fixable | Sort-Object PkgName, VulnerabilityID | ForEach-Object {
    Write-Output ("  {0,-16} {1,-26} {2} -> {3}" -f $_.VulnerabilityID, $_.PkgName, $_.InstalledVersion, $_.FixedVersion)
}
Write-Output "--- unfixed:"
($vulns | Where-Object { -not ($_.FixedVersion -and $_.FixedVersion.Trim() -ne "") }) |
Sort-Object PkgName, VulnerabilityID | ForEach-Object {
    Write-Output ("  {0,-16} {1,-26} {2}" -f $_.VulnerabilityID, $_.PkgName, $_.InstalledVersion)
}
