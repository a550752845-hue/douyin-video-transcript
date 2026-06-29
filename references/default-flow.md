# Default Flow

Use this reference whenever `douyin-video-transcript` is invoked.

## Inputs

Accepted inputs:

- Douyin video URL: `https://www.douyin.com/video/...`
- Douyin author/user homepage URL
- Douyin short URL: `https://v.douyin.com/.../`
- Share text containing a Douyin URL
- A local `links.txt` file

Process only one author/homepage per run. If the user gives multiple author homepages, split into separate runs.

## Main Command

Use the private paths from `local.config.md` when it exists. The public command form is:

```powershell
rtk powershell -NoProfile -ExecutionPolicy Bypass -File "<wrapper-script>" "<input>"
```

Useful options:

```powershell
-LinksOnly
-DryRun
-Force
-AllowMismatch
-KeepBrowserOpen
-DisablePersistentProfile
-MetadataBackend auto
-MetadataWorkers 4
-MetadataWaitMs 5000
-MetadataGotoTimeoutMs 20000
-MetadataZeroHitLimit 12
-MetadataCacheFile "C:\path\metadata_cache.json"
```

## What The Wrapper Does

For author/homepage links:

1. Resolve share text or short URL to the real Douyin page.
2. Open a headed Playwright browser with:

```text
<douyin-browser-profile-dir>
```

3. Check title, real URL, login modal/block, and page `作品 N`.
4. If login is required, stop and leave the browser open for the user.
5. Scroll the internal profile route container until work-link count stabilizes.
6. Save all work links and video-only links in:

```text
D:\知识库\_work-links
```

7. Require extracted work count to match `作品 N` unless `-AllowMismatch` is passed.
8. Send only `/video/` links to `douyin-dantiao`.

For video links or link files:

1. Skip author extraction.
2. Filter link files down to `/video/` links if needed.
3. Send the video link file to `douyin-dantiao`.

## Metadata And ASR Defaults

`douyin-dantiao` defaults:

- output directory: `D:\知识库`
- metadata backend: `auto`
- cookies from browser: `none`
- Playwright profile: wrapper passes `<douyin-browser-profile-dir>`
- metadata retry ladder: Playwright 3000 ms, then longer retries/fallback as needed
- zero-hit guard: stop a Playwright attempt early after repeated zero hits
- ASR: local `faster-whisper`, CUDA only, model `medium`, compute type `float16`, language `zh`
- duplicate handling: skip existing `aweme_id` Markdown unless `-Force`

## Metadata Cache Rerun

If metadata succeeds but ASR needs to be rerun, reuse the cache instead of querying Douyin again:

```powershell
rtk powershell -NoProfile -ExecutionPolicy Bypass -File "<wrapper-script>" "<path-to-video-links.txt>" -MetadataCacheFile "<dantiao-runs-dir>\<run-id>\metadata_cache.json"
```

Use this when:

- a dry run has already resolved all metadata
- a previous ASR run was interrupted
- Douyin metadata is temporarily flaky

The formal summary hides media URLs, but `metadata_cache.json` is an internal run artifact with playable URLs. Do not paste it into chat.

## Outputs

Wrapper artifacts:

```text
YYYYMMDD-HHMMSS-all-work-links.txt
YYYYMMDD-HHMMSS-video-links.txt
YYYYMMDD-HHMMSS-extract-meta.json
YYYYMMDD-HHMMSS-profile-to-transcript-report.json
```

`douyin-dantiao` artifacts:

```text
<dantiao-runs-dir>\<run-id>\state.json
<dantiao-runs-dir>\<run-id>\summary.json
<dantiao-runs-dir>\<run-id>\outputs.jsonl
<dantiao-runs-dir>\<run-id>\metadata_cache.json
```

Formal Markdown transcripts:

```text
D:\知识库\*.md
```

## Completion Criteria

Report full success only when:

- `summary.json.status == "DONE"`
- `summary.json.counts.failed == 0`

`PARTIAL` is acceptable only when at least one transcript was written. Report the failure count and `failures.jsonl` / `metadata_failed_links.txt`.

Do not read full transcript Markdown by default. Do not paste transcript text in chat.

## Validated Record

Test input:

```text
长按复制此条消息，打开抖音搜索，查看TA的更多作品。 https://v.douyin.com/QZMHzYcBVCY/，作品数83
```

Observed:

- real page: `https://www.douyin.com/user/MS4wLjABAAAAhGCVXkbQbq1Uz0L5W2QtKI3m03mYYbFS48r7wcQ8VMY`
- title: `郑经说的抖音 - 抖音`
- page count: `作品 83`
- extracted works: 83
- video links: 80
- article links: 3

Successful runs:

- metadata dry-run: `<dantiao-runs-dir>\20260629-141001-9a9d001a`
- full ASR with cache: `<dantiao-runs-dir>\20260629-141259-9a9d001a`
- final counts: input 80, resolved 80, done 80, failed 0
- elapsed: 1562.75 seconds
