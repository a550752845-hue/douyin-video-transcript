# Work Links

Author-homepage extraction is bundled in `scripts/work_links.py`. It uses the Python Playwright package installed by `scripts/install.ps1`; it does not require a separate Codex Playwright CLI skill.

## Login

Run this once before extracting login-gated profile pages:

```powershell
rtk powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\login.ps1
```

This opens Douyin in a persistent local browser profile:

```text
<CODEX_HOME>\auth\douyin-profile
```

The profile stores cookies/localStorage locally. Treat it as credential-adjacent data: do not print it, sync it, or ask the user to share it.

## Extraction Command

The wrapper usually calls this automatically. For debugging:

```powershell
rtk .\.venv\Scripts\python.exe .\scripts\work_links.py extract "<douyin-profile-or-short-url>" --profile-dir "<CODEX_HOME>\auth\douyin-profile"
```

Output is a single JSON line with:

- `status`
- page title and real URL
- page `作品 N`
- extracted work-link count
- `/video/`, `/note/`, `/article/` counts
- normalized work links
- scroll rounds

If login is missing, status is `LOGIN_REQUIRED`.

## Count Reconciliation

Parse `worksText` like `作品 18` as the page-declared work count.

- If extracted count equals `作品 N`, continue.
- If extracted count is lower, suspect login state, lazy loading, or scroll instability.
- If extracted count is higher, suspect leaked unrelated links; extraction filters to `li a[href]`, `/video/`, `/note/`, `/article/`, and excludes `source=Baiduspider`.
- Only `/video/` links are sent to ASR. `/note/` and `/article/` links are counted as works but skipped for transcript generation.

## Cleanup

`work_links.py` closes the browser by default after extraction. Pass `--keep-browser-open` only when debugging.
