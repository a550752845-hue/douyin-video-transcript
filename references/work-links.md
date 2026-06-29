# Douyin Work Links Workflow

## Trigger Examples

Use this workflow for requests such as:

- `用抖音作品链接流程提取：https://v.douyin.com/.../`
- `提取这个抖音主页作品链接`
- `抖音 li href`
- `这个主页作品数不对，重新提取`

## Tools

Use the Playwright CLI wrapper from the local Codex Playwright skill. Resolve `<CODEX_HOME>` as `$env:CODEX_HOME` when set, otherwise `%USERPROFILE%\.codex`.

```powershell
rtk bash <CODEX_HOME>/skills/playwright/scripts/playwright_cli.sh --session douyin-work open "<douyin-url>" --headed
```

Use a stable session name such as `douyin-work` or a task-specific session name.

## Login Protocol

Check login state after opening the page:

```powershell
rtk bash <CODEX_HOME>/skills/playwright/scripts/playwright_cli.sh --session douyin-work eval "({ url: location.href, title: document.title, hasLoginModal: !!document.querySelector('article') && /扫码登录|验证码登录|密码登录/.test(document.querySelector('article')?.innerText || ''), loggedInBlock: document.body.innerText.includes('登录后查看更多作品'), loginTextCount: (document.body.innerText.match(/登录/g) || []).length, worksText: Array.from(document.querySelectorAll('*')).map(el => (el.innerText || '').trim()).find(t => /^作品\\s*\\d+$/.test(t)) || null, liHrefCount: document.querySelectorAll('li a[href]').length })"
```

If login is needed:

1. Keep the headed browser window open.
2. Ask the user to log in in that browser window.
3. Tell the user not to send account, password, SMS code, or QR contents in chat.
4. Resume only after the user replies that login is done.
5. Re-run the login-state check.

If page `作品 N` and extracted count do not match, treat that as a likely login-state or loading problem first.

## Scroll And Extract

After login state is valid, scroll the internal route container until the work-link count stabilizes:

```powershell
rtk bash <CODEX_HOME>/skills/playwright/scripts/playwright_cli.sh --session douyin-work eval "new Promise(async resolve => { const sleep = ms => new Promise(r => setTimeout(r, ms)); const normalize = h => h.startsWith('http') ? h : new URL(h, location.origin).href; const getWorks = () => [...new Set(Array.from(document.querySelectorAll('li a[href]')).map(a => normalize(a.getAttribute('href'))).filter(h => /www\\.douyin\\.com\\/(video|note|article)\\//.test(h)).filter(h => !h.includes('source=Baiduspider')).map(h => h.split('?')[0]))]; const scroller = document.querySelector('.route-scroll-container') || Array.from(document.querySelectorAll('body, body *')).filter(el => el.scrollHeight > el.clientHeight + 200).sort((a, b) => b.scrollHeight - a.scrollHeight)[0]; const rounds = []; let last = -1; let stable = 0; for (let i = 0; i < 40; i++) { const before = getWorks().length; scroller.scrollTop = scroller.scrollHeight; scroller.dispatchEvent(new Event('scroll', { bubbles: true })); await sleep(1800); const after = getWorks().length; rounds.push({ i: i + 1, before, after, scrollTop: scroller.scrollTop, scrollHeight: scroller.scrollHeight }); if (after === last) stable += 1; else stable = 0; last = after; if (stable >= 5) break; } const worksText = Array.from(document.querySelectorAll('*')).map(el => (el.innerText || '').trim()).find(t => /^作品\\s*\\d+$/.test(t)) || null; resolve({ title: document.title, url: location.href, worksText, count: getWorks().length, links: getWorks(), rounds }); })"
```

## Count Reconciliation

Parse `worksText` like `作品\n18` as the page-declared work count.

- If `count === worksN`: report success.
- If `count < worksN`: first suspect login not active or scroll not complete. Ask user to log in if login hints remain, or rerun scrolling.
- If `count > worksN`: check whether footer/trending links leaked in; restrict to `li a[href]` inside the profile work grid and filter out `source=Baiduspider`.
- Remember that Douyin work links may be `/video/`, `/note/`, or `/article/`. Do not count only `/video/` unless the user explicitly asks for video-only output.

## Login State Persistence

If asked to save login state, use local storageState or a persistent profile. Explain that this saves cookies/localStorage, not a plaintext password.

Suggested local storageState path:

```text
<CODEX_HOME>/auth/douyin-storage-state.json
```

Recommended persistent profile command:

```powershell
rtk bash <CODEX_HOME>/skills/playwright/scripts/playwright_cli.sh --session douyin-li-profile open "https://www.douyin.com/" --headed --profile=<CODEX_HOME>/auth/douyin-profile
```

Treat storageState/profile files as local credentials. Do not print their contents, sync them, or ask the user to share them.

## Reporting Template

Use concise output:

```text
页面：<title>
真实地址：<url>
页面显示：作品 <N>
提取结果：<count> 个作品链接
登录：已登录/需要登录/不确定

<link1>
<link2>
...
```

When login was needed, mention that count mismatch before login is expected and was resolved after login.

## Cleanup

After successful extraction and final reporting, close the browser session by default:

```powershell
rtk bash <CODEX_HOME>/skills/playwright/scripts/playwright_cli.sh --session douyin-work close
```

Do not close the browser while waiting for the user to log in. Keep it open only during login handoff or when the user explicitly requests that the page stay open.
