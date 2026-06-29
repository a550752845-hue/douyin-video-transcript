"""Extract Douyin author work links with bundled Playwright.

This replaces the older dependency on a separate Codex Playwright CLI skill.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def write_json_line(data: dict[str, Any]) -> None:
    print(json.dumps(data, ensure_ascii=False))


def ensure_playwright() -> Any:
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        raise RuntimeError("playwright is not installed; run scripts\\install.ps1 first") from exc
    return sync_playwright


def page_state(page: Any) -> dict[str, Any]:
    script = r"""
(() => {
  const article = document.querySelector('article');
  const bodyText = document.body.innerText || '';
  const worksText = Array.from(document.querySelectorAll('*'))
    .map(el => (el.innerText || '').trim())
    .find(t => /^\u4f5c\u54c1\s*\d+$/.test(t)) || null;
  return {
    url: location.href,
    title: document.title,
    hasLoginModal: !!article && /\u626b\u7801\u767b\u5f55|\u9a8c\u8bc1\u7801\u767b\u5f55|\u5bc6\u7801\u767b\u5f55/.test(article.innerText || ''),
    loggedInBlock: bodyText.includes('\u767b\u5f55\u540e\u67e5\u770b\u66f4\u591a\u4f5c\u54c1'),
    loginTextCount: (bodyText.match(/\u767b\u5f55/g) || []).length,
    worksText,
    liHrefCount: document.querySelectorAll('li a[href]').length
  };
})()
"""
    return page.evaluate(script)


def extract_links(page: Any) -> dict[str, Any]:
    script = r"""
new Promise(async resolve => {
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const normalize = h => h.startsWith('http') ? h : new URL(h, location.origin).href;
  const getWorks = () => [...new Set(Array.from(document.querySelectorAll('li a[href]'))
    .map(a => normalize(a.getAttribute('href')))
    .filter(h => /www\.douyin\.com\/(video|note|article)\//.test(h))
    .filter(h => !h.includes('source=Baiduspider'))
    .map(h => h.split('?')[0]))];
  const scroller = document.querySelector('.route-scroll-container') ||
    Array.from(document.querySelectorAll('body, body *'))
      .filter(el => el.scrollHeight > el.clientHeight + 200)
      .sort((a, b) => b.scrollHeight - a.scrollHeight)[0];
  const rounds = [];
  let last = -1;
  let stable = 0;
  for (let i = 0; i < 40; i++) {
    const before = getWorks().length;
    if (scroller) {
      scroller.scrollTop = scroller.scrollHeight;
      scroller.dispatchEvent(new Event('scroll', { bubbles: true }));
    } else {
      window.scrollTo(0, document.body.scrollHeight);
    }
    await sleep(1800);
    const after = getWorks().length;
    rounds.push({
      i: i + 1,
      before,
      after,
      scrollTop: scroller ? scroller.scrollTop : window.scrollY,
      scrollHeight: scroller ? scroller.scrollHeight : document.body.scrollHeight
    });
    if (after === last) stable += 1;
    else stable = 0;
    last = after;
    if (stable >= 5) break;
  }
  const worksText = Array.from(document.querySelectorAll('*'))
    .map(el => (el.innerText || '').trim())
    .find(t => /^\u4f5c\u54c1\s*\d+$/.test(t)) || null;
  const links = getWorks();
  resolve({
    title: document.title,
    url: location.href,
    worksText,
    count: links.length,
    videoCount: links.filter(h => /www\.douyin\.com\/video\//.test(h)).length,
    noteCount: links.filter(h => /www\.douyin\.com\/note\//.test(h)).length,
    articleCount: links.filter(h => /www\.douyin\.com\/article\//.test(h)).length,
    links,
    rounds
  });
})
"""
    return page.evaluate(script)


def works_number(works_text: str | None) -> int | None:
    if not works_text:
        return None
    match = re.search(r"\d+", works_text)
    return int(match.group(0)) if match else None


def open_context(playwright: Any, profile_dir: str, headless: bool = False) -> Any:
    Path(profile_dir).mkdir(parents=True, exist_ok=True)
    return playwright.chromium.launch_persistent_context(
        user_data_dir=profile_dir,
        headless=headless,
        locale="zh-CN",
        viewport={"width": 1365, "height": 900},
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125 Safari/537.36",
    )


def command_login(args: argparse.Namespace) -> int:
    sync_playwright = ensure_playwright()
    with sync_playwright() as p:
        context = open_context(p, args.profile_dir, headless=False)
        page = context.new_page()
        page.goto("https://www.douyin.com/", wait_until="domcontentloaded", timeout=60000)
        print("A Douyin browser window is open. Log in there, then press Enter here.")
        input()
        context.close()
    return 0


def command_extract(args: argparse.Namespace) -> int:
    sync_playwright = ensure_playwright()
    with sync_playwright() as p:
        context = open_context(p, args.profile_dir, headless=False)
        page = context.new_page()
        try:
            page.goto(args.url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(max(int(args.wait_ms), 1000))
            state = page_state(page)
            if state.get("loggedInBlock") or state.get("hasLoginModal"):
                if args.pause_on_login:
                    print("Login is required. Log in inside the opened browser window, then press Enter here.", file=sys.stderr)
                    input()
                    page.wait_for_timeout(2000)
                    state = page_state(page)
                if state.get("loggedInBlock") or state.get("hasLoginModal"):
                    write_json_line({"status": "LOGIN_REQUIRED", "state": state})
                    return 3
            result = extract_links(page)
            result["status"] = "OK"
            result["worksCount"] = works_number(result.get("worksText"))
            write_json_line(result)
            return 0
        finally:
            if not args.keep_browser_open:
                context.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Douyin profile work-link extractor.")
    sub = parser.add_subparsers(dest="command", required=True)

    login = sub.add_parser("login")
    login.add_argument("--profile-dir", required=True)

    extract = sub.add_parser("extract")
    extract.add_argument("url")
    extract.add_argument("--profile-dir", required=True)
    extract.add_argument("--wait-ms", type=int, default=3000)
    extract.add_argument("--pause-on-login", action="store_true")
    extract.add_argument("--keep-browser-open", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "login":
            return command_login(args)
        if args.command == "extract":
            return command_extract(args)
        parser.error(f"unknown command: {args.command}")
        return 2
    except Exception as exc:
        write_json_line({"status": "FAILED", "reason": type(exc).__name__, "message": str(exc)})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
