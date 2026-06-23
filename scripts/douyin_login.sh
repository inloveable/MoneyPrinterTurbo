#!/usr/bin/env bash
# =============================================================================
# douyin_login.sh — 抖音账号登录（输出 base64 cookie 用于环境变量）
#
# 用法:
#   bash scripts/douyin_login.sh <account_name>
#
# 输出:
#   1. Cookie 文件保存到 cookies/douyin_<account>.json
#   2. 打印 base64 编码的环境变量，可直接粘贴到 .env 或 docker 命令
# =============================================================================
set -euo pipefail

ACCOUNT="${1:-default}"

echo "==========================================="
echo "  抖音自动上传 — 账号登录"
echo "==========================================="
echo ""
echo "即将打开浏览器，请用抖音 App 扫描二维码登录。"
echo ""

# 检测并安装 social-auto-upload
if ! command -v sau &>/dev/null; then
    echo "📦 安装 social-auto-upload..."
    pip install git+https://github.com/dreammis/social-auto-upload.git
fi

# 执行登录
sau douyin login --account "$ACCOUNT" --headless

# 查找生成的 cookie 文件
COOKIE_FILE=$(find . -name "douyin_${ACCOUNT}.json" 2>/dev/null | head -1)
if [ -z "$COOKIE_FILE" ]; then
    # 也搜索全局位置
    COOKIE_FILE=$(find ~/.sau -name "douyin_${ACCOUNT}.json" 2>/dev/null | head -1)
fi

if [ -z "$COOKIE_FILE" ]; then
    echo ""
    echo "⚠️  未找到 cookie 文件，请确认登录是否成功"
    echo "   尝试手动查找: find . ~ -name 'douyin_*.json'"
    exit 1
fi

echo ""
echo "✅ Cookie 文件: $COOKIE_FILE"

# Base64 编码
COOKIE_B64=$(base64 -w0 < "$COOKIE_FILE" 2>/dev/null || base64 < "$COOKIE_FILE" | tr -d '\n')

echo ""
echo "==========================================="
echo "  复制以下内容到你的 .env 文件或环境变量:"
echo "==========================================="
echo ""
echo "DOUYIN_ACCOUNT=${ACCOUNT}"
echo "DOUYIN_COOKIE_BASE64=${COOKIE_B64}"
echo ""
echo "==========================================="
echo "  Cookie 有效期约 3-7 天，过期后重新运行此脚本"
echo "==========================================="

# 保存到项目目录
mkdir -p cookies
cp "$COOKIE_FILE" "cookies/douyin_${ACCOUNT}.json"
echo ""
echo "Cookie 已复制到: cookies/douyin_${ACCOUNT}.json"
