#!/usr/bin/env pwsh
<#
.SYNOPSIS
    Tạo môi trường ảo Python và cài đặt các phụ thuộc phát triển (dev dependencies)
    từ pyproject.toml cho dự án Gitea Orchestra.
#>

param(
    [string]$VenvName = ".venv",
    [switch]$ForceRecreate
)

$ErrorActionPreference = "Stop"

Write-Host "🔧 [QA Setup] Bắt đầu thiết lập môi trường QA..." -ForegroundColor Cyan

# Kiểm tra Python
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Error "❌ Không tìm thấy 'python' trong PATH. Vui lòng cài đặt Python 3.11+."
    exit 1
}

$pythonVersion = python --version 2>&1
Write-Host "🐍 Phát hiện: $pythonVersion" -ForegroundColor Green

# Xử lý venv hiện tại
$venvPath = Join-Path $PSScriptRoot ".." $VenvName | Resolve-Path -ErrorAction SilentlyContinue
if ($venvPath -and $ForceRecreate) {
    Write-Host "🗑️  Xóa môi trường ảo cũ: $venvPath" -ForegroundColor Yellow
    Remove-Item -Recurse -Force $venvPath
    $venvPath = $null
}

# Tạo venv mới nếu chưa có
if (-not $venvPath) {
    $venvPath = Join-Path $PSScriptRoot ".." $VenvName
    Write-Host "📦 Tạo môi trường ảo tại: $venvPath" -ForegroundColor Cyan
    python -m venv $venvPath
    if ($LASTEXITCODE -ne 0) {
        Write-Error "❌ Tạo venv thất bại. Kiểm tra cài đặt Python/venv."
        exit 1
    }
}

# Xác định đường dẫn python trong venv
if ($IsWindows) {
    $venvPython = Join-Path $venvPath "Scripts" "python.exe"
    $venvPip = Join-Path $venvPath "Scripts" "pip.exe"
} else {
    $venvPython = Join-Path $venvPath "bin" "python"
    $venvPip = Join-Path $venvPath "bin" "pip"
}

# Nâng cấp pip
Write-Host "⬆️  Nâng cấp pip..." -ForegroundColor Cyan
& $venvPip install --upgrade pip -q

# Cài đặt dev dependencies từ pyproject.toml
Write-Host "📥 Cài đặt dev dependencies (pytest, ruff, mypy, playwright)..." -ForegroundColor Cyan
& $venvPip install -e ".[dev]" -q
if ($LASTEXITCODE -ne 0) {
    Write-Error "❌ Cài đặt dependencies thất bại."
    exit 1
}

# Cài đặt playwright browsers (cho e2e tests)
Write-Host "🌐 Cài đặt Playwright browsers..." -ForegroundColor Cyan
& $venvPython -m playwright install chromium -q

Write-Host "`n✅ [QA Setup] Hoàn tất! Môi trường đã sẵn sàng tại: $venvPath" -ForegroundColor Green
Write-Host "`n💡 Để kích hoạt môi trường:" -ForegroundColor Yellow
if ($IsWindows) {
    Write-Host "   .\$VenvName\Scripts\Activate.ps1" -ForegroundColor Gray
} else {
    Write-Host "   source $VenvName/bin/activate" -ForegroundColor Gray
}
Write-Host "`n💡 Các lệnh QA có sẵn:" -ForegroundColor Yellow
Write-Host "   python -m pytest           # Chạy tests" -ForegroundColor Gray
Write-Host "   python -m ruff check --fix # Auto-fix linting" -ForegroundColor Gray
Write-Host "   python -m ruff format      # Format code" -ForegroundColor Gray
Write-Host "   python -m mypy src         # Type checking" -ForegroundColor Gray