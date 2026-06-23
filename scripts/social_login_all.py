#!/usr/bin/env python3
"""
统一社媒登录脚本 — 所有平台一键登录

用法:
  python scripts/social_login_all.py <platform> [account] [timeout]
  python scripts/social_login_all.py all              # 登录所有启用平台
  python scripts/social_login_all.py douyin 59388536786 180
  python scripts/social_login_all.py bilibili myaccount 120

支持平台: douyin, kuaishou, xiaohongshu, bilibili, youtube, tencent
"""

import subprocess
import sys
import os
import time
import glob
import shutil
import json
from pathlib import Path

PROJ_ROOT = Path(__file__).parent.parent
TARGET_COOKIES_DIR = PROJ_ROOT / "storage" / "social_cookies"
SAU_BIN = PROJ_ROOT / ".venv" / "bin" / "sau"
CONFIG_FILE = PROJ_ROOT / "config.toml"

PLATFORM_LABELS = {
    "douyin": "抖音",
    "kuaishou": "快手",
    "xiaohongshu": "小红书",
    "bilibili": "B站",
    "youtube": "YouTube",
    "tencent": "微信视频号",
}

# B站使用 biliup，登录方式不同
INTERACTIVE_PLATFORMS = {"bilibili"}


def load_enabled_platforms() -> dict:
    """从 config.toml 读取已启用的平台和账号名"""
    try:
        import tomllib
    except ImportError:
        import tomli as tomllib

    with open(CONFIG_FILE, "rb") as f:
        cfg = tomllib.load(f)

    social = cfg.get("social_upload", {})
    result = {}
    for platform in PLATFORM_LABELS:
        pcfg = social.get(platform, {})
        if pcfg.get("enabled") and pcfg.get("account"):
            result[platform] = pcfg["account"]
    return result


def find_cookie_file(platform: str, account: str) -> str | None:
    """在可能的位置搜索 cookie 文件"""
    patterns = [
        TARGET_COOKIES_DIR / f"{platform}_{account}.json",
        PROJ_ROOT / ".venv" / "lib" / "python3.11" / "site-packages" / "cookies" / f"{platform}_{account}.json",
        PROJ_ROOT / "cookies" / f"{platform}_{account}.json",
    ]
    for p in patterns:
        if p.exists() and p.stat().st_size > 10:
            return str(p)

    # 递归搜索
    for d in [TARGET_COOKIES_DIR, PROJ_ROOT / ".venv" / "lib"]:
        if not d.exists():
            continue
        for f in d.rglob(f"{platform}_{account}.json"):
            if f.stat().st_size > 10:
                return str(f)
    return None


def login_platform(platform: str, account: str, timeout: int = 180) -> bool:
    """登录单个平台"""
    label = PLATFORM_LABELS.get(platform, platform)
    print(f"\n{'='*50}")
    print(f"📱 登录 {label} (账号: {account}, 超时: {timeout}s)")
    print(f"{'='*50}")

    if platform in INTERACTIVE_PLATFORMS:
        # B站使用 biliup login，需要交互式终端
        print(f"⚠️  {label}使用 biliup 登录，需要交互式终端")
        print(f"   请手动执行: .venv/bin/biliup login")
        return False

    cmd = [str(SAU_BIN), platform, "login", "--account", account, "--headed"]
    print(f"   命令: {' '.join(cmd)}")
    print(f"   请在弹出的浏览器中扫码...")

    start = time.time()
    try:
        proc = subprocess.Popen(cmd)
        proc.wait(timeout=timeout)
        elapsed = time.time() - start
        print(f"✅ {label}登录流程结束 ({elapsed:.0f}s)")
    except subprocess.TimeoutExpired:
        print(f"⏰ {label}登录超时 ({timeout}s)")
        proc.kill()
        proc.wait(timeout=5)
    except KeyboardInterrupt:
        print(f"🛑 {label}登录被中断")
        proc.kill()
        return False

    # 查找 cookie
    cookie = find_cookie_file(platform, account)
    if not cookie:
        print(f"❌ {label}未找到 cookie 文件，登录可能未成功")
        return False

    # 复制到目标目录
    os.makedirs(TARGET_COOKIES_DIR, exist_ok=True)
    target = TARGET_COOKIES_DIR / f"{platform}_{account}.json"
    if cookie != str(target):
        shutil.copy2(cookie, target)
    print(f"✅ {label}cookie 已保存: {target}")
    return True


def main():
    if len(sys.argv) < 2:
        print("用法: python scripts/social_login_all.py <platform|all> [account] [timeout]")
        print(f"平台: {', '.join(PLATFORM_LABELS.keys())}")
        print("\n已启用平台:")
        enabled = load_enabled_platforms()
        if not enabled:
            print("  (无，请在 config.toml 中启用)")
        for p, a in enabled.items():
            print(f"  {p}: account={a}")
        sys.exit(1)

    target = sys.argv[1]

    if target == "all":
        # 登录所有启用平台
        enabled = load_enabled_platforms()
        if not enabled:
            print("❌ config.toml 中没有启用的平台")
            sys.exit(1)

        print(f"📋 将登录 {len(enabled)} 个平台: {', '.join(enabled.keys())}")
        results = {}
        for platform, account in enabled.items():
            timeout = int(sys.argv[2]) if len(sys.argv) > 2 else 180
            results[platform] = login_platform(platform, account, timeout)

        # 汇总
        print(f"\n{'='*50}")
        print("📊 登录结果汇总")
        print(f"{'='*50}")
        for p, ok in results.items():
            status = "✅ 成功" if ok else "❌ 失败"
            print(f"  {PLATFORM_LABELS.get(p, p)}: {status}")

        success_count = sum(1 for ok in results.values() if ok)
        print(f"\n总计: {success_count}/{len(results)} 成功")

    else:
        # 登录单个平台
        platform = target
        if platform not in PLATFORM_LABELS:
            print(f"❌ 未知平台: {platform}")
            print(f"支持: {', '.join(PLATFORM_LABELS.keys())}")
            sys.exit(1)

        account = sys.argv[2] if len(sys.argv) > 2 else "default"
        timeout = int(sys.argv[3]) if len(sys.argv) > 3 else 180

        ok = login_platform(platform, account, timeout)
        sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
