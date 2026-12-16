#!/usr/bin/env bash
# Tạo môi trường ảo Python và cài đặt các phụ thuộc phát triển (dev dependencies)
# từ pyproject.toml cho dự án Gitea Orchestra.

set -euo pipefail

VENV_NAME=".venv"
FORCE_RECREATE=false

# Parse arguments
for arg in "$@"; do
    case $arg in
        --force)
            FORCE_RECREATE=true
            shift
            ;;
        --venv=*)
            VENV_NAME="${arg#*=}"
            shift
            ;;
    esac
done

echo "🔧 [QA Setup] Bắt đầu thiết lập môi trường QA..."

# Kiểm tra Python
if ! command -v python3 &> /dev/null; then
    echo "❌ Không tìm thấy 'python3' trong PATH. Vui lòng cài đặt Python 3.11+."
    exit 1
fi

PYTHON_VERSION=$(python3 --version)
echo "🐍 Phát hiện: $PYTHON_VERSION"

# Xử lý venv hiện tại
VENV_PATH="$(dirname "$0")/../$VENV_NAME"
if [[ -d "$VENV_PATH" && "$FORCE_RECREATE" == true ]]; then
    echo "🗑️  Xóa môi trường ảo cũ: $VENV_PATH"
    rm -rf "$VENV_PATH"
fi

# Tạo venv mới nếu chưa có
if [[ ! -d "$VENV_PATH" ]]; then
    echo "📦 Tạo môi trường ảo tại: $VENV_PATH"
    python3 -m venv "$VENV_PATH"
    if [[ $? -ne 0 ]]; then
        echo "❌ Tạo venv thất bại. Kiểm tra cài đặt Python/venv."
        exit 1
    fi
fi

# Xác định đường dẫn python trong venv (hỗ trợ cả Windows Scripts/ và Unix bin/)
if [[ -f "$VENV_PATH/Scripts/python.exe" ]]; then
    VENV_PYTHON="$VENV_PATH/Scripts/python.exe"
    VENV_PIP="$VENV_PATH/Scripts/pip.exe"
elif [[ -f "$VENV_PATH/bin/python" ]]; then
    VENV_PYTHON="$VENV_PATH/bin/python"
    VENV_PIP="$VENV_PATH/bin/pip"
else
    echo "❌ Không tìm thấy Python trong venv: $VENV_PATH"
    exit 1
fi

# Nâng cấp pip
echo "⬆️  Nâng cấp pip..."
"$VENV_PYTHON" -m pip install --upgrade pip -q

# Cài đặt dev dependencies từ pyproject.toml
echo "📥 Cài đặt dev dependencies (pytest, ruff, mypy, playwright)..."
"$VENV_PYTHON" -m pip install -e ".[dev]" -q
if [[ $? -ne 0 ]]; then
    echo "❌ Cài đặt dependencies thất bại."
    exit 1
fi

# Cài đặt playwright browsers (cho e2e tests)
echo "🌐 Cài đặt Playwright browsers..."
"$VENV_PYTHON" -m playwright install chromium

echo ""
echo "✅ [QA Setup] Hoàn tất! Môi trường đã sẵn sàng tại: $VENV_PATH"
echo ""
echo "💡 Để kích hoạt môi trường:"
echo "   source $VENV_NAME/bin/activate"
echo ""
echo "💡 Các lệnh QA có sẵn:"
echo "   python -m pytest           # Chạy tests"
echo "   python -m ruff check --fix # Auto-fix linting"
echo "   python -m ruff format      # Format code"
echo "   python -m mypy src         # Type checking"