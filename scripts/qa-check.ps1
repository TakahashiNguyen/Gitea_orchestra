#!/usr/bin/env pwsh
<#
.SYNOPSIS
    Chạy kiểm tra chất lượng mã nguồn (Quality Assurance) cho dự án Gitea Orchestra.
    Bao gồm: Ruff (lint + format), MyPy (type checking), Pytest (unit/integration tests).

.PARAMETER FilePath
    Đường dẫn file cụ thể để kiểm tra (incremental mode). Nếu không cung cấp, chạy full project.

.PARAMETER Fix
    Tự động sửa lỗi an toàn (ruff --fix).

.PARAMETER Verbose
    Hiển thị output chi tiết.
#>

param(
    [string]$FilePath = "",
    [switch]$Fix,
    [switch]$Verbose,
    [string]$VenvName = ".venv"
)

$ErrorActionPreference = "Continue" # Để không dừng khi có lỗi test/lint

Write-Host "🔍 [QA Check] Bắt đầu kiểm tra chất lượng mã..." -ForegroundColor Cyan

# Xác định python interpreter
$venvPath = Join-Path $PSScriptRoot ".." $VenvName
if ($IsWindows) {
    $python = Join-Path $venvPath "Scripts" "python.exe"
} else {
    $python = Join-Path $venvPath "bin" "python"
}

if (-not (Test-Path $python)) {
    Write-Error "❌ Không tìm thấy venv tại: $venvPath. Hãy chạy '.\scripts\qa-setup.ps1' trước."
    exit 1
}

$hasErrors = $false
$exitCode = 0

# ============ 1. RUFF: Linting & Formatting ============
Write-Host "`n📋 [1/3] Ruff - Linting & Formatting..." -ForegroundColor Cyan

$ruffArgs = @("check")
if ($Fix) { $ruffArgs += "--fix" }
if ($FilePath) { $ruffArgs += $FilePath } else { $ruffArgs += "src" "tests" }
if ($Verbose) { $ruffArgs += "--verbose" }

Write-Host "   Chạy: python -m ruff $($ruffArgs -join ' ')" -ForegroundColor Gray
$ruffResult = & $python -m ruff @ruffArgs 2>&1
$ruffExitCode = $LASTEXITCODE

if ($ruffExitCode -ne 0) {
    Write-Host $ruffResult -ForegroundColor Red
    $hasErrors = $true
    $exitCode = 1
} else {
    Write-Host "   ✅ Ruff check passed" -ForegroundColor Green
}

# Format (chỉ chạy nếu không có lỗi check hoặc đã fix)
$formatArgs = @("format")
if ($FilePath) { $formatArgs += $FilePath } else { $formatArgs += "src" "tests" }
if ($Verbose) { $formatArgs += "--verbose" }

Write-Host "   Chạy: python -m ruff $($formatArgs -join ' ')" -ForegroundColor Gray
$formatResult = & $python -m ruff @formatArgs 2>&1
$formatExitCode = $LASTEXITCODE

if ($formatExitCode -ne 0) {
    Write-Host $formatResult -ForegroundColor Yellow
    Write-Host "   ⚠️  Ruff format có thay đổi (đã áp dụng)" -ForegroundColor Yellow
} else {
    Write-Host "   ✅ Ruff format OK" -ForegroundColor Green
}

# ============ 2. MYPY: Type Checking ============
Write-Host "`n📋 [2/3] MyPy - Type Checking..." -ForegroundColor Cyan

$mypyArgs = @("mypy")
if ($FilePath) {
    $mypyArgs += $FilePath
} else {
    $mypyArgs += "src"
}
if ($Verbose) { $mypyArgs += "--verbose" }

Write-Host "   Chạy: python -m $($mypyArgs -join ' ')" -ForegroundColor Gray
$mypyResult = & $python -m @mypyArgs 2>&1
$mypyExitCode = $LASTEXITCODE

if ($mypyExitCode -ne 0) {
    Write-Host $mypyResult -ForegroundColor Red
    Write-Host "   ❌ MyPy phát hiện lỗi type. Cần xem xét thủ công." -ForegroundColor Red
    $hasErrors = $true
    $exitCode = 1
} else {
    Write-Host "   ✅ MyPy passed" -ForegroundColor Green
}

# ============ 3. PYTEST: Tests ============
Write-Host "`n📋 [3/3] Pytest - Running Tests..." -ForegroundColor Cyan

$pytestArgs = @("pytest")
if ($FilePath) {
    # Chuyển đổi file path sang test path nếu là test file
    if ($FilePath -match "test_.*\.py$") {
        $pytestArgs += $FilePath
    } else {
        # Tìm test tương ứng
        $testFile = $FilePath -replace "src/", "tests/" -replace "\.py$", "_test.py"
        if (Test-Path $testFile) {
            $pytestArgs += $testFile
        } else {
            $testFile = $FilePath -replace "src/", "tests/" -replace "(.+)\.py$", "test_$1.py"
            if (Test-Path $testFile) {
                $pytestArgs += $testFile
            } else {
                Write-Host "   ℹ️  Không tìm thấy test file cho $FilePath, chạy tất cả tests." -ForegroundColor Yellow
            }
        }
    }
}
if ($Verbose) { $pytestArgs += "-v" } else { $pytestArgs += "-q" }
$pytestArgs += "--tb=short"

Write-Host "   Chạy: python -m $($pytestArgs -join ' ')" -ForegroundColor Gray
$pytestResult = & $python -m @pytestArgs 2>&1
$pytestExitCode = $LASTEXITCODE

if ($pytestExitCode -ne 0) {
    Write-Host $pytestResult -ForegroundColor Red
    $hasErrors = $true
    $exitCode = 1
} else {
    Write-Host "   ✅ All tests passed" -ForegroundColor Green
}

# ============ SUMMARY ============
Write-Host "`n" + "=" * 50 -ForegroundColor Cyan
if ($hasErrors) {
    Write-Host "❌ [QA Check] CÓ LỖI - Xem chi tiết ở trên" -ForegroundColor Red
} else {
    Write-Host "✅ [QA Check] TẤT CẢ KIỂM TRA ĐỀU ĐẠT" -ForegroundColor Green
}
Write-Host "=" * 50 -ForegroundColor Cyan

exit $exitCode