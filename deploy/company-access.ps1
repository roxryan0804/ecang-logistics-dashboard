# 公司内网分享：领导手机/电脑浏览器直接打开，无需登录
# 用法（管理员 PowerShell）：.\deploy\company-access.ps1

$ErrorActionPreference = "Stop"
$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root

Write-Host "=== 备货看板 · 公司内网分享 ===" -ForegroundColor Cyan

# 放行防火墙 8000（同一 WiFi / 公司局域网）
$ruleName = "EcangStockDashboard8000"
$existing = Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue
if (-not $existing) {
    New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -LocalPort 8000 -Protocol TCP -Action Allow | Out-Null
    Write-Host "已开放防火墙端口 8000" -ForegroundColor Green
}

$ips = Get-NetIPAddress -AddressFamily IPv4 | Where-Object {
    $_.IPAddress -notmatch '^127\.' -and $_.PrefixOrigin -ne 'WellKnown'
} | Select-Object -ExpandProperty IPAddress

& (Join-Path $Root "start.ps1")

Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host " 把下面地址发给领导（内网，无需密码）：" -ForegroundColor Green
foreach ($ip in $ips) {
    Write-Host "   http://${ip}:8000" -ForegroundColor White
}
if (-not $ips) {
    Write-Host "   http://<本机IP>:8000" -ForegroundColor White
}
Write-Host ""
Write-Host " 手机、电脑浏览器均可打开，右上角可「立即同步」" -ForegroundColor Yellow
Write-Host " 请保持本电脑开机且已运行看板" -ForegroundColor Yellow
Write-Host "========================================" -ForegroundColor Cyan
