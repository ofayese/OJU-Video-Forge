# Qwen2.5-7B-Instruct-Q4_K_M GGUF Acquisition - PowerShell Script

$REPO_ID = "Qwen/Qwen2.5-7B-Instruct-GGUF"
$TARGET_DIR = "C:\ProgramData\OJU Video Forge\models\qwen2.5-7B-Instruct-GGUF"
$HEADERS = @{
    "User-Agent" = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
}

Write-Host "=" * 80 -ForegroundColor Cyan
Write-Host "Qwen2.5-7B-Instruct-Q4_K_M GGUF Acquisition"
Write-Host "=" * 80

# Ensure target directory exists
if (-not (Test-Path $TARGET_DIR)) {
    New-Item -ItemType Directory -Path $TARGET_DIR -Force | Out-Null
    Write-Host "Created target directory: $TARGET_DIR"
}

# Q4_K_M shard files to download
$Q4_K_M_FILES = @(
    @{
        Name = "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf"
        Url = "https://huggingface.co/$REPO_ID/resolve/main/qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf"
    },
    @{
        Name = "qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf"
        Url = "https://huggingface.co/$REPO_ID/resolve/main/qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf"
    }
)

Write-Host "`nDownloading shards..." -ForegroundColor Green
foreach ($file in $Q4_K_M_FILES) {
    Write-Host "`n  File: $($file.Name)" -ForegroundColor Yellow
    Write-Host "  URL: $($file.Url)"

    # Get file info first (content-length)
    $response = Invoke-WebRequest -Uri $file.Url -Headers $HEADERS -UseBasicParsing -TimeoutSec 60
    $contentLength = [int]$response.Headers.'Content-Length'
    Write-Host "  Size: $($contentLength / 1GB) GB"

    # Download file
    $outputPath = Join-Path $TARGET_DIR $file.Name

    try {
        Invoke-WebRequest -Uri $file.Url -OutFile $outputPath -Headers $HEADERS -UseBasicParsing -TimeoutSec 60

        # Verify download
        if ($([IO.File]::Exists($outputPath))) {
            Write-Host "  Downloaded: $($([IO.File]::GetLength($outputPath)) / 1GB) GB" -ForegroundColor Green
        }
    } catch {
        Write-Host "  ERROR: $($_.Exception.Message)" -ForegroundColor Red
    }
}

Write-Host "`nAcquisition complete." -ForegroundColor Green
