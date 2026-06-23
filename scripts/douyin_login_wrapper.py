#!/usr/bin/env python3
"""
抖音登录包装器 - 带超时 + 自动查找 cookie 文件

用法：python scripts/douyin_login_wrapper.py [account_name] [timeout_seconds]
默认：account=default, timeout=180秒
"""

import subprocess
import sys
import os
import time
import glob
import shutil
from pathlib import Path

ACCOUNT = sys.argv[1] if len(sys.argv) > 1 else "default"
TIMEOUT = int(sys.argv[2]) if len(sys.argv) > 2 else 180

# 项目相关目录
PROJ_ROOT = Path(__file__).parent.parent
TARGET_COOKIES_DIR = PROJ_ROOT / "storage" / "social_cookies"
VENV_PYTHON = PROJ_ROOT / ".venv" / "bin" / "python"

# 可能生成 cookie 的位置
POSSIBLE_COOKIE_DIRS = [
    TARGET_COOKIES_DIR,
    PROJ_ROOT / ".venv" / "lib" / "python3.11" / "site-packages" / "cookies",
    PROJ_ROOT / "cookies",
]

# 构建命令
cmd = [
    str(PROJ_ROOT / ".venv" / "bin" / "sau"),
    "douyin", "login",
    "--account", ACCOUNT,
    "--headed",  # 可见浏览器，方便确认登录状态
    # "--debug",
]

print(f"⏳ 启动抖音登录 (账号: {ACCOUNT}, 超时: {TIMEOUT}s)")
print(f"   命令: {' '.join(cmd)}")
print(f"   请在弹出的浏览器中扫码...")
print()

start = time.time()
proc = None
timed_out = False

try:
    proc = subprocess.Popen(cmd)
    proc.wait(timeout=TIMEOUT)
    print(f"\n✅ 登录流程正常结束 (耗时 {time.time()-start:.0f}s)")
except subprocess.TimeoutExpired:
    timed_out = True
    print(f"\n⏰ 超时 ({TIMEOUT}s)，终止登录进程...")
    proc.kill()
    proc.wait(timeout=5)
except KeyboardInterrupt:
    print(f"\n🛑 用户中断")
    if proc:
        proc.kill()
    sys.exit(1)

print(f"\n🔍 搜索 cookie 文件 (douyin_{ACCOUNT}.json)...")

found = []
for d in POSSIBLE_COOKIE_DIRS:
    pattern = str(Path(d) / f"douyin_{ACCOUNT}.json")
    matches = glob.glob(pattern)
    if not matches:
        # Try recursive search
        for f in Path(d).rglob(f"douyin_{ACCOUNT}.json") if os.path.isdir(d) else []:
            matches.append(str(f))
    for m in matches:
        if os.path.getsize(m) > 10:  # Not empty file
            found.append(m)
            print(f"   发现: {m} ({os.path.getsize(m)} bytes)")

# Broader search if not found
if not found:
    print("   在预期位置未找到，扩大搜索范围...")
    search_dirs = [
        str(PROJ_ROOT / "storage"),
        str(PROJ_ROOT / ".venv" / "lib"),
        os.path.expanduser("~/.cache"),
        "/tmp",
    ]
    for d in search_dirs:
        if not os.path.isdir(d):
            continue
        for root, dirs, files in os.walk(d):
            for f in files:
                if f == f"douyin_{ACCOUNT}.json" and os.path.getsize(os.path.join(root, f)) > 10:
                    p = os.path.join(root, f)
                    found.append(p)
                    print(f"   发现: {p} ({os.path.getsize(p)} bytes)")

if not found:
    print(f"\n❌ 未找到 cookie 文件")
    print(f"   可能原因：")
    print(f"   1. 扫码未完成（请确认手机上已确认登录）")
    print(f"   2. 抖音风控拦截（尝试换网络或稍后重试）")
    print(f"   3. 浏览器被检测（尝试添加 --headed 可见模式）")
    print(f"\n   重试命令:")
    print(f"   python scripts/douyin_login_wrapper.py {ACCOUNT} {TIMEOUT}")
    sys.exit(1)

# Copy cookie to target directory
best = found[0]
os.makedirs(TARGET_COOKIES_DIR, exist_ok=True)
target = TARGET_COOKIES_DIR / f"douyin_{ACCOUNT}.json"
shutil.copy2(best, target)
print(f"\n✅ Cookie 已复制到: {target}")

# Verify with health check
print(f"\n🔬 验证 cookie 有效性...")
time.sleep(2)
result = subprocess.run(
    [
        str(VENV_PYTHON), "-c",
        f"""
import sys
sys.path.insert(0, '{PROJ_ROOT}')
from app.services.social_upload import social_upload_service
r = social_upload_service.check_account('douyin', '{ACCOUNT}')
print('验证结果:', '✅ 有效' if r.get('success') else '❌ 无效')
if not r.get('success'):
    print('错误信息:', r.get('stderr', '')[:200])
"""
    ],
    capture_output=True, text=True, timeout=30
)
print(result.stdout)
if result.stderr:
    print(f"⚠️ {result.stderr[:200]}")

print("\n完成！可以运行以下命令测试视频生成+自动上传：")
print(f"  curl -X POST http://127.0.0.1:8080/api/v1/videos \\")
print(f"    -H 'Content-Type: application/json' \\")
print(f'    -d \'{{"video_subject":"测试视频","video_source":"pexels","video_aspect":"portrait","video_language":"zh-CN","paragraph_number":1,"video_count":1}}\'')
