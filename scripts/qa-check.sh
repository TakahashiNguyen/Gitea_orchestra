#!/usr/bin/env bash
# Chạy kiểm tra chất lượng mã nguồn (Quality Assurance) cho dự án Gitea Orchestra.
# Bao gồm: Ruff (lint + format), MyPy (type checking), Pytest (unit/integration tests).

set -euo pipefail

FILE_PATH=""
FIX=false
VERBOSE=false
VENV_NAME=".venv"

# Parse arguments
while [[ $# -gt 0 ]]; do
    case $1 in
        --file)
            FILE_PATH="$2"
            shift 2
            ;;
        --fix)
            FIX=true
            shift
            ;;
        --verbose)
            VERBOSE=true
            shift
            ;;
        --venv=*)
            VENV_NAME="${1#*=}"
            shift
            ;;
        *)
            echo "Unknown option: $1"
            exit 1
            ;;
    esac
done

echo "🔍 [QA Check] Bắt đầu kiểm tra chất lượng mã..."

# Xác định python interpreter (hỗ trợ cả Windows Scripts/ và Unix bin/)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
VENV_PATH="$PROJECT_ROOT/$VENV_NAME"

if [[ -f "$VENV_PATH/Scripts/python.exe" ]]; then
    VENV_PYTHON="$VENV_PATH/Scripts/python.exe"
elif [[ -f "$VENV_PATH/bin/python" ]]; then
    VENV_PYTHON="$VENV_PATH/bin/python"
else
    echo "❌ Không tìm thấy venv tại: $VENV_PATH. Hãy chạy './scripts/qa-setup.sh' trước."
    exit 1
fi

HAS_ERRORS=false
EXIT_CODE=0

# ============ 1. RUFF: Linting & Formatting ============
echo ""
echo "📋 [1/3] Ruff - Linting & Formatting..."

RUFF_ARGS=("check")
if [[ "$FIX" == true ]]; then
    RUFF_ARGS+=("--fix")
fi

if [[ -n "$FILE_PATH" ]]; then
    RUFF_ARGS+=("$FILE_PATH")
else
    RUFF_ARGS+=("src" "tests")
fi

if [[ "$VERBOSE" == true ]]; then
    RUFF_ARGS+=("--verbose")
fi

echo "   Chạy: python -m ruff ${RUFF_ARGS[*]}"
if ! "$VENV_PYTHON" -m ruff "${RUFF_ARGS[@]}" 2>&1; then
    echo "   ❌ Ruff check failed"
    HAS_ERRORS=true
    EXIT_CODE=1
else
    echo "   ✅ Ruff check passed"
fi

# Format
FORMAT_ARGS=("format")
if [[ -n "$FILE_PATH" ]]; then
    FORMAT_ARGS+=("$FILE_PATH")
else
    FORMAT_ARGS+=("src" "tests")
fi

if [[ "$VERBOSE" == true ]]; then
    FORMAT_ARGS+=("--verbose")
fi

echo "   Chạy: python -m ruff ${FORMAT_ARGS[*]}"
if ! "$VENV_PYTHON" -m ruff "${FORMAT_ARGS[@]}" 2>&1; then
    echo "   ⚠️  Ruff format có thay đổi (đã áp dụng)"
else
    echo "   ✅ Ruff format OK"
fi

# ============ 2. MYPY: Type Checking ============
echo ""
echo "📋 [2/3] MyPy - Type Checking..."

MYPY_ARGS=("mypy")
if [[ -n "$FILE_PATH" ]]; then
    MYPY_ARGS+=("$FILE_PATH")
else
    MYPY_ARGS+=("src")
fi

if [[ "$VERBOSE" == true ]]; then
    MYPY_ARGS+=("--verbose")
fi

echo "   Chạy: python -m ${MYPY_ARGS[*]}"
if ! "$VENV_PYTHON" -m "${MYPY_ARGS[@]}" 2>&1; then
    echo "   ❌ MyPy phát hiện lỗi type. Cần xem xét thủ công."
    HAS_ERRORS=true
    EXIT_CODE=1
else
    echo "   ✅ MyPy passed"
fi

# ============ 3. PYTEST: Tests ============
echo ""
echo "📋 [3/3] Pytest - Running Tests..."

PYTEST_ARGS=("pytest")
# Exclude e2e tests by default (they need external services)
PYTEST_ARGS+=("--ignore=tests/e2e")

if [[ -n "$FILE_PATH" ]]; then
    # Chuyển đổi file path sang test path nếu là test file
    if [[ "$FILE_PATH" =~ test_.*\.py$ ]]; then
        PYTEST_ARGS+=("$FILE_PATH")
    else
        # Tìm test tương ứng
        TEST_FILE="${FILE_PATH/src\//tests/}"
        TEST_FILE="${TEST_FILE/.py/_test.py}"
        if [[ -f "$TEST_FILE" ]]; then
            PYTEST_ARGS+=("$TEST_FILE")
        else
            TEST_FILE="${FILE_PATH/src\//tests/}"
            TEST_FILE="${TEST_FILE/%.py/}"
            TEST_FILE="tests/test_${TEST_FILE##*/}.py"
            if [[ -f "$TEST_FILE" ]]; then
                PYTEST_ARGS+=("$TEST_FILE")
            else
                echo "   ℹ️  Không tìm thấy test file cho $FILE_PATH, chạy tất cả tests (trừ e2e)."
            fi
        fi
    fi
fi

if [[ "$VERBOSE" == true ]]; then
    PYTEST_ARGS+=("-v")
else
    PYTEST_ARGS+=("-q")
fi
PYTEST_ARGS+=("--tb=short")

echo "   Chạy: python -m ${PYTEST_ARGS[*]}"
if ! "$VENV_PYTHON" -m "${PYTEST_ARGS[@]}" 2>&1; then
    HAS_ERRORS=true
    EXIT_CODE=1
else
    echo "   ✅ All tests passed"
fi

# ============ SUMMARY ============
echo ""
echo "=================================================="
if [[ "$HAS_ERRORS" == true ]]; then
    echo "❌ [QA Check] CÓ LỖI - Xem chi tiết ở trên"
else
    echo "✅ [QA Check] TẤT CẢ KIỂM TRA ĐỀU ĐẠT"
fi
echo "=================================================="

exit $EXIT_CODE