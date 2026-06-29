# 本地 Windows 一键安装（无需 Docker / PostgreSQL）
# 用法：PowerShell 中运行  .\install.ps1

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
Set-Location $Root

Write-Host "=== 备货看板 · 本地安装 ===" -ForegroundColor Cyan

function Find-Python {
    $candidates = @(
        "$Root\.venv\Scripts\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe",
        "C:\Program Files\Python312\python.exe"
    )
    foreach ($p in $candidates) {
        if (Test-Path $p) { return $p }
    }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd -and ($cmd.Source -notmatch "WindowsApps")) {
        return $cmd.Source
    }
    return $null
}

$py = Find-Python
if (-not $py) {
    Write-Host "未检测到 Python，正在通过 winget 安装 Python 3.12 ..." -ForegroundColor Yellow
    winget install Python.Python.3.12 --accept-package-agreements --accept-source-agreements --disable-interactivity
    $py = Find-Python
    if (-not $py) {
        $py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
    }
    if (-not (Test-Path $py)) {
        Write-Host "Python 安装后请关闭本窗口，重新打开 PowerShell 再运行 .\install.ps1" -ForegroundColor Red
        exit 1
    }
}

Write-Host "Python: $py" -ForegroundColor Green

if (-not (Test-Path "$Root\.venv\Scripts\python.exe")) {
    Write-Host "创建虚拟环境 ..." -ForegroundColor Yellow
    & $py -m venv "$Root\.venv"
}

$venvPy = "$Root\.venv\Scripts\python.exe"
& $venvPy -m pip install --upgrade pip -q
Write-Host "安装依赖 ..." -ForegroundColor Yellow
& $venvPy -m pip install -r "$Root\requirements.txt" -q

New-Item -ItemType Directory -Force -Path "$Root\data" | Out-Null

if (-not (Test-Path "$Root\.env")) {
    Copy-Item "$Root\.env.example" "$Root\.env"
}

# 本地默认 SQLite（无需 PostgreSQL）
if ($envContent -notmatch "DATABASE_URL=sqlite") {
    if ($envContent -match "DATABASE_URL=") {
        $envContent = $envContent -replace "DATABASE_URL=.*(\r?\n)", "DATABASE_URL=sqlite:///./data/logistics.db`$1"
    } else {
        $envContent = "DATABASE_URL=sqlite:///./data/logistics.db`n" + $envContent
    }
    if ($envContent.Trim().Length -gt 0) {
        [System.IO.File]::WriteAllText("$Root\.env", $envContent.TrimEnd() + "`n", [System.Text.UTF8Encoding]::new($false))
        Write-Host "已设置本地数据库: data/logistics.db (SQLite)" -ForegroundColor Green
    }
}

Write-Host ""
Write-Host "=== 安装完成 ===" -ForegroundColor Green
Write-Host "启动看板:  .\start.ps1" -ForegroundColor Cyan
Write-Host "访问地址:  http://localhost:8000" -ForegroundColor Cyan
Write-Host ""
