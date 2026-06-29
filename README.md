# 抖音逐字稿

把你想要的抖音知识，先变成逐字稿，再交给 AI 整理成自己的知识库。

![Codex Skill](https://img.shields.io/badge/Codex-Skill-111827)
![Douyin](https://img.shields.io/badge/Douyin-Transcript-ff0050)
![Knowledge Base](https://img.shields.io/badge/Output-Knowledge%20Base-7c3aed)
![ASR](https://img.shields.io/badge/ASR-faster--whisper%20CUDA-059669)

```text
抖音逐字稿：https://v.douyin.com/xxxx/
抖音逐字稿：https://www.douyin.com/user/xxxx
```

刷到一个好视频、想拆一个账号、准备研究一个行业、想把课程和观点沉淀下来时，最难的不是“看见内容”，而是把内容变成可以再次使用的文本资产。

这个 Skill 做的就是这件事：把抖音视频或作者主页批量转成 Markdown 逐字稿，默认保存到 `D:\知识库`。接下来，你可以继续让 AI 做总结、分类、知识卡、选题库、账号拆解、课程笔记和行业研究。

## 它真正解决的事

抖音里有很多高密度内容，但它们通常停留在收藏夹、浏览记录和碎片记忆里。这个 Skill 把它们变成 AI 可以继续处理的原材料：

- 从单条视频提取完整逐字稿
- 从作者主页批量提取视频内容
- 把短链、分享文案、主页链接统一成可处理输入
- 将视频内容落成可检索、可归档、可二次加工的 Markdown
- 给 AI 后续整理知识库、素材库、选题库提供稳定文本

一句话说，它不是单纯“转文字”，而是在帮你搭一条内容沉淀流水线：

```text
抖音内容 -> 逐字稿 -> AI 整理 -> 自有知识库
```

## 适合谁

**个人知识库用户**

把刷到的观点、课程、访谈、经验分享转成文本，沉淀进 Obsidian、Markdown 文件夹或自己的资料库。以后可以搜索、复盘，也可以继续让 AI 提炼成知识卡。

**自媒体和内容创作者**

批量拆解账号、话术、选题、结构和表达方式。把“看过很多视频”的感觉，变成可检索的选题库、标题库、脚本库和案例库。

**行业研究和学习者**

把一个领域里的短视频内容先收集成逐字稿，再用 AI 做主题归类、观点对比、案例抽取、趋势观察和研究笔记。

## 典型用法

你可以这样使用它：

```text
抖音逐字稿：这个视频链接
```

适合把某条高价值视频变成一份可保存的逐字稿。

```text
抖音逐字稿：这个作者主页链接
```

适合批量沉淀一个账号的公开视频，用于账号拆解、课程学习、行业研究或素材归档。

```text
抖音逐字稿：长按复制此条消息，打开抖音搜索，查看TA的更多作品。 https://v.douyin.com/xxxx/
```

适合直接粘贴抖音分享文案，不需要手动清洗链接。

## 你能得到什么

默认输出目录：

```text
D:\知识库
```

输出是一批 Markdown 逐字稿文件，适合进入 Obsidian 或任意本地知识库工作流。你可以继续让 AI 处理这些文件，例如：

- 总结每条视频的核心观点
- 提炼金句、案例、方法论和行动项
- 按主题整理成知识卡
- 对一个账号做内容定位和选题分析
- 把一批视频整理成课程笔记
- 把行业内容整理成研究报告素材

运行过程还会保留报告和缓存，方便排查失败项、断点续跑和复用元数据。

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

## 工作流

```mermaid
flowchart LR
    A["抖音视频/作者主页/分享文案"] --> B["解析真实链接"]
    B --> C{"作者主页?"}
    C -->|是| D["提取主页作品"]
    D --> E["筛出视频链接"]
    C -->|否| E
    E --> F["获取元数据"]
    F --> G["下载音频"]
    G --> H["本地 GPU ASR 转写"]
    H --> I["生成 Markdown 逐字稿"]
    I --> J["交给 AI 整理知识库"]
```

核心入口是仓库内置 wrapper：

```powershell
rtk powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\profile_to_transcript.ps1 "<input>"
```

这个仓库已经内置完整执行层：

- `scripts/profile_to_transcript.ps1`：统一处理视频链接、作者主页、短链、分享文案和 `links.txt`
- `scripts/dantiao.ps1`：单条/批量视频转写入口
- `scripts/douyin_dantiao.py`：元数据提取、音频处理、GPU ASR 和 Markdown 写入
- `references/work-links.md`：作者主页作品链接提取协议

## 为什么稳

- 复用本机 Douyin 登录态，不在聊天里索要账号、验证码、Cookie 或 Token
- 作者主页会核对页面显示的 `作品 N` 和实际提取数量
- 只把视频送进 ASR，自动跳过图文/文章
- 元数据有缓存，中断后可以复用缓存继续跑
- 对零结果、元数据失败、重复视频都有防护和可追踪日志
- GPU-only faster-whisper，默认中文识别，适合长批量任务

## 前置依赖

这个仓库已经提供 Python/ASR/Playwright 依赖安装脚本。完整运行还需要机器本身具备：

- Windows + PowerShell
- Codex Skill 目录
- CUDA 可用的 NVIDIA GPU
- NVIDIA 显卡驱动可用，`nvidia-smi` 能正常运行
- 默认逐字稿输出目录：`D:\知识库`

`faster-whisper`、Playwright、`yt-dlp`、CUDA Python runtime wheels、Playwright Chromium 浏览器会由安装脚本处理。`ffmpeg` 会优先用系统已安装版本；如果缺失，安装脚本会尝试用 `winget` 安装。

本仓库不会包含你的登录态、媒体缓存、逐字稿正文或本地运行产物。

运行时生成的 `runs/`、音频临时文件、元数据缓存、输出列表和失败报告都已在 `.gitignore` 中排除，适合把仓库作为可公开分发的 Skill 本体。

## 安装方式

把仓库放到 Codex 的 skills 目录：

```powershell
$skillsDir = if ($env:CODEX_HOME) { Join-Path $env:CODEX_HOME "skills" } else { Join-Path $env:USERPROFILE ".codex\skills" }
git clone https://github.com/a550752845-hue/douyin-video-transcript.git (Join-Path $skillsDir "douyin-video-transcript")
```

进入 Skill 目录并安装依赖：

```powershell
cd (Join-Path $skillsDir "douyin-video-transcript")
rtk powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install.ps1
```

首次使用前登录抖音：

```powershell
rtk powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\login.ps1
```

检查环境是否可用：

```powershell
rtk powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\doctor.ps1
```

如果你的输出目录或 Douyin 登录 profile 在自定义位置，可以运行 wrapper 时传入 `-OutputRoot` 或 `-ProfileDir`。本地机器配置可以写入不提交的 `local.config.md`，仓库的 `.gitignore` 已默认忽略这类文件。

然后在 Codex 中使用：

```text
抖音逐字稿：<视频链接或者作者链接>
```

如果你要迁移到另一台机器，通常只需要准备 Playwright、CUDA ASR 环境和 Douyin 登录 profile；仓库内已经包含主页提取和视频转写脚本。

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
  scripts/
    install.ps1
    doctor.ps1
    login.ps1
    profile_to_transcript.ps1
    work_links.py
    dantiao.ps1
    douyin_dantiao.py
  requirements.txt
  requirements-cuda.txt
  references/
    default-flow.md
    work-links.md
```

## 边界说明

- 只处理公开可访问且本机登录态可查看的内容
- 不绕过 Douyin 登录、验证码或访问限制
- 不上传本地凭据、Cookie、音视频缓存或逐字稿正文
- 作者主页一次建议处理一个；多个主页请拆成多次运行
- 图文和文章会被记录为作品链接，但不会送入 ASR

## 推荐仓库描述

```text
把抖音视频和作者主页转成逐字稿，让 AI 帮你整理成自己的知识库、选题库和研究素材库。
```
