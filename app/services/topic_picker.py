"""
Topic Picker — 自动选题服务

基于 media-skills/news-skill 的 RSS 聚合 + LLM 评分筛选机制。
整合进 MoneyPrinterTurbo，用项目自带的 LLM (DeepSeek) 替代外部 LLM 调用。

工作流:
1. fetch_rss.py → 抓取近 48h RSS 文章
2. LLM 评分筛选 (4 维度加权 + 动态阈值) → 选出 Top N 选题
3. 输出选题列表，供 task.py 直接用作 video_subject

完全自动化：定时抓取 → 自动评分 → 选出最佳选题 → 生成视频 → 上传抖音
"""

import asyncio
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional

from loguru import logger

from app.services.llm import _generate_response as llm_call
from app.config import config as app_config

# --- news-skill 路径 ---
_NEWS_SKILL_DIR = Path(__file__).parent / "news_skill"
_SCRIPTS_DIR = _NEWS_SKILL_DIR / "scripts"
_DATA_DIR = _NEWS_SKILL_DIR / "data"
_DIGESTS_DIR = _DATA_DIR / "digests"
_SOURCES_FILE = _NEWS_SKILL_DIR / "references" / "sources.json"

# 确保 scripts 目录可 import
sys.path.insert(0, str(_SCRIPTS_DIR))

from fetch_digest_config import load_sources_config
from fetcher import fetch_all
from dedup import filter_seen, mark_as_seen

# 默认参数（与 sources.json 保持一致）
DEFAULT_TIME_WINDOW = 48  # 小时
DEFAULT_MAX_PER_SOURCE = 5
DEFAULT_GLOBAL_MAX = 40
DEFAULT_TOP_PICKS = 3
DEFAULT_BASE_THRESHOLD = 3.0

# 分类定义
CATEGORIES = [
    {"id": "AI前沿", "display_name": "AI 前沿", "icon": "🤖"},
    {"id": "开发与工程", "display_name": "开发与工程", "icon": "🛠️"},
    {"id": "大厂动态", "display_name": "大厂动态", "icon": "🏭"},
    {"id": "产品与行业", "display_name": "产品与行业", "icon": "📦"},
]


def _ensure_dirs():
    for d in [_DATA_DIR, _DIGESTS_DIR]:
        d.mkdir(parents=True, exist_ok=True)


async def fetch_articles(hours: int = None) -> List[Dict]:
    """
    抓取 RSS 文章，去重后返回列表。

    Returns:
        文章列表，每篇含 source, title, url, summary, published, source_hint, weight
    """
    _ensure_dirs()

    sources, params = load_sources_config(
        sources_file=str(_SOURCES_FILE)
    ) if _SOURCES_FILE.exists() else (
        _default_sources(), {"TIME_WINDOW_HOURS": 48, "MAX_PER_SOURCE": 5, "GLOBAL_MAX": 40}
    )

    time_window = hours or int(params.get("TIME_WINDOW_HOURS", DEFAULT_TIME_WINDOW))
    max_per_source = int(params.get("MAX_PER_SOURCE", DEFAULT_MAX_PER_SOURCE))
    global_max = int(params.get("GLOBAL_MAX", DEFAULT_GLOBAL_MAX))

    logger.info(f"📡 抓取 {len(sources)} 个 RSS 源，时间窗口 {time_window}h")

    items = await fetch_all(sources, time_window, max_per_source, global_max)

    # 去重
    seen_file = str(_DATA_DIR / "seen_urls.json")
    items = filter_seen(items, seen_file)

    logger.info(f"📥 抓取 {len(items)} 篇文章（去重后）")
    return items


def _default_sources():
    """默认 RSS 源（内置，无需 sources.json）"""
    return [
        {"name": "OpenAI", "url": "https://openai.com/news/engineering/rss.xml", "source_hint": "AI前沿", "weight": 1.2},
        {"name": "Anthropic", "url": "https://raw.githubusercontent.com/taobojlen/anthropic-rss-feed/main/anthropic_engineering_rss.xml", "source_hint": "AI前沿", "weight": 1.2},
        {"name": "GitHub", "url": "https://github.blog/feed/", "source_hint": "开发与工程", "weight": 1.1},
        {"name": "V2EX", "url": "https://www.v2ex.com/feed/tab/tech.xml", "source_hint": "开发与工程", "weight": 1.0},
        {"name": "宝玉", "url": "https://baoyu.io/feed.xml", "source_hint": "AI前沿", "weight": 1.1},
        {"name": "极客公园", "url": "https://wechat2rss.bestblogs.dev/feed/11ea7163fbea99e2ab9fa2812ac3d179574886cc.xml", "source_hint": "产品与行业", "weight": 1.0},
    ], {
        "TIME_WINDOW_HOURS": 48, "MAX_PER_SOURCE": 5, "GLOBAL_MAX": 40,
        "TOP_PICKS_COUNT": 3, "BASE_THRESHOLD": 3.0, "DEDUP_RETENTION_DAYS": 7,
    }


# ─── LLM 评分 Prompt ───

_SCORING_SYSTEM_PROMPT = """你是资深技术编辑，负责从 RSS 资讯中筛选高质量选题。

## 任务
对每篇文章按以下 4 维度打分 (1.0-5.0)，加权计算综合分：

| 维度 | 权重 | 标准 |
|------|------|------|
| 相关性 | 35% | 必须与AI/编程/开源/软件工程/产品设计相关，无关给1分 |
| 新颖性 | 30% | 首发/新发布/新观点优先，复述旧闻扣分 |
| 深度 | 25% | 有技术细节/数据/案例得高分，泛泛而谈低分 |
| 信源 | 10% | OpenAI/Anthropic/GitHub一手博客额外+0.3分 |

## 排除规则
包含以下特征的条目直接过滤：
- 广告/推广/优惠/福利/抽奖/扫码
- 纯消费品评测、娱乐八卦、政治新闻

## 分类
按实际内容归入四类之一：AI前沿、开发与工程、大厂动态、产品与行业

## 动态阈值
基准阈值 3.0 分，根据通过条目数自动调整：
- >30条 → 4.0 | >20条 → 3.5 | <5条 → 2.5 | <3条 → 2.0

## 输出格式
对每条通过筛选的文章生成：
- 中文标题（英文翻译为中文）
- 2-3句话摘要(60-100字)，聚焦：是什么、有何意义、影响
- 禁止用"本文""文章指出"等引用式开头

最终输出 JSON 数组，按综合分降序排列：
```json
[
  {
    "source": "OpenAI",
    "title": "原文标题",
    "title_cn": "中文标题",
    "url": "https://...",
    "score": 4.2,
    "category": "AI前沿",
    "summary": "中文摘要...",
    "pick_reason": "为什么这个选题适合做短视频"
  }
]
```"""


async def score_and_pick(items: List[Dict], top_n: int = 5) -> List[Dict]:
    """
    用 LLM 对文章评分筛选，返回 Top N 选题。

    每个选题附带 pick_reason，说明为什么适合做短视频。
    """
    if not items:
        logger.warning("没有文章可供评分")
        return []

    # 限制送审数量，避免 token 过大
    items = items[:DEFAULT_GLOBAL_MAX]

    # 构建用户 prompt
    articles_text = json.dumps(
        [
            {
                "id": i,
                "source": it.get("source", ""),
                "title": it.get("title", ""),
                "summary": (it.get("summary", "") or "")[:200],
                "url": it.get("url", ""),
                "source_hint": it.get("source_hint", ""),
            }
            for i, it in enumerate(items)
        ],
        ensure_ascii=False,
        indent=2,
    )

    user_prompt = f"""以下是 {len(items)} 篇 RSS 文章。请按规则评分筛选，输出通过筛选的 JSON 数组。

{articles_text}"""

    try:
        response = llm_call(
            model_name=app_config.app.get("llm_provider", "deepseek"),
            system_prompt=_SCORING_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.3,
        )
    except Exception as e:
        logger.error(f"LLM 评分失败: {e}")
        return _fallback_pick(items, top_n)

    # 解析 JSON 响应
    picks = _parse_json_response(response)

    if not picks:
        logger.warning("LLM 未返回有效选题，使用 fallback")
        return _fallback_pick(items, top_n)

    # 按评分降序，取 top_n
    picks.sort(key=lambda x: x.get("score", 0), reverse=True)

    # 标记已选 URL
    selected_urls = [p["url"] for p in picks[:top_n]]
    _mark_selected(selected_urls)

    logger.success(f"🎯 选出 {len(picks[:top_n])} 个选题")
    for p in picks[:top_n]:
        logger.info(f"  [{p.get('score', 0):.1f}] {p.get('title_cn', p.get('title', ''))[:60]}")

    return picks[:top_n]


def _parse_json_response(response: str) -> List[Dict]:
    """从 LLM 响应中提取 JSON 数组"""
    try:
        # 尝试直接解析
        data = json.loads(response)
        if isinstance(data, list):
            return data
        if isinstance(data, dict) and "articles" in data:
            return data["articles"]
    except json.JSONDecodeError:
        pass

    # 尝试从 markdown 代码块提取
    import re
    match = re.search(r'```(?:json)?\s*([\s\S]*?)```', response)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass

    # 尝试找第一个 [ ... ] 块
    match = re.search(r'\[\s*\{[\s\S]*?\}\s*\]', response)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            pass

    return []


def _fallback_pick(items: List[Dict], top_n: int) -> List[Dict]:
    """LLM 不可用时的降级策略：按信源权重排序"""
    picks = []
    for it in sorted(items, key=lambda x: x.get("weight", 1.0), reverse=True)[:top_n]:
        picks.append({
            "source": it.get("source", ""),
            "title": it.get("title", ""),
            "title_cn": it.get("title", ""),
            "url": it.get("url", ""),
            "score": it.get("weight", 1.0),
            "category": it.get("source_hint", "技术"),
            "summary": (it.get("summary", "") or "")[:100],
            "pick_reason": "按信源权重自动选择",
        })
    return picks


def _mark_selected(urls: List[str]):
    """记录已选 URL 到去重文件"""
    try:
        seen_file = str(_DATA_DIR / "seen_urls.json")
        retention = 7
        today = datetime.now().strftime("%Y-%m-%d")
        mark_as_seen(urls, seen_file, retention, today)
    except Exception as e:
        logger.warning(f"标记已选 URL 失败: {e}")


# ─── 公开 API ───

async def pick_topics(top_n: int = 5, hours: int = None) -> List[Dict]:
    """
    完整选题流水线：抓取 RSS → LLM 评分 → 返回 Top N 选题。

    Returns:
        [{source, title, title_cn, url, score, category, summary, pick_reason}, ...]
    """
    _ensure_dirs()

    # Step 1: 抓取
    items = await fetch_articles(hours=hours)

    if not items:
        logger.warning("未抓取到任何文章")
        return []

    # Step 2: LLM 评分筛选
    picks = await score_and_pick(items, top_n=top_n)

    # Step 3: 保存日报
    if picks:
        _save_digest(picks)

    return picks


def _save_digest(picks: List[Dict]):
    """保存选题日报到 data/digests/"""
    today = datetime.now().strftime("%Y-%m-%d")
    digest_path = _DIGESTS_DIR / f"{today}.md"

    lines = [f"# 📰 自动选题日报 · {today}\n"]
    lines.append(f"> 📊 筛选通过 {len(picks)} 条\n")

    by_cat = {}
    for p in picks:
        cat = p.get("category", "其他")
        by_cat.setdefault(cat, []).append(p)

    for cat in CATEGORIES:
        cat_id = cat["id"]
        if cat_id not in by_cat:
            continue
        lines.append(f"\n## {cat['icon']} {cat['display_name']}\n")
        for p in by_cat[cat_id]:
            lines.append(f"### {p.get('title_cn', p.get('title', ''))}")
            lines.append(f"**来源**: {p.get('source', '')} | **评分**: {p.get('score', 0):.1f}")
            lines.append(f"{p.get('summary', '')}")
            lines.append(f"🔗 [原文]({p.get('url', '')})")
            lines.append(f"> 🎬 选题理由: {p.get('pick_reason', '')}\n")

    digest_path.write_text("\n".join(lines), encoding="utf-8")
    logger.info(f"📄 选题日报已保存: {digest_path}")


def get_best_topic() -> Optional[Dict]:
    """获取评分最高的单个选题（供自动化使用）"""
    picks = asyncio.run(pick_topics(top_n=1))
    return picks[0] if picks else None


def get_random_topic() -> Optional[str]:
    """
    获取一个随机选题的标题（适合直接作为 video_subject）。

    优先从最近日报中选取，没有则返回 None。
    """
    _ensure_dirs()

    # 尝试从今日日报读取
    today = datetime.now().strftime("%Y-%m-%d")
    digest_path = _DIGESTS_DIR / f"{today}.md"
    if digest_path.exists():
        content = digest_path.read_text(encoding="utf-8")
        import re
        # 提取所有 ### 标题
        titles = re.findall(r'^### (.+)$', content, re.MULTILINE)
        if titles:
            import random
            return random.choice(titles)

    return None
