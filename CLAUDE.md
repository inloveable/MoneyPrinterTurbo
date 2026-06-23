# CLAUDE.md — MoneyPrinterTurbo 项目导航

> 本文档供 AI agent (Claude/Cursor/CodeBuddy) 维护和扩展本项目使用。

## 项目概述

MoneyPrinterTurbo 是一个 AI 短视频自动生成工具：输入主题 → LLM 生成文案 → TTS 语音 → 素材下载 → 视频合成 → 自动上传社媒。

**当前分支**: `适配deepseekv4` (基于 harry0703/MoneyPrinterTurbo fork at inloveable/MoneyPrinterTurbo)

**技术栈**: Python 3.11 + FastAPI (后端 API) + Streamlit (WebUI) + FFmpeg (视频合成) + edge-tts (语音) + Playwright/patchright (社媒自动化)

## 项目结构

```
MoneyPrinterTurbo/
├── main.py                          # API 入口 (uvicorn, 端口 8080)
├── webui/Main.py                    # WebUI 入口 (Streamlit, 端口 8501)
├── config.toml                      # 本地配置 (gitignored, 从 config.example.toml 复制)
├── config.example.toml              # 配置模板
│
├── app/
│   ├── router.py                    # FastAPI 路由注册 (video + llm)
│   ├── asgi.py                      # ASGI 应用
│   ├── config/
│   │   └── config.py                # 配置加载 (toml → 全局对象)
│   ├── controllers/v1/
│   │   ├── video.py                 # 视频相关 API (生成/下载/健康检查/选题/cookie更新)
│   │   ├── llm.py                   # LLM 相关 API
│   │   └── base.py                  # 基础控制器
│   ├── services/                    # 核心业务逻辑
│   │   ├── task.py                  # ★ 视频生成主流程 (8 个步骤)
│   │   ├── llm.py                   # LLM 调用 (支持 DeepSeek/OpenAI/Qwen/Gemini 等)
│   │   ├── voice.py                 # TTS 语音合成 (edge-tts / azure-tts)
│   │   ├── material.py              # 素材下载 (Pexels/Pixabay)
│   │   ├── subtitle.py              # 字幕生成
│   │   ├── video.py                 # 视频合成 (FFmpeg)
│   │   ├── social_upload.py         # ★ 社媒自动上传 (social-auto-upload 集成)
│   │   ├── topic_picker.py          # ★ 自动选题 (RSS + LLM 评分)
│   │   ├── upload_post.py           # 海外平台上传 (Upload-Post API)
│   │   ├── state.py                 # 任务状态管理
│   │   └── news_skill/              # RSS 抓取引擎 (来自 media-skills)
│   │       ├── scripts/             # fetch_rss.py, dedup.py, mark_seen.py 等
│   │       └── references/sources.json  # RSS 源配置
│   ├── models/
│   └── utils/
│
├── scripts/                         # 运维脚本
│   ├── social_login_all.py          # ★ 统一社媒登录 (所有平台)
│   ├── douyin_login_wrapper.py      # 抖音登录 (带超时)
│   ├── douyin_relogin.sh            # 抖音重登录 + 推送到远程服务器
│   ├── entrypoint.sh                # Docker 入口 (cookie 环境变量注入)
│   └── social_login.sh              # 容器内登录辅助
│
├── storage/                         # 运行时数据 (gitignored)
│   ├── social_cookies/              # 社媒 cookie 文件 (敏感!)
│   ├── tasks/                       # 生成的视频文件
│   └── ...
│
├── Dockerfile                       # Docker 构建 (含 Chromium + social-auto-upload)
├── Dockerfile.gpu                   # GPU 版本
├── docker-compose.yml               # 标准编排
├── docker-compose.douyin.yml        # 仅抖音极简版
└── docs/SOCIAL_UPLOAD.md            # 社媒上传详细文档
```

## 核心工作流

### 视频生成流水线 (`app/services/task.py`)

```
POST /api/v1/videos {video_subject, video_source, video_aspect, ...}
    │
    ├─ Step 1: generate_script    — LLM 生成文案 (llm.py)
    ├─ Step 2: generate_terms     — LLM 生成搜索关键词
    ├─ Step 3: generate_audio     — TTS 语音合成 (voice.py)
    ├─ Step 4: generate_subtitle  — 字幕生成 (subtitle.py)
    ├─ Step 5: download_materials — 素材下载 (material.py)
    ├─ Step 6: generate_video     — 视频合成 (video.py + FFmpeg)
    ├─ Step 7: cross_post         — 海外平台上传 (upload_post.py, 可选)
    └─ Step 8: social_upload      — 国内社媒上传 (social_upload.py, 可选)
```

### 自动选题流水线 (`app/services/topic_picker.py`)

```
GET /api/v1/topics/pick
    │
    ├─ Step 1: fetch_articles  — RSS 抓取近 48h 文章 (news_skill/scripts/)
    ├─ Step 2: score_and_pick   — LLM 4维度评分 (相关性35% + 新颖性30% + 深度25% + 信源10%)
    ├─ Step 3: 动态阈值筛选     — 基准3.0分, 根据通过数量自动调整
    ├─ Step 4: 去重             — 7天内不重复
    └─ Step 5: 保存日报         — data/digests/YYYY-MM-DD.md
```

### 社媒健康检查 (`app/services/social_upload.py`)

```
GET /api/v1/health/daily
    │
    └─ 检查所有启用平台 (抖音/快手/小红书/B站/YouTube/视频号)
       ├─ cookie 文件是否存在
       ├─ cookie 年龄 (>5天预警)
       └─ cookie 有效性 (sau <platform> check)
       │
       ├─ 全部正常 → "✅ 全部正常"
       ├─ 即将过期 → "⚠️ N个平台即将过期" + webhook 通知
       └─ 已过期   → "❌ N个平台异常" + webhook 通知
```

## API 端点速查

| 方法 | 路径 | 功能 |
|------|------|------|
| POST | `/api/v1/videos` | 创建视频生成任务 |
| GET | `/api/v1/tasks/{task_id}` | 查询任务状态 |
| GET | `/api/v1/topics/pick` | AI 自动选题 (RSS→LLM评分) |
| GET | `/api/v1/topics/random` | 随机获取一个选题 |
| GET | `/api/v1/health/social` | 全平台 cookie 健康检查 |
| GET | `/api/v1/health/daily` | 每日摘要 (一次看全部) |
| GET | `/api/v1/health/douyin` | 仅抖音健康检查 |
| POST | `/api/v1/douyin/update-cookie` | 热更新抖音 cookie |
| GET | `/api/v1/download/{file_path}` | 下载生成的视频 |

## 模块依赖关系

```
task.py
  ├─ llm.py           (文案生成)
  ├─ voice.py         (TTS, 依赖 edge-tts 或 azure-tts)
  ├─ material.py      (素材下载, 依赖 Pexels/Pixabay API)
  ├─ subtitle.py      (字幕)
  ├─ video.py         (FFmpeg 合成)
  ├─ upload_post.py   (海外平台, 可选)
  └─ social_upload.py (国内社媒, 可选)
       └─ 调用 sau CLI (subprocess) → social-auto-upload
            └─ patchright/Chromium (浏览器自动化)

topic_picker.py
  ├─ news_skill/scripts/ (RSS 抓取)
  └─ llm.py             (评分筛选, 复用主 LLM)
```

## 配置说明

配置文件: `config.toml` (从 `config.example.toml` 复制)

| 配置节 | 说明 |
|--------|------|
| `[app]` | LLM provider, API keys, 视频源, TTS |
| `[whisper]` | Whisper 语音识别 (字幕) |
| `[ui]` | WebUI 设置 (TTS 引擎, 语音, 字体) |
| `[social_upload]` | 社媒上传总开关 + headless + 代理 |
| `[social_upload.douyin]` | 抖音: enabled, account |
| `[social_upload.bilibili]` | B站: enabled, account, tid(分区) |
| `[topic_picker]` | 自动选题: enabled, top_n, time_window_hours |

**关键配置项**:
- `llm_provider`: 当前使用 `deepseek`
- `tts_server`: `edge-tts` (免费) 或 `azure-tts-v1` (需密钥)
- `social_upload.enabled`: 社媒上传总开关
- `social_upload.auto_upload`: 视频生成后自动上传

## 本地开发

```bash
# 安装依赖
uv pip install -r requirements.txt
uv pip install 'git+https://github.com/dreammis/social-auto-upload.git' biliup
uv pip install aiohttp feedparser python-dateutil

# 安装 Chromium (社媒自动化)
.venv/bin/patchright install chromium

# 复制配置
cp config.example.toml config.toml
# 编辑 config.toml: 填入 deepseek_api_key, pexels_api_keys

# 创建 conf.py (sau CLI 需要)
cp .venv/lib/python3.11/site-packages/conf.example.py .venv/lib/python3.11/site-packages/conf.py

# 启动 API (端口 8080)
.venv/bin/python main.py

# 启动 WebUI (端口 8501)
.venv/bin/streamlit run webui/Main.py

# 登录抖音 (一次性, 会弹浏览器扫码)
.venv/bin/python scripts/douyin_login_wrapper.py <account>

# 登录所有平台
.venv/bin/python scripts/social_login_all.py all
```

## 已知问题

1. **TTS 引擎切换**: 修改 `config.toml` 中 `tts_server` 后需重启服务，且 `voice.py` 可能仍调用旧引擎
2. **sau check 命令**: `<platform> check` 子命令不支持 `--headless` 参数 (已在代码中处理)
3. **抖音 cookie 过期**: 约 7 天过期，必须重新扫码登录 (平台限制，无法绕过)
4. **B站登录**: 使用 `biliup` 而非浏览器，需要交互式终端
5. **视频生成失败**: 常见原因为 TTS 失败 (网络/密钥) 或素材下载失败 (Pexels 限流)

## 环境变量

| 变量 | 说明 |
|------|------|
| `DOUYIN_COOKIE_BASE64` | 抖音 cookie (base64, Docker 启动时注入) |
| `DOUYIN_ACCOUNT` | 抖音账号名 |
| `DOUYIN_UPDATE_TOKEN` | cookie 热更新 API 的认证 token |
| `NOTIFY_WEBHOOK` | 通知 webhook URL (企业微信/钉钉/飞书) |
| `SAU_BASE_DIR` | social-auto-upload 基础目录 (Docker 用) |
| `SAU_CHROME_HEADLESS` | 浏览器是否无头 (true/false) |
| `SAU_YT_PROXY` | YouTube 代理 |
| `MPT_SERVER_URL` | 服务器地址 (供定时任务用) |

## 外部依赖

- **FFmpeg**: 视频合成 (系统安装)
- **social-auto-upload**: `pip install git+https://github.com/dreammis/social-auto-upload.git`
- **biliup**: B站上传
- **patchright + Chromium**: 浏览器自动化 (社媒登录/上传)
- **DeepSeek API**: LLM 文案生成
- **Pexels API**: 视频素材下载
- **edge-tts**: 免费 TTS (微软)

## 扩展指南

### 添加新社媒平台
1. 在 `social_upload.py` 的 `_SUPPORTED_PLATFORMS` 和 `_PLATFORM_LABELS` 中添加
2. 在 `config.example.toml` 添加 `[social_upload.<platform>]` 配置节
3. 在 `config.py` 中确保配置能被加载

### 添加新 RSS 源
编辑 `app/services/news_skill/references/sources.json`，添加:
```json
{"name": "源名称", "url": "RSS_URL", "source_hint": "AI前沿", "weight": 1.0}
```

### 添加新 LLM provider
在 `app/services/llm.py` 的 `_generate_response()` 中添加新 provider 分支。

## Git 提交规范

- `feat:` 新功能
- `fix:` 修复 bug
- `docs:` 文档
- `refactor:` 重构
- 提交信息用中文描述功能，英文描述技术细节
