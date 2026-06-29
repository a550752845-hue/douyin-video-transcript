---
name: douyin-video-transcript
description: Unified Douyin transcript entrypoint. Use when the user says "抖音逐字稿：...", "抖音逐字稿", "douyin zhuzi gao", "Douyin transcript", or provides a Douyin video link, author/profile/homepage link, short share URL, share text, or links.txt and wants exact transcript Markdown files. Runs the local profile/video-to-transcript wrapper, supports single videos and one author homepage, reuses local Douyin login/profile for metadata, GPU-only faster-whisper ASR, metadata cache retry, and writes Obsidian transcript files without showing transcript text in chat.
---

# Douyin Video Transcript

Use this as the single default entrypoint for:

```text
抖音逐字稿：<视频链接或者作者链接>
```

This skill combines the local `douyin-work-links` and `douyin-dantiao` flows through a machine-specific workspace wrapper.

Before running commands, read `local.config.md` if it exists in this skill directory. It may contain private machine paths for the wrapper script, transcript output directory, Douyin browser profile, and `douyin-dantiao` run directory. Treat it as local-only credential-adjacent configuration: never print it in chat, never commit it, and never sync it to GitHub.

If `local.config.md` is absent, use these placeholders and ask the user to configure their local paths before running:

```text
<你的知识库项目目录>\抖音主页到逐字稿.ps1
```

## Default Command

Run from any directory:

```powershell
rtk powershell -NoProfile -ExecutionPolicy Bypass -File "<wrapper-script>" "<Douyin video/profile/share text/links.txt>"
```

Default behavior:

- Accept one input: single `/video/` link, author homepage/short link/share text, or a `links.txt`.
- Extract the first Douyin URL from long share text.
- For an author/profile link, open Douyin headed with the local persistent profile, reconcile page `作品 N`, extract `/video/`, `/note/`, and `/article/` links, then send only `/video/` links to ASR.
- For a single video link or video link file, skip profile extraction and go straight to transcript generation.
- Reuse the local Douyin browser profile configured in `local.config.md` for both profile extraction and video metadata.
- Use metadata retry, per-item progress, zero-hit early fallback, and `metadata_cache.json` for reliable reruns.
- Write one timestamped Markdown transcript per video into the configured output directory. Public default:

```text
D:\知识库
```

## Required Reading

Read `references/default-flow.md` before acting. It contains the exact run protocol, output contract, failure handling, and validated test record.

## Reporting Rules

After running, report only:

- status and counts
- output directory
- `summary.json`, `outputs.jsonl`, and wrapper report paths
- a few output Markdown paths if useful
- any failed links file or rerun command

Do not paste, preview, summarize, or inspect transcript text unless the user explicitly asks.

## Login Handling

If Douyin requires login:

1. Leave the headed browser open.
2. Tell the user to log in inside that browser.
3. Do not ask for account, password, SMS code, QR contents, cookies, or tokens in chat.
4. After the user says login is done, rerun the same command.

The local profile contains cookies/localStorage. Treat it as local credentials; do not print, sync, or share it.
