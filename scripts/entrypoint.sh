#!/usr/bin/env bash
# =============================================================================
# entrypoint.sh — 容器启动入口
#
# 在启动应用前：
#   1. 从环境变量 DOUYIN_COOKIE_BASE64 解码 cookie 文件
#   2. 确保 cookie 目录权限正确
#   3. 启动原始命令
# =============================================================================
set -e

SAU_REPO_DIR="${SAU_REPO_DIR:-/opt/social-auto-upload}"
COOKIES_DIR="${SAU_REPO_DIR}/cookies"

mkdir -p "$COOKIES_DIR"

# 从环境变量注入 cookie 文件
if [ -n "${DOUYIN_COOKIE_BASE64:-}" ]; then
    ACCOUNT="${DOUYIN_ACCOUNT:-default}"
    COOKIE_FILE="${COOKIES_DIR}/douyin_${ACCOUNT}.json"
    
    echo "📝 从环境变量解码抖音 cookie: $COOKIE_FILE"
    echo "$DOUYIN_COOKIE_BASE64" | base64 -d > "$COOKIE_FILE"
    chmod 600 "$COOKIE_FILE"
    echo "✅ Cookie 写入完成"
else
    echo "ℹ️  未设置 DOUYIN_COOKIE_BASE64，将使用挂载卷中的 cookie 文件"
fi

echo "🚀 启动 MoneyPrinterTurbo..."
exec "$@"
