# Social Auto Upload 集成指南

## 概述

MoneyPrinterTurbo 现已集成 [dreammis/social-auto-upload](https://github.com/dreammis/social-auto-upload)（12.8k⭐），支持将 AI 生成的视频**自动上传**到以下平台：

| 平台 | 登录方式 | 上传方式 | 头部分布 |
|------|---------|---------|---------|
| **抖音** | 扫码登录 | patchright 浏览器 | ✅ 支持 |
| **快手** | 扫码登录 | patchright 浏览器 | ✅ 支持 |
| **小红书** | 扫码登录 | patchright 浏览器 | ✅ 支持 |
| **B站** | biliup CLI | biliup 命令行 | N/A（非浏览器） |
| **YouTube** | Google 登录 | patchright 浏览器 | ✅ 支持 |
| **微信视频号** | 扫码登录 | patchright 浏览器 | ✅ 支持 |

## 架构

```
┌──────────────────────────────────────────────────────┐
│                   MoneyPrinterTurbo                   │
│                                                      │
│  1. LLM 生成文案 → 2. TTS 生成语音 → 3. 合成视频      │
│                         ↓                            │
│              4. 输出 final-1.mp4                      │
│                         ↓                            │
│              social_upload.py                         │
│              (调用 sau CLI)                           │
│            ┌────────┼────────┐                       │
│            ↓        ↓        ↓                        │
│          抖音    快手    小红书   B站   YouTube  视频号  │
└──────────────────────────────────────────────────────┘
```

## 快速开始

### 第一步：配置 config.toml

```toml
[social_upload]
enabled = true
auto_upload = true
default_tags = "#ai #自动化"
headless = true

# 抖音
[social_upload.douyin]
enabled = true
account = "myaccount"

# 小红书
[social_upload.xiaohongshu]
enabled = true
account = "myredbook"
```

### 第二步：登录账号（一次性操作）

```bash
# 方法 A：本地登录（推荐）
pip install git+https://github.com/dreammis/social-auto-upload.git
sau douyin login --account myaccount
sau xiaohongshu login --account myredbook

# 将生成的 cookie 文件复制到项目目录
cp cookies/douyin_myaccount.json storage/social_cookies/
cp cookies/xiaohongshu_myredbook.json storage/social_cookies/
```

```bash
# 方法 B：使用辅助脚本
bash scripts/social_login.sh douyin --account myaccount
bash scripts/social_login.sh xiaohongshu --account myredbook
```

### 第三步：启动

```bash
# Docker 部署（推荐）
docker-compose up -d

# 本地部署
uv run streamlit run ./webui/Main.py
# 或
uv run python main.py
```

### 第四步：生成视频 → 自动上传

创建视频任务后，如果 `auto_upload=true`，视频会自动上传到所有启用的平台。

## Docker 部署详解

### 构建镜像

```bash
docker build -t moneyprinterturbo .
```

> **注意**：首次构建约需 15 分钟（含 Chromium 下载），镜像大小约 2GB。

### 目录结构

```
MoneyPrinterTurbo/
├── storage/
│   ├── tasks/             # 视频生成临时文件
│   └── social_cookies/    # [挂载] 平台登录 cookie
│       ├── douyin_myaccount.json
│       ├── kuaishou_myaccount.json
│       └── xiaohongshu_myredbook.json
├── config.toml            # [挂载] 配置文件
└── docker-compose.yml
```

### 容器内登录（高级）

如果无法本地登录，可以在容器内操作：

```bash
# 进入容器
docker exec -it moneyprinterturbo-api bash

# 使用 xvfb + headed 模式登录（能看到 QR 码截图）
export DISPLAY=:99
Xvfb :99 -screen 0 1280x1024x24 &

# 登录
/opt/social-auto-upload/venv/bin/sau douyin login --account myaccount
```

> B站 login 需要交互式终端，建议在 host 机器上直接执行。

## 配置参考

| 配置项 | 类型 | 默认值 | 说明 |
|--------|------|--------|------|
| `social_upload.enabled` | bool | false | 总开关 |
| `social_upload.auto_upload` | bool | false | 视频生成后自动上传 |
| `social_upload.default_tags` | string | "" | 默认标签，逗号分隔 |
| `social_upload.headless` | bool | true | 浏览器无头模式 |
| `social_upload.youtube_proxy` | string | "" | YouTube 代理地址 |

### 平台配置

每平台设置 `enabled` 和 `account` 即可：

```toml
[social_upload.<平台名>]
enabled = true
account = "你的账号名"
```

| 平台 | 额外参数 |
|------|---------|
| bilibili | `tid` — 分区ID（默认 249=生活） |
| youtube | `visibility` — public/unlisted/private；`playlist` — 播放列表 |

## 故障排查

### 1. 上传失败：account cookie not found

```
❌ RuntimeError: Cookie file not found for douyin_myaccount
```

**解决**：先执行 `sau douyin login --account myaccount` 登录账号。

### 2. 上传失败：cookie expired

```
❌ RuntimeError: Cookie expired, please re-login
```

**解决**：重新执行登录命令刷新 cookie。平台 cookie 有效期通常 7-30 天。

### 3. 容器内 Chromium 无法启动

```
❌ Failed to launch browser
```

**检查**：
```bash
# 验证 Chromium 安装
/opt/social-auto-upload/venv/bin/patchright install chromium --dry-run

# 检查依赖
ldd $(find / -name chrome 2>/dev/null | head -1) | grep "not found"
```

### 4. YouTube 上传超时

```
❌ TimeoutError: Navigation timeout
```

**解决**：配置 YouTube 代理：
```toml
[social_upload]
youtube_proxy = "http://host.docker.internal:7890"
```

### 5. 小红书标签超出限制

```
Error: 小红书标签最多 10 个
```

集成代码已自动截断标签到 10 个，但仍建议不要在 `default_tags` 中设置过多标签。

## API 触发上传（可选）

如果 `auto_upload=false`，可以通过修改 `social_upload.py` 的服务 API 来手动触发上传。

## 技术细节

- **social-auto-upload 安装路径**：`/opt/social-auto-upload/`（容器内）
- **Cookie 文件格式**：`<platform>_<account>.json`
- **浏览器驱动**：patchright（Playwright 衍生版，提升隐蔽性）
- **B站**：使用 biliup 命令行工具（非浏览器自动化）
- **容器内 headless**：通过 `patchright` 的原生 headless 模式运行，无需 xvfb 用于上传（仅登录时需要）

## 完整工作流示例

```bash
# 1. 一次性设置
pip install git+https://github.com/dreammis/social-auto-upload.git
sau douyin login --account ai_content
sau xiaohongshu login --account ai_blog
cp cookies/*.json MoneyPrinterTurbo/storage/social_cookies/

# 2. 配置 config.toml 启用 social_upload

# 3. 启动服务
cd MoneyPrinterTurbo
docker-compose up -d

# 4. 通过 API 创建视频（自动上传到已启用平台）
curl -X POST http://localhost:8080/api/v1/videos \
  -H "Content-Type: application/json" \
  -d '{
    "video_subject": "如何提高工作效率",
    "voice_name": "zh-CN-XiaoyiNeural-Female"
  }'

# 5. 查看结果
curl http://localhost:8080/api/v1/tasks/<task_id>
# 返回中 social_upload_results 字段包含各平台上传结果
```
