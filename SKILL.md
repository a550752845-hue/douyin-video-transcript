---
name: douyin-video-transcript
description: Unified Douyin transcript entrypoint. Use when the user says "抖音逐字稿：...", "抖音逐字稿", "douyin zhuzi gao", "Douyin transcript", or provides a Douyin video link, author/profile/homepage link, short share URL, share text, or links.txt and wants exact transcript Markdown files for an AI-ready knowledge base. Handles author work-link extraction, single/batch video metadata, local GPU-only faster-whisper ASR, metadata cache retry, and writes Markdown transcripts without showing transcript text in chat.
---

# Douyin Video Transcript

Use this as the single default entrypoint for:

```text
抖音逐字稿：<视频链接或者作者链接>
```

This is a bundled skill. Do not require any separate local Skill; the repository includes:

- `scripts/profile_to_transcript.ps1`: unified profile/video/share-text wrapper
- `scripts/install.ps1`: create `.venv`, install Python/ASR/Playwright dependencies, install browser, and run doctor
- `scripts/login.ps1`: open Douyin with the persistent local profile for first-time login
- `scripts/doctor.ps1`: check ffmpeg, yt-dlp, faster-whisper, CUDA, and GPU readiness
- `scripts/work_links.py`: bundled Playwright profile work-link extractor
- `scripts/dantiao.ps1`: PowerShell entrypoint for video transcript generation
- `scripts/douyin_dantiao.py`: metadata, audio extraction, GPU ASR, Markdown writer
- `references/work-links.md`: profile work-link extraction protocol
- `references/default-flow.md`: full run/reporting protocol

## Default Command

Run from this skill directory or pass an absolute script path:

```powershell
rtk powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\profile_to_transcript.ps1 "<Douyin video/profile/share text/links.txt>"
```

Default behavior:

- Accept one input: single `/video/` link, author homepage/short link/share text, or a `links.txt`.
- Extract the first Douyin URL from long share text.
- For an author/profile link, open Douyin headed with the local persistent profile, reconcile page `作品 N`, extract `/video/`, `/note/`, and `/article/` links, then send only `/video/` links to ASR.
- For a single video link or video link file, skip profile extraction and go straight to transcript generation.
- Use the bundled `scripts\dantiao.ps1` and `scripts\douyin_dantiao.py`; do not call external transcript skills.
- Prefer the local `.venv` created by `scripts\install.ps1`; run `scripts\doctor.ps1` when dependencies are uncertain.
- Reuse the local Douyin browser profile at `<CODEX_HOME>\auth\douyin-profile` by default. If `CODEX_HOME` is unset, use `%USERPROFILE%\.codex\auth\douyin-profile`. Run `scripts\login.ps1` for first-time login.
- Write Markdown transcripts into `D:\知识库` by default unless `-OutputRoot` is passed.

## Required Reading

Read `references/default-flow.md` before acting. Read `references/work-links.md` only when debugging or explaining author-homepage extraction.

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
