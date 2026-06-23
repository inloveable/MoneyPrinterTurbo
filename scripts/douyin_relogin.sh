#!/usr/bin/env bash
# =============================================================================
# douyin_relogin.sh — 抖音重登录 + 自动推送到远程服务器
#
# 用法:
#   bash scripts/douyin_relogin.sh <account> <server_url> [update_token]
#
# 示例:
#   bash scripts/douyin_relogin.sh myaccount http://12.34.56.78:8080/api/v1/douyin my-secret-token
#
# 工作流:
#   1. 本地运行 sau douyin login（打开浏览器让你扫码）
#   2. 将新 cookie 文件 base64 编码
#   3. 通过 HTTP POST 推送到远程服务器
#   4. 服务器热更新 cookie，无需重启
#   5. 自动验证新 cookie 是否有效
# =============================================================================
set -euo pipefail

ACCOUNT="${1:-}"
SERVER_URL="${2:-}"
UPDATE_TOKEN="${3:-${DOUYIN_UPDATE_TOKEN:-}}"

if [ -z "$ACCOUNT" ] || [ -z "$SERVER_URL" ]; then
    echo "用法: bash scripts/douyin_relogin.sh <account> <server_url> [update_token]"
    echo ""
    echo "参数:"
    echo "  account       抖音账号别名（如 myaccount）"
    echo "  server_url    服务器 API 地址"
    echo "                (如 http://12.34.56.78:8080/api/v1/douyin/update-cookie)"
    echo "  update_token  可选的认证令牌（对应服务器 DOUYIN_UPDATE_TOKEN 环境变量）"
    echo ""
    echo "示例:"
    echo "  bash scripts/douyin_relogin.sh myaccount http://12.34.56.78:8080/api/v1/douyin/update-cookie mytoken"
    exit 1
fi

echo "==========================================="
echo "  抖音重新登录 + 远程推送"
echo "==========================================="
echo ""
echo "  账号:     $ACCOUNT"
echo "  服务器:   $SERVER_URL"

if [ -n "$UPDATE_TOKEN" ]; then
    echo "  认证:     已设置 update_token"
else
    echo "  认证:     未设置（服务器可能不需要 token）"
fi
echo ""

# ---------- Step 1: 检查依赖 ----------

if ! command -v sau &>/dev/null; then
    echo "📦 安装 social-auto-upload..."
    pip install git+https://github.com/dreammis/social-auto-upload.git
fi

# ---------- Step 2: 本地登录 ----------

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  🔐 即将打开浏览器窗口"
echo "  📱 请用抖音 App 扫描屏幕上的二维码"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""

sau douyin login --account "$ACCOUNT" --headless

# ---------- Step 3: 查找 cookie 文件 ----------

COOKIE_FILE=""
SEARCH_DIRS=(
    "cookies"
    "$HOME/.sau/cookies"
    "$(find /tmp -name "douyin_${ACCOUNT}.json" 2>/dev/null | head -1)"
)

# social-auto-upload 的 BASE_DIR 在本地通常是其源码目录
SAU_DIR=$(python3 -c "import pathlib; print(pathlib.Path(__file__).parent.parent.resolve())" 2>/dev/null || echo ".")
if [ -d "$SAU_DIR" ]; then
    SEARCH_DIRS+=("$SAU_DIR/cookies")
fi

# 全局搜索
COOKIE_FILE=$(find . ~ -name "douyin_${ACCOUNT}.json" -not -path "*/node_modules/*" -not -path "*/.Trash/*" 2>/dev/null | head -1)

if [ -z "$COOKIE_FILE" ] || [ ! -f "$COOKIE_FILE" ]; then
    echo ""
    echo "❌ 找不到 cookie 文件: douyin_${ACCOUNT}.json"
    echo "   请确认登录是否成功。尝试手动查找:"
    echo "   find . ~ -name 'douyin_*.json' 2>/dev/null"
    exit 1
fi

echo ""
echo "✅ 找到 cookie: $COOKIE_FILE"

# ---------- Step 4: Base64 编码 ----------

COOKIE_B64=$(base64 < "$COOKIE_FILE" | tr -d '\n')
echo "   Cookie 大小: $(wc -c < "$COOKIE_FILE") bytes"

# ---------- Step 5: 推送到服务器 ----------

echo ""
echo "📤 推送新 cookie 到服务器: $SERVER_URL"

# 构建 JSON payload
PAYLOAD=$(python3 -c "
import json
print(json.dumps({
    'account': '$ACCOUNT',
    'cookie_base64': '$COOKIE_B64',
    'update_token': '$UPDATE_TOKEN',
}))
")

HTTP_CODE=$(curl -s -o /tmp/douyin_push_response.txt -w "%{http_code}" \
    -X POST "$SERVER_URL" \
    -H "Content-Type: application/json" \
    -d "$PAYLOAD" \
    --connect-timeout 10 --max-time 30)

RESPONSE=$(cat /tmp/douyin_push_response.txt)
rm -f /tmp/douyin_push_response.txt

if [ "$HTTP_CODE" = "200" ]; then
    # 检查响应中的 ok 字段
    OK=$(echo "$RESPONSE" | python3 -c "import sys,json; data=json.load(sys.stdin); print(data.get('data',{}).get('ok',False))" 2>/dev/null || echo "unknown")
    
    if [ "$OK" = "True" ]; then
        echo "✅ 推送成功！新 cookie 已验证有效"
    else
        echo "⚠️  Cookie 已推送但验证未通过"
        echo "   响应: $RESPONSE"
        echo "   可能原因: cookie 登录不完整，请重试"
    fi
elif [ "$HTTP_CODE" = "403" ]; then
    echo "❌ 认证失败 (HTTP 403)"
    echo "   请检查 update_token 是否与服务器 DOUYIN_UPDATE_TOKEN 一致"
    echo "   用法: bash scripts/douyin_relogin.sh $ACCOUNT $SERVER_URL <token>"
elif [ "$HTTP_CODE" = "000" ]; then
    echo "❌ 无法连接到服务器: $SERVER_URL"
    echo "   请检查:"
    echo "   1. 服务器地址是否正确"
    echo "   2. 防火墙是否开放了对应端口"
    echo "   3. 服务器是否在运行"
else
    echo "❌ 推送失败 (HTTP $HTTP_CODE)"
    echo "   $RESPONSE"
fi

# ---------- Step 6: 本地提示 ----------

echo ""
echo "==========================================="
echo "  ✅ 重新登录流程完成"
echo "==========================================="
echo ""
echo "如果推送成功，服务器已自动使用新 cookie，无需重启。"
echo ""
echo "如果推送失败，手动复制 cookie 文件:"
echo "  scp $COOKIE_FILE user@server:/path/to/storage/social_cookies/"
echo ""
echo "验证服务器 cookie 状态:"
echo "  curl ${SERVER_URL%/update-cookie} | python3 -m json.tool"
