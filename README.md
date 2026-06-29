# 抖音逐字稿

把抖音短视频和作者主页，变成可检索、可沉淀、可复用的 Obsidian Markdown 逐字稿。

![Codex Skill](https://img.shields.io/badge/Codex-Skill-111827)
![Douyin](https://img.shields.io/badge/Douyin-Transcript-ff0050)
![Obsidian](https://img.shields.io/badge/Output-Obsidian%20Markdown-7c3aed)
![ASR](https://img.shields.io/badge/ASR-faster--whisper%20CUDA-059669)

```text
抖音逐字稿：https://v.douyin.com/xxxx/
抖音逐字稿：https://www.douyin.com/user/xxxx
```

一个短语，一条链接，就能从「视频/作者主页」走完整条链路：解析链接、提取作品、获取元数据、下载音频、本地 GPU 转写、生成结构化 Markdown。

## 它解决什么

抖音内容很容易刷过去，却很难沉淀。这个 Skill 把原本分散的流程收成一个入口：

- 单条视频转逐字稿
- 作者主页批量提取作品链接
- 短链、分享口令、`links.txt` 自动识别
- 只把视频送进 ASR，自动跳过图文/文章
- 输出适合 Obsidian 管理的 Markdown 文件
- 保留运行报告，方便断点续跑和排查失败项

它不是网页端转写服务，也不是一个独立 Python 包；它是给 Codex 使用的本地自动化 Skill，适合已经有本地 Obsidian、Douyin 登录状态和 GPU ASR 环境的人。

## 一句话调用

在 Codex 里直接说：

```text
抖音逐字稿：<视频链接或者作者链接>
```

支持输入：

- 抖音视频链接：`https://www.douyin.com/video/...`
- 抖音作者主页链接
- 抖音短链：`https://v.douyin.com/.../`
- 带链接的分享文案
- 本地 `links.txt`

例如：

```text
抖音逐字稿：长按复制此条消息，打开抖音搜索，查看TA的更多作品。 https://v.douyin.com/QZMHzYcBVCY/，作品数83
```

## 工作流

```mermaid
flowchart LR
    A["输入视频/主页/短链/分享文案"] --> B["解析真实 Douyin 链接"]
    B --> C{"是否为作者主页"}
    C -->|是| D["打开本地登录态浏览器"]
    D --> E["滚动主页并提取作品链接"]
    E --> F["筛出 video 链接"]
    C -->|否| F
    F --> G["获取视频元数据"]
    G --> H["下载音频"]
    H --> I["faster-whisper CUDA 转写"]
    I --> J["写入 Obsidian Markdown"]
    J --> K["生成 summary / outputs / report"]
```

核心入口是本地 wrapper：

```powershell
rtk powershell -NoProfile -ExecutionPolicy Bypass -File "<你的知识库项目目录>\抖音主页到逐字稿.ps1" "<input>"
```

这个 wrapper 把两个已有能力合成了一条默认路径：

- `douyin-work-links`：从作者主页提取作品链接，并核对页面 `作品 N`
- `douyin-dantiao`：对视频链接做元数据解析、音频处理和逐字稿生成

## 输出结果

默认逐字稿目录：

```text
D:\知识库
```

每条视频会生成一个 Markdown 文件，适合直接进入 Obsidian 知识库。运行过程还会留下这些可追踪产物：

```text
_work-links/
  YYYYMMDD-HHMMSS-all-work-links.txt
  YYYYMMDD-HHMMSS-video-links.txt
  YYYYMMDD-HHMMSS-extract-meta.json
  YYYYMMDD-HHMMSS-profile-to-transcript-report.json

<CODEX_HOME>\skills\douyin-dantiao\runs\<run-id>\
  summary.json
  outputs.jsonl
  state.json
  metadata_cache.json
```

Codex 默认只汇报状态、数量、输出目录和失败项，不会把逐字稿正文贴回聊天窗口。

## 为什么稳

- 复用本机 Douyin 登录态，不在聊天里索要账号、验证码、Cookie 或 Token
- 作者主页会核对页面显示的 `作品 N` 和实际提取数量
- 元数据有缓存，ASR 中断后可以复用缓存继续跑
- 对零结果、元数据失败、重复视频都有防护和可追踪日志
- GPU-only faster-whisper，默认中文识别，适合长批量任务

## 前置依赖

这个仓库记录的是一个 Codex Skill 和它的本地执行协议。要完整运行，需要你本机已经具备：

- Windows + PowerShell
- Codex Skill 目录
- 可用的 Douyin 本地登录浏览器 profile
- Playwright/浏览器自动化环境
- `douyin-work-links` 和 `douyin-dantiao` 两个本地 Skill
- CUDA 可用的 NVIDIA GPU
- `faster-whisper`、`ffmpeg` 等音频/ASR 依赖
- 默认逐字稿输出目录：`D:\知识库`

本仓库不会包含你的登录态、媒体缓存、逐字稿正文或本地运行产物。

## 安装方式

把仓库放到 Codex 的 skills 目录：

```powershell
$skillsDir = if ($env:CODEX_HOME) { Join-Path $env:CODEX_HOME "skills" } else { Join-Path $env:USERPROFILE ".codex\skills" }
git clone https://github.com/a550752845-hue/douyin-video-transcript.git (Join-Path $skillsDir "douyin-video-transcript")
```

如果你的 wrapper、输出目录或 Douyin 登录 profile 在自定义位置，建议在本地创建一个不提交的 `local.config.md`，写入机器相关路径。仓库的 `.gitignore` 已默认忽略这类本地配置文件。

然后在 Codex 中使用：

```text
抖音逐字稿：<视频链接或者作者链接>
```

如果你要迁移到另一台机器，需要同步调整 `SKILL.md` 和 `references/default-flow.md` 里的本地路径、输出目录和 wrapper 脚本位置。

## 已验证记录

测试输入：

```text
长按复制此条消息，打开抖音搜索，查看TA的更多作品。 https://v.douyin.com/QZMHzYcBVCY/，作品数83
```

实测结果：

- 识别作者主页：郑经说
- 页面作品数：83
- 提取作品：83
- 视频链接：80
- 图文/文章：3
- ASR 完成：80
- 失败：0
- 总耗时：约 26 分钟

## 仓库结构

```text
douyin-video-transcript/
  SKILL.md
  README.md
  agents/
    openai.yaml
  references/
    default-flow.md
```

## 边界说明

- 只处理公开可访问且本机登录态可查看的内容
- 不绕过 Douyin 登录、验证码或访问限制
- 不上传本地凭据、Cookie、音视频缓存或逐字稿正文
- 作者主页一次建议处理一个；多个主页请拆成多次运行
- 图文和文章会被记录为作品链接，但不会送入 ASR

## 推荐仓库描述

```text
Codex Skill：一句“抖音逐字稿：链接”，把抖音视频或作者主页批量转成 Obsidian Markdown 逐字稿。
```
