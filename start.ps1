# 启动备货看板（局域网内手机/电脑可直接打开，无需登录）
$Root = if ($PSScriptRoot) { $PSScriptRoot } else { (Get-Location).Path }
Set-Location $Root

$venvPy = "$Root\.venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    Write-Host "请先运行 .\install.ps1" -ForegroundColor Red
    exit 1
}

New-Item -ItemType Directory -Force -Path "$Root\data" | Out-Null

$existing = Get-NetTCPConnection -LocalPort 8000 -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique
foreach ($procId in $existing) {
    if ($procId -and $procId -ne 0) {
        Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
        Write-Host "已停止旧进程 PID $procId"
    }
}

Write-Host "启动看板..." -ForegroundColor Green
Start-Process -FilePath $venvPy -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000" -WorkingDirectory $Root -WindowStyle Hidden

Start-Sleep -Seconds 3
$ips = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object {
    $_.IPAddress -notmatch '^127\.' -and $_.PrefixOrigin -ne 'WellKnown'
} | Select-Object -ExpandProperty IPAddress

try {
    $r = Invoke-WebRequest -Uri "http://127.0.0.1:8000/api/health" -UseBasicParsing -TimeoutSec 5
    if ($r.StatusCode -eq 200) {
        Write-Host "看板已就绪（无需登录，浏览器直接打开）：" -ForegroundColor Green
        Write-Host "  本机: http://localhost:8000" -ForegroundColor White
        foreach ($ip in $ips) {
            Write-Host "  内网: http://${ip}:8000" -ForegroundColor White
        }
        Write-Host ""
        Write-Host "把「内网」地址发给领导，手机电脑都能用。" -ForegroundColor Yellow
        Write-Host "若打不开，请运行 .\deploy\company-access.ps1 开放防火墙。" -ForegroundColor Gray
    }
} catch {
    Write-Host "服务启动中，请稍后打开: http://localhost:8000" -ForegroundColor Yellow
}
