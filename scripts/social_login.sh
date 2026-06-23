#!/usr/bin/env bash
# =============================================================================
# social_login.sh — 社媒账号登录辅助脚本
#
# 用于登录 social-auto-upload 支持的各平台账号，生成 cookie 文件。
#
# 用法:
#   bash scripts/social_login.sh <platform> --account <name> [--headed]
#
# 示例:
#   bash scripts/social_login.sh douyin --account myaccount
#   bash scripts/social_login.sh youtube --account mychannel --headed
#
# 平台: douyin | kuaishou | xiaohongshu | youtube | tencent
#
# 注意:
# - B站 (bilibili) 使用 biliup 命令行工具登录，需要交互式终端
#   请在终端直接执行: sau bilibili login --account <name>
# - 登录为交互式操作，需要手机扫码或浏览器操作
# - 登录完成后 cookie 文件保存在 storage/social_cookies/ 下
#   格式: <platform>_<account>.json
# =============================================================================

set -euo pipefail

SAU_REPO_DIR="${SAU_REPO_DIR:-/opt/social-auto-upload}"
SAU_VENV="${SAU_VENV:-${SAU_REPO_DIR}/venv}"
COOKIES_DIR="${COOKIES_DIR:-./storage/social_cookies}"

platform="${1:-}"
shift 2>/dev/null || true

if [ -z "$platform" ]; then
    echo "用法: bash scripts/social_login.sh <platform> --account <name> [--headed]"
    echo ""
    echo "支持的平台: douyin, kuaishou, xiaohongshu, youtube, tencent"
    echo "注: bilibili 请直接在终端执行: sau bilibili login --account <name>"
    echo ""
    exit 1
fi

# ---------- 检测 sau CLI ----------

if [ -x "${SAU_VENV}/bin/sau" ]; then
    SAU_BIN="${SAU_VENV}/bin/sau"
elif command -v sau &>/dev/null; then
    SAU_BIN="sau"
elif [ -x "${SAU_VENV}/bin/python" ] && [ -f "${SAU_REPO_DIR}/sau_cli.py" ]; then
    echo "⚠️  sau 命令未找到，通过 python 调用 sau_cli.py"
    SAU_BIN="${SAU_VENV}/bin/python ${SAU_REPO_DIR}/sau_cli.py"
else
    echo "❌ 未找到 social-auto-upload (sau)。请先安装:"
    echo "   pip install git+https://github.com/dreammis/social-auto-upload.git"
    echo "   或在容器内 Dockerfile 已自动安装"
    exit 1
fi

# ---------- 确保 cookies 目录存在 ----------
mkdir -p "$COOKIES_DIR"

# ---------- 登录 ----------

echo "=========================================="
echo "  登录 ${platform} 平台"
echo "=========================================="
echo ""
echo "即将打开浏览器窗口，请用手机扫描二维码完成登录。"
echo "如果是服务器环境，请确保已配置 xvfb 或使用 --headed 模式。"
echo ""

if [ "$platform" = "bilibili" ]; then
    echo "⚠️  B站登录需要交互式终端，请直接在终端中执行:"
    echo "   sau bilibili login --account <name>"
    echo "   更多信息: https://github.com/dreammis/social-auto-upload"
    exit 1
fi

# 检查是否在容器内（/opt/social-auto-upload 存在说明是容器环境）
if [ -d "/opt/social-auto-upload" ]; then
    echo "📦 检测到容器环境"
    # 设置 BASE_DIR 确保 cookie 写入挂载卷
    export SAU_BASE_DIR="/opt/social-auto-upload"
    echo "   Cookie 将保存到: ${SAU_BASE_DIR}/cookies/"
    echo "   对应宿主机路径: ./storage/social_cookies/"
else
    echo "💻 本地环境"
    echo "   Cookie 将保存到 social-auto-upload 的 cookies/ 目录"
fi

echo ""
echo "开始登录..."

# 执行登录命令
if [ -x "$(echo "$SAU_BIN" | awk '{print $1}')" ] || command -v "$(echo "$SAU_BIN" | awk '{print $1}')" &>/dev/null; then
    eval "$SAU_BIN $platform login $@"
else
    echo "❌ 无法执行 sau 命令"
    exit 1
fi

# ---------- 复制到本地（容器内不需要，已通过挂载卷同步） ----------
if [ ! -d "/opt/social-auto-upload" ]; then
    echo ""
    echo "Cookie 文件已生成。如果需要部署到服务器，请复制以下文件:"
    echo "  cp cookies/${platform}_*.json ./storage/social_cookies/"
fi

echo ""
echo "=========================================="
echo "  ✅ 登录流程完成"
echo "=========================================="
echo ""
echo "验证登录状态:"
echo "  sau ${platform} check --account <name>"
echo ""
echo "如果部署到 Docker，确保 storage/social_cookies/ 已挂载到容器的:"
echo "  /opt/social-auto-upload/cookies/"
