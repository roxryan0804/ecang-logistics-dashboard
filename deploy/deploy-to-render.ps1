# 一键部署脚本
# 用法: 在 PowerShell 中运行本脚本，按提示操作即可

$ErrorActionPreference = "Stop"
$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root

Write-Host "======================================" -ForegroundColor Cyan
Write-Host "  深圳探匠备货看板 · 部署到 Render" -ForegroundColor Green
Write-Host "======================================" -ForegroundColor Cyan
Write-Host ""

# 1. 检查 git
$hasGit = Get-Command git -ErrorAction SilentlyContinue
if (-not $hasGit) {
    Write-Host "请先安装 Git: https://git-scm.com/downloads/win" -ForegroundColor Red
    exit 1
}

# 2. 检查是否已初始化 git
$isGitRepo = Test-Path ".git"
if (-not $isGitRepo) {
    Write-Host "初始化 Git 仓库..." -ForegroundColor Yellow
    git init
    git add .
    git commit -m "init"
}

# 3. 检查是否有远程仓库
$remote = git remote -v
if (-not $remote) {
    Write-Host ""
    Write-Host "请先在 https://github.com 创建一个新仓库，然后把远程地址粘贴过来："
    $repoUrl = Read-Host "GitHub 仓库地址 (如 https://github.com/你的用户名/ecang-logistics-dashboard.git)"
    git remote add origin $repoUrl
}

# 4. 提交并推送
Write-Host ""
Write-Host "提交代码并推送到 GitHub..." -ForegroundColor Yellow
git add .
git commit -m "deploy: add Render config"
git push -u origin main

Write-Host ""
Write-Host "代码已推送！现在去 Render 部署：" -ForegroundColor Green
Write-Host "1. 打开 https://render.com"
Write-Host "2. 用 GitHub 登录"
Write-Host "3. Dashboard → New → Blueprint"
Write-Host "4. 选择 ecang-logistics-dashboard 仓库"
Write-Host "5. 填入 YQN_API_KEY 和 DEEPSEEK_API_KEY"
Write-Host "6. 点 Apply，等 2-3 分钟"
Write-Host ""
Write-Host "部署完成后会显示 https://xxx.onrender.com 的网址" -ForegroundColor Cyan
Write-Host "把这个网址发给同事即可。" -ForegroundColor Cyan
