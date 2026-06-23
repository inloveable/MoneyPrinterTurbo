"""
social-auto-upload integration for auto-posting generated videos to social media platforms.

Platforms supported:
- 抖音 (Douyin)
- 快手 (Kuaishou)
- 小红书 (XiaoHongShu)
- B站 (Bilibili) via biliup
- YouTube
- 微信视频号 (Tencent/Shipinhao)

Architecture:
- Uses dreammis/social-auto-upload's ``sau`` CLI via subprocess
- Cookies persisted at <SAU_REPO_DIR>/cookies/<platform>_<account>.json
- Headless mode by default, suitable for Docker/cloud deployment

Setup flow:
1. One-time: ``sau <platform> login --account <name>`` (interactive QR scan)
2. Ongoing:  video generated → this service calls ``sau <platform> upload-video ...``
"""

import os
import subprocess
import shutil
import pathlib
import sys
from typing import Dict, List, Optional

from loguru import logger

from app.config import config as app_config

# ---------- SAU paths ----------
# Docker: SAU_VENV/SAU_REPO_DIR env vars point to /opt/social-auto-upload
# Local:  auto-detect from current python environment

_SAU_VENV = os.environ.get("SAU_VENV", "")
_SAU_REPO_DIR = os.environ.get("SAU_REPO_DIR", "")
_SAU_COOKIES_DIR = os.environ.get(
    "SAU_COOKIES_DIR",
    os.path.join(_SAU_REPO_DIR, "cookies") if _SAU_REPO_DIR else ""
)

# Detect local paths when not running in Docker
_IS_DOCKER = os.path.exists("/.dockerenv") or os.environ.get("SAU_REPO_DIR", "")
if not _SAU_VENV:
    # Use current python's prefix as venv (works for both local venv and system)
    _SAU_VENV = sys.prefix
if not _SAU_REPO_DIR:
    # Find social_auto_upload package location on disk
    try:
        import social_auto_upload
        _SAU_REPO_DIR = str(pathlib.Path(social_auto_upload.__file__).parent.parent)
    except ImportError:
        pass
if not _SAU_COOKIES_DIR:
    # Local: use storage/social_cookies in project root
    _proj_root = str(pathlib.Path(__file__).parent.parent.parent)
    _SAU_COOKIES_DIR = os.path.join(_proj_root, "storage", "social_cookies")

logger.info(f"social_upload paths: venv={_SAU_VENV}, repo={_SAU_REPO_DIR}, cookies={_SAU_COOKIES_DIR}")

# Platforms we support (those with CLI + headless support)
_SUPPORTED_PLATFORMS = frozenset(
    {"douyin", "kuaishou", "xiaohongshu", "bilibili", "youtube", "tencent"}
)

# Platforms that require interactive terminal for login (can't headless-login)
_INTERACTIVE_LOGIN = frozenset({"bilibili"})


def _find_sau_python() -> Optional[str]:
    """Find the Python interpreter for social-auto-upload's venv."""
    for name in ("python", "python3"):
        candidate = os.path.join(_SAU_VENV, "bin", name)
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def _find_sau_cli() -> Optional[str]:
    """Find ``sau`` CLI entry point."""
    sau_bin = os.path.join(_SAU_VENV, "bin", "sau")
    if os.path.isfile(sau_bin) and os.access(sau_bin, os.X_OK):
        return sau_bin
    sau_sys = shutil.which("sau")
    if sau_sys:
        return sau_sys
    return None


def _is_sau_available() -> bool:
    """Check whether social-auto-upload CLI is reachable."""
    return _find_sau_cli() is not None


# ---------- service ----------


class SocialUploadService:
    """
    Wrapper around social-auto-upload's ``sau`` CLI for automated video cross-posting.

    Reading config from ``[social_upload]`` section in config.toml.
    """

    def __init__(self):
        self._cfg = app_config._cfg.get("social_upload", {})
        self._enabled = self._cfg.get("enabled", False)
        self._auto_upload = self._cfg.get("auto_upload", False)
        self._default_tags = self._cfg.get("default_tags", "")
        self._headless = self._cfg.get("headless", True)
        self._youtube_proxy = self._cfg.get("youtube_proxy", "")

    # -- properties --

    @property
    def auto_upload(self) -> bool:
        """Whether auto-upload after video generation is enabled."""
        return self._enabled and self._auto_upload

    @property
    def is_configured(self) -> bool:
        """Master switch is on."""
        return self._enabled

    @property
    def is_available(self) -> bool:
        return _is_sau_available()

    # -- config helpers --

    def _get_platform_cfg(self, platform: str) -> dict:
        """Return per-platform config sub-table (empty dict if missing)."""
        return self._cfg.get(platform, {})

    def _get_enabled_platforms(self) -> List[str]:
        """Return list of platforms that are both enabled and have an account set."""
        platforms = []
        reserved = {"enabled", "auto_upload", "default_tags", "headless", "account_dir", "youtube_proxy"}
        for key, val in self._cfg.items():
            if key in reserved:
                continue
            if isinstance(val, dict) and val.get("enabled") and val.get("account"):
                platforms.append(key)
        return platforms

    # -- environment --

    def _build_env(self) -> dict:
        """Build environment dict for the ``sau`` subprocess."""
        env = os.environ.copy()
        env.setdefault("SAU_CHROME_HEADLESS", str(self._headless).lower())
        if self._youtube_proxy:
            env["SAU_YT_PROXY"] = self._youtube_proxy
        return env

    # -- subprocess runner --

    def _run_sau(self, args: List[str], timeout: int = 600, env: dict = None) -> Dict:
        """
        Run a ``sau`` command and return a structured result dict.

        Returns
        -------
        dict
            Keys: ``success``, ``stdout``, ``stderr``, ``returncode``, ``error``.
        """
        python = _find_sau_python()
        sau = _find_sau_cli()

        if sau:
            cmd = [sau] + args
        elif python:
            cmd = [python, os.path.join(_SAU_REPO_DIR, "sau_cli.py")] + args
        else:
            return {"success": False, "error": "sau CLI not found – is social-auto-upload installed?", "returncode": -1}

        logger.info(f"[sau] running: {' '.join(cmd)}")

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=env or self._build_env(),
            )
        except subprocess.TimeoutExpired:
            logger.error(f"[sau] timed out ({timeout}s): {' '.join(cmd)}")
            return {"success": False, "error": f"Timeout after {timeout}s", "returncode": -1}
        except Exception as exc:
            logger.error(f"[sau] unexpected error: {exc}")
            return {"success": False, "error": str(exc), "returncode": -1}

        stdout = result.stdout.strip()
        stderr = result.stderr.strip()

        if result.returncode == 0:
            logger.success(f"[sau] ok: {stdout[:300]}")
            return {"success": True, "stdout": stdout, "stderr": stderr, "returncode": 0}

        logger.warning(f"[sau] failed (rc={result.returncode}): {stderr[:500]}")
        return {"success": False, "stdout": stdout, "stderr": stderr, "returncode": result.returncode}

    # -- upload --

    def upload_video(
        self,
        platform: str,
        account: str,
        video_path: str,
        title: str,
        desc: str = "",
        tags: str = "",
        **kwargs,
    ) -> Dict:
        """
        Upload a video to *one* platform.

        Parameters
        ----------
        platform : str
            One of douyin/kuaishou/xiaohongshu/bilibili/youtube/tencent.
        account : str
            Account alias used during login.
        video_path : str
            Absolute path to the mp4 file.
        title : str
            Video title (required by every platform).
        desc : str
            Description (Bilibili requires it).
        tags : str
            Comma-separated tags.
        **kwargs
            Platform-specific overrides: ``tid``, ``visibility``, ``playlist``.

        Returns
        -------
        dict
            Result dict with ``platform`` / ``account`` / ``video_path`` injected.
        """
        if not self.is_configured:
            return {"success": False, "error": "social_upload.enabled=false", "platform": platform}
        if not self.is_available:
            return {"success": False, "error": "sau CLI not reachable", "platform": platform}
        if not os.path.isfile(video_path):
            return {"success": False, "error": f"video file not found: {video_path}", "platform": platform}
        if platform not in _SUPPORTED_PLATFORMS:
            return {"success": False, "error": f"unsupported platform: {platform}", "platform": platform}

        all_tags = self._merge_tags(tags)
        args = self._build_upload_args(platform, account, video_path, title, desc, all_tags, **kwargs)
        result = self._run_sau(args)
        result["platform"] = platform
        result["account"] = account
        result["video_path"] = video_path
        return result

    def upload_to_all_enabled(self, video_path: str, title: str, desc: str = "", tags: str = "", **kwargs) -> List[Dict]:
        """
        Upload a video to **every** enabled platform in config.

        Returns
        -------
        list[dict]
            One result dict per platform.
        """
        results = []
        for platform in self._get_enabled_platforms():
            cfg = self._get_platform_cfg(platform)
            account = cfg.get("account", "")

            # Merge per-platform extra args from config
            platform_kwargs: dict = dict(kwargs)
            if platform == "bilibili":
                platform_kwargs.setdefault("tid", cfg.get("tid", 249))
            elif platform == "youtube":
                if cfg.get("visibility"):
                    platform_kwargs.setdefault("visibility", cfg["visibility"])
                if cfg.get("playlist"):
                    platform_kwargs.setdefault("playlist", cfg["playlist"])

            results.append(
                self.upload_video(
                    platform=platform,
                    account=account,
                    video_path=video_path,
                    title=title,
                    desc=desc,
                    tags=tags,
                    **platform_kwargs,
                )
            )
        return results

    # -- arg builders --

    def _build_upload_args(self, platform: str, account: str, video_path: str, title: str, desc: str, tags: str, **kwargs) -> List[str]:
        """Build ``sau`` args list for an upload-video command."""
        args = [platform, "upload-video", "--account", account, "--file", video_path, "--title", title]

        # description
        if platform == "bilibili":
            args.extend(["--desc", desc or title])  # B站 desc 必填
        elif desc:
            args.extend(["--desc", desc])

        # tags (小红书最多10个)
        if tags:
            if platform == "xiaohongshu":
                tag_list = [t.strip() for t in tags.split(",") if t.strip()][:10]
                if tag_list:
                    args.extend(["--tags", ",".join(tag_list)])
            elif platform != "bilibili":  # B站 tags 可选，via kwargs
                args.extend(["--tags", tags])

        # B站 tid (required)
        if platform == "bilibili":
            args.extend(["--tid", str(kwargs.get("tid", 249))])

        # YouTube extras
        if platform == "youtube":
            if kwargs.get("visibility"):
                args.extend(["--visibility", kwargs["visibility"]])
            if kwargs.get("playlist"):
                args.extend(["--playlist", kwargs["playlist"]])

        # headless (skip for bilibili which uses biliup, no browser)
        if platform not in ("bilibili",):
            args.append("--headless")

        return args

    def _merge_tags(self, tags: str) -> str:
        """Merge user-supplied tags with configured default tags (user tags first, dedup)."""
        user = [t.strip() for t in tags.split(",") if t.strip()]
        defaults = [t.strip() for t in self._default_tags.split(",") if t.strip()]
        seen = set()
        merged = []
        for t in user + defaults:
            if t not in seen:
                seen.add(t)
                merged.append(t)
        return ",".join(merged)

    # -- account management --

    def login(self, platform: str, account: str) -> Dict:
        """
        Run platform login to create/refresh cookie.

        .. note::
            Login opens a browser (QR scan). On a cloud server you may want to login
            locally and copy the cookie file instead. Use ``scripts/social_login.sh``.

        Bilibili login always requires an interactive terminal.
        """
        if not self.is_available:
            return {"success": False, "error": "sau CLI not available"}
        if platform in _INTERACTIVE_LOGIN:
            return {
                "success": False,
                "error": f"{platform} login requires interactive terminal. Run 'sau {platform} login --account {account}' in a terminal.",
            }

        args = [platform, "login", "--account", account]
        if platform not in _INTERACTIVE_LOGIN:
            args.append("--headless")
        return self._run_sau(args, timeout=300)

    def check_account(self, platform: str, account: str) -> Dict:
        """Check whether a platform account cookie is valid."""
        if not self.is_available:
            return {"success": False, "error": "sau CLI not available"}

        args = [platform, "check", "--account", account]
        # Note: --headless is NOT valid for the 'check' subcommand
        return self._run_sau(args, timeout=60)

    def check_all_accounts(self) -> Dict[str, Dict]:
        """Check validity of every configured account."""
        results = {}
        for platform in self._get_enabled_platforms():
            cfg = self._get_platform_cfg(platform)
            account = cfg.get("account", "")
            results[platform] = self.check_account(platform, account)
        return results

    def get_account_file_path(self, platform: str, account: str) -> str:
        """Expected cookie file path for a platform account."""
        return os.path.join(_SAU_COOKIES_DIR, f"{platform}_{account}.json")


    # -- douyin-specific: health check & notification --

    def douyin_health_check(self) -> Dict:
        """
        检查抖音 cookie 是否有效，并在过期时发送通知。

        供定时任务（crontab / CodeBuddy automation）调用。
        返回上次健康检查的结果缓存。
        """
        cfg = self._get_platform_cfg("douyin")
        if not cfg.get("enabled"):
            return {"ok": True, "status": "disabled", "message": "抖音平台未启用"}

        account = cfg.get("account", "")
        cookie_file = self.get_account_file_path("douyin", account)

        if not os.path.isfile(cookie_file):
            self._notify_cookie_expired("douyin", account, reason="cookie 文件丢失")
            return {"ok": False, "status": "missing", "message": f"Cookie 文件不存在: {cookie_file}", "cookie_file": cookie_file}

        # 检查 cookie 文件年龄
        import time
        cookie_age_days = (time.time() - os.path.getmtime(cookie_file)) / 86400.0

        # 执行有效性检查
        result = self.check_account("douyin", account)

        if not result.get("success"):
            self._notify_cookie_expired("douyin", account, reason=f"cookie 验证失败 (age={cookie_age_days:.1f}d)")
            return {
                "ok": False,
                "status": "expired",
                "message": f"Cookie 已过期 (已使用 {cookie_age_days:.1f} 天)，需要重新登录",
                "cookie_age_days": round(cookie_age_days, 1),
                "cookie_file": cookie_file,
                "detail": result.get("stderr", ""),
            }

        # Cookie 有效但快过期（>5 天），提前预警
        if cookie_age_days > 5:
            logger.warning(f"抖音 cookie 已使用 {cookie_age_days:.1f} 天，即将过期，建议尽快重新登录")
            self._notify_cookie_warning("douyin", account, cookie_age_days)

        return {
            "ok": True,
            "status": "healthy",
            "message": f"Cookie 有效 (已使用 {cookie_age_days:.1f} 天)",
            "cookie_age_days": round(cookie_age_days, 1),
        }

    def _notify_cookie_expired(self, platform: str, account: str, reason: str):
        """发送 cookie 过期告警通知。"""
        msg = (
            f"⚠️ MoneyPrinter 抖音 Cookie 已过期\n"
            f"平台: {platform}\n"
            f"账号: {account}\n"
            f"原因: {reason}\n"
            f"操作: 请重新运行登录脚本\n"
            f"  bash scripts/douyin_login.sh {account}"
        )
        logger.warning(msg)
        self._send_webhook(msg)

    def _notify_cookie_warning(self, platform: str, account: str, age_days: float):
        """发送 cookie 即将过期预警通知。"""
        msg = (
            f"⏰ MoneyPrinter 抖音 Cookie 即将过期\n"
            f"平台: {platform}\n"
            f"账号: {account}\n"
            f"已使用: {age_days:.1f} 天\n"
            f"操作: 建议尽快重新登录\n"
            f"  bash scripts/douyin_login.sh {account}"
        )
        logger.warning(msg)
        self._send_webhook(msg)

    def _send_webhook(self, message: str):
        """向配置的 webhook URL 发送通知消息（企业微信/钉钉/飞书/自定义）。"""
        webhook = os.environ.get("NOTIFY_WEBHOOK", "")
        if not webhook:
            return

        try:
            import requests
            import json

            # 通用 webhook 格式 (适配企业微信机器人)
            payload = {
                "msgtype": "text",
                "text": {"content": message},
            }
            resp = requests.post(webhook, json=payload, timeout=10)
            if resp.status_code == 200:
                logger.info(f"Webhook 通知已发送: {webhook[:50]}...")
            else:
                logger.warning(f"Webhook 发送失败: HTTP {resp.status_code}")
        except Exception as e:
            logger.warning(f"Webhook 发送异常: {e}")


    # -- generic: per-platform health check + daily summary --

    _PLATFORM_LABELS = {
        "douyin": "抖音",
        "kuaishou": "快手",
        "xiaohongshu": "小红书",
        "bilibili": "B站",
        "youtube": "YouTube",
        "tencent": "微信视频号",
    }

    def platform_health_check(self, platform: str) -> Dict:
        """Generic health check for any platform."""
        label = self._PLATFORM_LABELS.get(platform, platform)
        cfg = self._get_platform_cfg(platform)

        if not cfg.get("enabled"):
            return {"platform": platform, "label": label, "ok": True, "status": "disabled", "message": f"{label}未启用"}

        account = cfg.get("account", "")
        if not account:
            return {"platform": platform, "label": label, "ok": False, "status": "no_account", "message": f"{label}未配置账号"}

        cookie_file = self.get_account_file_path(platform, account)

        if not os.path.isfile(cookie_file):
            return {"platform": platform, "label": label, "ok": False, "status": "missing", "message": f"Cookie不存在", "cookie_file": cookie_file}

        import time
        cookie_age_days = (time.time() - os.path.getmtime(cookie_file)) / 86400.0

        result = self.check_account(platform, account)

        if not result.get("success"):
            return {
                "platform": platform, "label": label, "ok": False, "status": "expired",
                "message": f"{label}Cookie已过期 ({cookie_age_days:.0f}d)",
                "cookie_age_days": round(cookie_age_days, 1), "cookie_file": cookie_file,
            }

        status = "healthy"
        warning = None
        if cookie_age_days > 5:
            status = "warning"
            warning = f"{label}Cookie已使用{cookie_age_days:.0f}天，即将过期"

        return {
            "platform": platform, "label": label, "ok": True, "status": status,
            "message": f"{label}正常 ({cookie_age_days:.0f}d)",
            "cookie_age_days": round(cookie_age_days, 1),
            "warning": warning,
        }

    def health_check_all(self) -> List[Dict]:
        """Check health of all enabled platforms."""
        results = []
        for platform in _SUPPORTED_PLATFORMS:
            results.append(self.platform_health_check(platform))
        return results

    def daily_summary(self) -> Dict:
        """
        每日摘要：一次调用查看所有状态。

        Returns:
            {
                "date": "2026-06-23",
                "summary": "✅ 全部正常",
                "healthy": int, "warning": int, "error": int,
                "details": [{platform, label, status, message, ...}]
            }
        """
        import time
        results = self.health_check_all()

        healthy_count = sum(1 for r in results if r["status"] in ("healthy", "disabled"))
        warning_count = sum(1 for r in results if r["status"] == "warning")
        error_count = sum(1 for r in results if r["status"] in ("expired", "missing", "no_account"))

        if error_count:
            summary = f"❌ {error_count}个平台异常"
        elif warning_count:
            summary = f"⚠️ {warning_count}个平台即将过期"
        else:
            summary = "✅ 全部正常"

        # 只通知有问题的平台
        for r in results:
            if r["status"] == "expired":
                self._notify_cookie_expired(r["platform"], self._get_platform_cfg(r["platform"]).get("account", ""), reason=r["message"])
            elif r["status"] == "warning":
                self._notify_cookie_warning(r["platform"], self._get_platform_cfg(r["platform"]).get("account", ""), r.get("cookie_age_days", 0))

        return {
            "date": time.strftime("%Y-%m-%d %H:%M"),
            "summary": summary,
            "healthy": healthy_count,
            "warning": warning_count,
            "error": error_count,
            "total": len(results),
            "details": results,
        }


# ---------- singleton ----------

social_upload_service = SocialUploadService()


def cross_post_social(video_path: str, title: str, desc: str = "", tags: str = "") -> List[Dict]:
    """Convenience: upload a video to all enabled social platforms."""
    return social_upload_service.upload_to_all_enabled(video_path, title, desc, tags)


def douyin_health() -> Dict:
    """Check douyin cookie health. Call this from cron/automation."""
    return social_upload_service.platform_health_check("douyin")


def all_platforms_health() -> List[Dict]:
    """Check health of all enabled platforms."""
    return social_upload_service.health_check_all()


def daily_summary() -> Dict:
    """One-call daily summary of all platforms."""
    return social_upload_service.daily_summary()


def is_social_configured() -> bool:
    """Both enabled in config AND sau CLI reachable."""
    return social_upload_service.is_configured and social_upload_service.is_available
