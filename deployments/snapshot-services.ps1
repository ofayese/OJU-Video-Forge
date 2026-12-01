# Shows the configuration-hash identity of every running service, before and after.
# Read-only. Proves that a deployment did not touch a protected service.
param([string]$OutFile)
$rows = foreach ($c in (docker ps --format '{{.Names}}' | Where-Object { $_ -like 'oju-video-forge-*' } | Sort-Object)) {
    $labels = docker inspect $c --format '{{ json .Config.Labels }}' | ConvertFrom-Json
    [pscustomobject]@{
        name          = $c
        container_id  = (docker inspect $c --format '{{.Id}}')
        image         = (docker inspect $c --format '{{.Image}}')
        started_at    = (docker inspect $c --format '{{.State.StartedAt}}')
        status        = (docker inspect $c --format '{{.State.Status}}')
        health        = (docker inspect $c --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}-{{end}}')
        config_hash   = $labels.'com.docker.compose.config-hash'
        service       = $labels.'com.docker.compose.service'
    }
}
if ($OutFile) {
    $rows | ConvertTo-Json -Depth 5 | Set-Content -Encoding UTF8 $OutFile
    Write-Host "written $($rows.Count) services to $OutFile"
}
$rows | Format-Table -AutoSize | Out-String -Width 260
