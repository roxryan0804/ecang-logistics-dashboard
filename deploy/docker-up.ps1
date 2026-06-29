$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')

if (-not (Test-Path '.env')) {
  Copy-Item '.env.example' '.env'
  Write-Host 'Created .env — edit ECANG_* and DEEPSEEK_API_KEY, then re-run.'
  exit 1
}

docker compose up -d --build
Write-Host ''
Write-Host 'Dashboard: http://localhost:8000'
Write-Host 'Logs:      docker compose logs -f app'
