# Provision DELIVERY_TICKET_KEY for the production API.
#
# Generates a dedicated 48-byte cryptographically random key (openssl-base64 style),
# writes it to the git-ignored .env used by docker compose, and never echoes it.
#
# Idempotent-by-refusal: if the key already exists it exits non-zero without change,
# so a running deployment's key is never rotated by accident (tickets minted before
# a rotation would stop validating).
#
# The .env holds DB_PASSWORD and other secrets; only the DELIVERY_TICKET_KEY line is
# added. The rest of the file is preserved byte-for-byte.

$ErrorActionPreference = 'Stop'
$envPath = 'C:\Users\akoso\src\OJU-Video-Forge\.env'

if (-not (Test-Path $envPath)) { throw ".env not found at $envPath" }

$existing = Select-String -Path $envPath -Pattern '^\s*DELIVERY_TICKET_KEY\s*='
if ($existing) {
    Write-Host "DELIVERY_TICKET_KEY already present (line $($existing[0].LineNumber)); no change made." -ForegroundColor Yellow
    exit 2
}

# 48 random bytes -> base64. RNGCryptoServiceProvider is a CSPRNG and is the
# API available on both Windows PowerShell 5.1 (.NET Framework) and PowerShell 7.
$bytes = New-Object byte[] 48
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
$key = [Convert]::ToBase64String($bytes)

$raw = [IO.File]::ReadAllBytes($envPath)
$text = [Text.Encoding]::UTF8.GetString($raw)

# Preserve the file's original line ending style.
$nl = if ($text -match "`r`n") { "`r`n" } else { "`n" }
$needsLeadingNl = -not $text.EndsWith("`n")

$addition = ''
if ($needsLeadingNl) { $addition += $nl }
$addition += "# Project deliverables: HMAC key for short-lived artifact access tickets." + $nl
$addition += "# Dedicated secret - stable across restarts and deployments. Never commit or print." + $nl
$addition += "DELIVERY_TICKET_KEY=$key" + $nl

$backup = "$envPath.bak-" + (Get-Date -Format 'yyyyMMddHHmmss')
Copy-Item $envPath $backup
[IO.File]::AppendAllText($envPath, $addition, (New-Object Text.UTF8Encoding($false)))

# Clear the in-memory copy of the secret as soon as it is written.
[Array]::Clear($bytes, 0, $bytes.Length)
$key = $null
[GC]::Collect()

$written = Select-String -Path $envPath -Pattern '^\s*DELIVERY_TICKET_KEY\s*='
Write-Host "DELIVERY_TICKET_KEY written (line $($written[0].LineNumber)). Backup: $backup"
Write-Host "Value deliberately not displayed."
exit 0
