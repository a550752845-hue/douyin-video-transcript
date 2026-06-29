#!/usr/bin/env python3
"""Douyin single/batch transcript runner.

Keep stdout small. Full transcript text is written only to Markdown/JSON files.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import ctypes
import datetime as dt
import gc
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib import request


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125 Safari/537.36"
SKILL_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RUNS_DIR = SKILL_ROOT / "runs"
DEFAULT_OUTPUT_DIR = Path("D:/") / "\u77e5\u8bc6\u5e93"
ASR_THREAD_LOCAL = threading.local()
REGISTERED_DLL_DIRS: list[str] = []


class QuietYtdlpLogger:
    def debug(self, msg: str) -> None:
        pass

    def warning(self, msg: str) -> None:
        pass

    def error(self, msg: str) -> None:
        pass


@dataclass
class VideoJob:
    index: int
    input_url: str
    resolved_url: str
    aweme_id: str
    title: str
    author: str
    media_url: str
    duration: float | None
    webpage_url: str


@dataclass
class AudioTask:
    job: VideoJob
    audio_path: Path
    offset: float


def now_local() -> dt.datetime:
    return dt.datetime.now().astimezone()


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def write_lines(path: Path, rows: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(rows) + ("\n" if rows else ""), encoding="utf-8")


def clean_text(text: Any) -> str:
    value = "" if text is None else str(text)
    value = re.sub(r"[\u200b-\u200f\ufeff]", "", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value


def safe_name(text: Any, fallback: str = "untitled", limit: int = 40) -> str:
    value = clean_text(text) or fallback
    value = re.sub(r'[\\/:*?"<>|]', "-", value)
    value = re.sub(r"\s+", "", value).strip(". ")
    return (value[:limit] or fallback).strip(". ")


def canonical_url(aweme_id: str) -> str:
    return f"https://www.douyin.com/video/{aweme_id}"


def format_ts(seconds: float | int | None) -> str:
    value = max(float(seconds or 0), 0.0)
    total = int(value)
    h = total // 3600
    m = (total % 3600) // 60
    s = total % 60
    if h:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def read_text_or_arg(value: str) -> str:
    try:
        path = Path(value)
        if path.exists() and path.is_file():
            return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        pass
    return value


def extract_urls(text: str) -> list[str]:
    urls = re.findall(r"https?://[^\s<>\]\)）\"']+", text or "")
    result: list[str] = []
    seen: set[str] = set()
    for url in urls:
        value = url.rstrip(".,;!?)）]")
        if ("douyin.com" in value or "iesdouyin.com" in value) and value not in seen:
            result.append(value)
            seen.add(value)
    return result


def extract_aweme_ids(text: str) -> list[str]:
    patterns = [
        r"douyin\.com/video/(\d{16,22})",
        r"iesdouyin\.com/share/video/(\d{16,22})",
        r"[?&](?:aweme_id|video_id|group_id)=(\d{16,22})",
        r"(?:aweme_id|awemeId|video_id|group_id)[\"'=:\s]+(\d{16,22})",
        r"\b(\d{16,22})\b",
    ]
    ids: list[str] = []
    seen: set[str] = set()
    for pattern in patterns:
        for item in re.findall(pattern, text or ""):
            if item not in seen:
                ids.append(item)
                seen.add(item)
    return ids


def build_inputs(raw: str) -> list[str]:
    text = read_text_or_arg(raw)
    candidates = extract_urls(text)
    if not candidates:
        candidates = [canonical_url(item) for item in extract_aweme_ids(text)]
    if not candidates and raw.strip():
        candidates = [raw.strip()]
    return candidates


def input_aweme_id(value: str) -> str | None:
    ids = extract_aweme_ids(value)
    return ids[0] if ids else None


def resolve_url(url: str) -> str:
    try:
        req = request.Request(url, headers={"User-Agent": USER_AGENT})
        with request.urlopen(req, timeout=20) as resp:
            return resp.geturl()
    except Exception:
        return url


def require_executable(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise RuntimeError(f"{name} not found")
    return path


def register_cuda_dll_dirs() -> list[str]:
    if REGISTERED_DLL_DIRS or not hasattr(os, "add_dll_directory"):
        return REGISTERED_DLL_DIRS
    candidates: list[Path] = []
    for item in sys.path:
        if item and "site-packages" in item:
            root = Path(item)
            candidates.extend([
                root / "nvidia" / "cublas" / "bin",
                root / "nvidia" / "cuda_nvrtc" / "bin",
                root / "nvidia" / "cudnn" / "bin",
                root / "ctranslate2",
            ])
    for path in candidates:
        if path.exists() and str(path) not in REGISTERED_DLL_DIRS:
            os.add_dll_directory(str(path))
            os.environ["PATH"] = str(path) + os.pathsep + os.environ.get("PATH", "")
            REGISTERED_DLL_DIRS.append(str(path))
    return REGISTERED_DLL_DIRS


def assert_cuda_runtime_dlls() -> None:
    register_cuda_dll_dirs()
    missing: list[str] = []
    for dll in ("cublas64_12.dll", "cublasLt64_12.dll", "cudnn64_9.dll"):
        try:
            ctypes.CDLL(dll)
        except OSError:
            missing.append(dll)
    if missing:
        raise RuntimeError("missing CUDA runtime DLLs: " + ", ".join(missing))


def assert_cuda_ready() -> None:
    if importlib.util.find_spec("faster_whisper") is None:
        raise RuntimeError("faster-whisper is not installed")
    assert_cuda_runtime_dlls()
    try:
        import ctranslate2  # type: ignore
        if ctranslate2.get_cuda_device_count() < 1:
            raise RuntimeError("CTranslate2 sees no CUDA device")
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f"CUDA readiness check failed: {exc}") from exc


def query_gpu_stats(gpu_index: int = 0) -> dict[str, int]:
    nvidia_smi = require_executable("nvidia-smi")
    cmd = [
        nvidia_smi,
        f"--id={gpu_index}",
        "--query-gpu=utilization.gpu,memory.used,memory.total",
        "--format=csv,noheader,nounits",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "nvidia-smi failed")
    first = (proc.stdout.strip().splitlines() or [""])[0]
    parts = [int(float(item.strip())) for item in first.split(",")[:3]]
    if len(parts) != 3:
        raise RuntimeError(f"cannot parse nvidia-smi output: {first}")
    util, used, total = parts
    return {
        "gpu_index": gpu_index,
        "utilization_gpu": util,
        "memory_used_mb": used,
        "memory_total_mb": total,
        "memory_free_mb": max(total - used, 0),
    }


def asr_model_memory_mb(model_name: str, compute_type: str) -> int:
    name = model_name.lower()
    if "large" in name:
        base = 4800
    elif "medium" in name:
        base = 2600
    elif "small" in name:
        base = 1500
    elif "base" in name:
        base = 900
    else:
        base = 650
    if "int8" in compute_type.lower():
        base = int(base * 0.65)
    return base


def choose_asr_workers(args: argparse.Namespace, gpu: dict[str, int]) -> tuple[int, dict[str, Any]]:
    high_load = gpu["utilization_gpu"] >= args.high_gpu_util or gpu["memory_free_mb"] < args.high_gpu_free_vram_mb
    requested = max(1, int(args.high_load_workers if high_load else args.low_load_workers))
    per_worker_mb = asr_model_memory_mb(args.asr_model, args.compute_type)
    reserved_mb = max(int(args.gpu_reserved_vram_mb), 0)
    effective_free_mb = max(int(gpu["memory_free_mb"]) - reserved_mb, 0)
    capacity = max(effective_free_mb // max(per_worker_mb, 1), 1)
    selected = max(1, min(requested, capacity))
    return selected, {
        "high_load": high_load,
        "requested_workers": requested,
        "estimated_model_memory_mb": per_worker_mb,
        "reserved_vram_mb": reserved_mb,
        "effective_free_vram_mb": effective_free_mb,
        "memory_capacity_workers": capacity,
        "capacity_limited": selected < requested,
    }


def is_oom_error(exc: BaseException | str) -> bool:
    text = str(exc).lower()
    return "out of memory" in text or "cuda_error_out_of_memory" in text or "cublas" in text


def ytdlp_opts(args: argparse.Namespace, download: bool = False) -> dict[str, Any]:
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "verbose": False,
        "noplaylist": True,
        "http_headers": {"User-Agent": USER_AGENT, "Referer": "https://www.douyin.com/"},
        "socket_timeout": 30,
        "retries": 3,
        "logger": QuietYtdlpLogger(),
    }
    if not download:
        opts["skip_download"] = True
    if args.cookies_from_browser and args.cookies_from_browser.lower() != "none":
        opts["cookiesfrombrowser"] = (args.cookies_from_browser,)
    if args.cookie_file:
        opts["cookiefile"] = args.cookie_file
    return opts


def import_ytdlp() -> Any:
    if importlib.util.find_spec("yt_dlp") is None:
        raise RuntimeError("yt-dlp Python package is not installed")
    import yt_dlp  # type: ignore
    return yt_dlp


def media_url_from_info(info: dict[str, Any]) -> str | None:
    if isinstance(info.get("url"), str) and info["url"].startswith("http"):
        return info["url"]
    formats = info.get("formats")
    if isinstance(formats, list):
        candidates = []
        for item in formats:
            if not isinstance(item, dict):
                continue
            url = item.get("url")
            if not isinstance(url, str) or not url.startswith("http"):
                continue
            vcodec = item.get("vcodec")
            acodec = item.get("acodec")
            has_audio = acodec and acodec != "none"
            candidates.append((0 if has_audio else 1, item.get("height") or 0, url))
        if candidates:
            candidates.sort(key=lambda row: (row[0], -int(row[1] or 0)))
            return candidates[0][2]
    return None


def media_url_from_aweme(aweme: dict[str, Any]) -> str | None:
    video = aweme.get("video") if isinstance(aweme, dict) else None
    if not isinstance(video, dict):
        return None
    candidates: list[Any] = []
    for key in ("play_addr", "download_addr"):
        value = video.get(key)
        if isinstance(value, dict):
            candidates.extend(value.get("url_list") or [])
    bit_rate = video.get("bit_rate")
    if isinstance(bit_rate, list):
        for item in bit_rate:
            if isinstance(item, dict):
                value = item.get("play_addr")
                if isinstance(value, dict):
                    candidates.extend(value.get("url_list") or [])
    for url in candidates:
        if isinstance(url, str) and url.startswith("http"):
            return url.replace("playwm", "play")
    return None


def title_from_aweme(aweme: dict[str, Any]) -> str:
    return clean_text(aweme.get("desc") or aweme.get("caption") or aweme.get("title") or "")


def aweme_id_from_info(info: dict[str, Any], url: str) -> str:
    for value in (info.get("id"), info.get("display_id"), info.get("webpage_url"), url):
        ids = extract_aweme_ids(str(value or ""))
        if ids:
            return ids[0]
    raise RuntimeError("cannot determine aweme_id")


def new_playwright_metadata_context(playwright: Any, args: argparse.Namespace) -> tuple[Any | None, Any]:
    context_options = {
        "user_agent": USER_AGENT,
        "locale": "zh-CN",
        "viewport": {"width": 1365, "height": 900},
    }
    profile_dir = str(getattr(args, "metadata_profile_dir", "") or "").strip()
    if profile_dir:
        Path(profile_dir).mkdir(parents=True, exist_ok=True)
        context = playwright.chromium.launch_persistent_context(
            user_data_dir=profile_dir,
            headless=True,
            **context_options,
        )
        return None, context
    browser = playwright.chromium.launch(headless=True)
    return browser, browser.new_context(**context_options)


def metadata_from_playwright(url: str, index: int, args: argparse.Namespace, source_error: Exception | None = None) -> VideoJob:
    if importlib.util.find_spec("playwright") is None:
        raise RuntimeError("playwright is not installed; cannot fallback after metadata failure") from source_error
    from playwright.sync_api import sync_playwright  # type: ignore

    aweme_id_hint = (extract_aweme_ids(url) or [""])[0]
    detail_items: list[dict[str, Any]] = []
    resolved = url
    with sync_playwright() as p:
        browser, context = new_playwright_metadata_context(p, args)
        page = context.new_page()

        def on_response(resp: Any) -> None:
            if "/aweme/v1/web/aweme/detail/" not in resp.url:
                return
            try:
                data = resp.json()
            except Exception:
                return
            aweme = data.get("aweme_detail") or data.get("aweme")
            if isinstance(aweme, dict):
                detail_items.append(aweme)

        page.on("response", on_response)
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(max(int(args.metadata_wait_ms), 1000))
            resolved = page.url
        finally:
            context.close()
            if browser is not None:
                browser.close()
    detail = next((item for item in detail_items if str(item.get("aweme_id") or "") == aweme_id_hint), detail_items[0] if detail_items else None)
    if not detail:
        raise RuntimeError("playwright fallback captured no aweme detail") from source_error
    media_url = media_url_from_aweme(detail)
    if not media_url:
        raise RuntimeError("playwright fallback found no playable media URL") from source_error
    aweme_id = str(detail.get("aweme_id") or aweme_id_hint or "")
    if not re.fullmatch(r"\d{16,22}", aweme_id):
        raise RuntimeError("playwright fallback could not determine aweme_id") from source_error
    author = detail.get("author") if isinstance(detail.get("author"), dict) else {}
    duration_ms = None
    video = detail.get("video") if isinstance(detail.get("video"), dict) else {}
    if isinstance(video, dict):
        duration_ms = video.get("duration")
    duration = None
    try:
        duration = float(duration_ms) / 1000 if duration_ms else None
    except Exception:
        duration = None
    return VideoJob(
        index=index,
        input_url=url,
        resolved_url=resolved,
        aweme_id=aweme_id,
        title=title_from_aweme(detail) or aweme_id,
        author=clean_text(author.get("nickname") or author.get("unique_id") or author.get("uid") or "未知作者"),
        media_url=media_url,
        duration=duration,
        webpage_url=canonical_url(aweme_id),
    )


def video_job_from_aweme(detail: dict[str, Any], index: int, input_url: str, resolved_url: str) -> VideoJob:
    aweme_id_hint = (extract_aweme_ids(input_url) or [""])[0]
    media_url = media_url_from_aweme(detail)
    if not media_url:
        raise RuntimeError("aweme detail has no playable media URL")
    aweme_id = str(detail.get("aweme_id") or aweme_id_hint or "")
    if not re.fullmatch(r"\d{16,22}", aweme_id):
        raise RuntimeError("cannot determine aweme_id from aweme detail")
    author = detail.get("author") if isinstance(detail.get("author"), dict) else {}
    duration_ms = None
    video = detail.get("video") if isinstance(detail.get("video"), dict) else {}
    if isinstance(video, dict):
        duration_ms = video.get("duration")
    duration = None
    try:
        duration = float(duration_ms) / 1000 if duration_ms else None
    except Exception:
        duration = None
    return VideoJob(
        index=index,
        input_url=input_url,
        resolved_url=resolved_url,
        aweme_id=aweme_id,
        title=title_from_aweme(detail) or aweme_id,
        author=clean_text(author.get("nickname") or author.get("unique_id") or author.get("uid") or "未知作者"),
        media_url=media_url,
        duration=duration,
        webpage_url=canonical_url(aweme_id),
    )


def metadata_from_playwright_batch(
    items: list[tuple[int, str]],
    args: argparse.Namespace,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
) -> tuple[list[VideoJob], list[dict[str, Any]]]:
    if not items:
        return [], []
    if importlib.util.find_spec("playwright") is None:
        return [], [{"input_url": url, "stage": "metadata", "reason": "playwright_missing", "message": "playwright is not installed"} for _, url in items]
    from playwright.sync_api import sync_playwright  # type: ignore

    jobs: list[VideoJob] = []
    failures: list[dict[str, Any]] = []
    wait_ms = max(int(args.metadata_wait_ms), 1000)
    goto_timeout_ms = max(int(getattr(args, "metadata_goto_timeout_ms", 20000)), 5000)
    early_zero_limit = max(int(getattr(args, "metadata_zero_hit_limit", 12)), 0)
    with sync_playwright() as p:
        browser, context = new_playwright_metadata_context(p, args)
        try:
            for processed, (index, url) in enumerate(items, start=1):
                if early_zero_limit and processed > early_zero_limit and not jobs:
                    for remaining_index, remaining_url in items[processed - 1:]:
                        failures.append({
                            "input_url": remaining_url,
                            "stage": "metadata",
                            "reason": "playwright_zero_hit_limit",
                            "message": f"stopped Playwright attempt after {early_zero_limit} consecutive zero-hit items",
                        })
                    if progress_callback is not None:
                        progress_callback({
                            "processed_count": len(items),
                            "input_count": len(items),
                            "resolved_count": len(jobs),
                            "failed_count": len(failures),
                            "last_index": index,
                            "last_url": url,
                            "early_stopped": True,
                        })
                    break
                detail_items: list[dict[str, Any]] = []
                aweme_id_hint = input_aweme_id(url)
                page = context.new_page()

                def on_response(resp: Any) -> None:
                    if "/aweme/v1/web/aweme/detail/" not in resp.url:
                        return
                    try:
                        data = resp.json()
                    except Exception:
                        return
                    aweme = data.get("aweme_detail") or data.get("aweme")
                    if isinstance(aweme, dict):
                        detail_items.append(aweme)

                page.on("response", on_response)
                try:
                    goto_error: Exception | None = None
                    try:
                        page.goto(url, wait_until="domcontentloaded", timeout=goto_timeout_ms)
                    except Exception as exc:
                        goto_error = exc
                    deadline = time.time() + wait_ms / 1000
                    while time.time() < deadline:
                        detail = next((item for item in detail_items if str(item.get("aweme_id") or "") == aweme_id_hint), detail_items[0] if detail_items else None)
                        if detail:
                            jobs.append(video_job_from_aweme(detail, index, url, page.url))
                            break
                        page.wait_for_timeout(250)
                    else:
                        if goto_error:
                            raise RuntimeError(f"{type(goto_error).__name__}: {str(goto_error)[:500]}")
                        raise RuntimeError("captured no aweme detail")
                except Exception as exc:
                    failures.append({"input_url": url, "stage": "metadata", "reason": type(exc).__name__, "message": str(exc)[:1200]})
                finally:
                    page.close()
                    if progress_callback is not None:
                        progress_callback({
                            "processed_count": processed,
                            "input_count": len(items),
                            "resolved_count": len(jobs),
                            "failed_count": len(failures),
                            "last_index": index,
                            "last_url": url,
                        })
        finally:
            context.close()
            if browser is not None:
                browser.close()
    return jobs, failures


def clone_args(args: argparse.Namespace, **overrides: Any) -> argparse.Namespace:
    data = vars(args).copy()
    data.update(overrides)
    return argparse.Namespace(**data)


def add_unique_jobs(jobs: list[VideoJob], seen_ids: set[str], new_jobs: list[VideoJob]) -> int:
    added = 0
    for job in new_jobs:
        if job.aweme_id in seen_ids:
            continue
        seen_ids.add(job.aweme_id)
        jobs.append(job)
        added += 1
    return added


def failed_metadata_inputs(items: list[tuple[int, str]], failures: list[dict[str, Any]]) -> list[tuple[int, str]]:
    failed_urls = {str(item.get("input_url") or "") for item in failures}
    return [(index, url) for index, url in items if url in failed_urls]


def metadata_from_ytdlp_batch(
    items: list[tuple[int, str]],
    args: argparse.Namespace,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
) -> tuple[list[VideoJob], list[dict[str, Any]]]:
    jobs: list[VideoJob] = []
    failures: list[dict[str, Any]] = []
    if not items:
        return jobs, failures
    max_workers = max(int(args.metadata_workers), 1)
    if max_workers == 1:
        for processed, (index, url) in enumerate(items, start=1):
            try:
                jobs.append(extract_metadata(url, index, args))
            except Exception as exc:
                failures.append({"input_url": url, "stage": "metadata", "reason": type(exc).__name__, "message": str(exc)[:1200]})
            if progress_callback is not None:
                progress_callback({
                    "processed_count": processed,
                    "input_count": len(items),
                    "resolved_count": len(jobs),
                    "failed_count": len(failures),
                    "last_index": index,
                    "last_url": url,
                })
        return jobs, failures
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(int(args.metadata_workers), 1), thread_name_prefix="dantiao-metadata") as executor:
        future_inputs = {executor.submit(extract_metadata, url, index, args): url for index, url in items}
        for processed, future in enumerate(concurrent.futures.as_completed(list(future_inputs)), start=1):
            url = future_inputs[future]
            try:
                jobs.append(future.result())
            except Exception as exc:
                failures.append({"input_url": url, "stage": "metadata", "reason": type(exc).__name__, "message": str(exc)[:1200]})
            if progress_callback is not None:
                progress_callback({
                    "processed_count": processed,
                    "input_count": len(items),
                    "resolved_count": len(jobs),
                    "failed_count": len(failures),
                    "last_url": url,
                })
    return jobs, failures


def resolve_metadata_jobs(
    metadata_inputs: list[tuple[int, str]],
    args: argparse.Namespace,
    jobs: list[VideoJob],
    seen_ids: set[str],
    state_path: Path | None = None,
    state: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    failures: list[dict[str, Any]] = []
    retry_report: list[dict[str, Any]] = []
    pending = list(metadata_inputs)

    def record_attempt(report: dict[str, Any]) -> None:
        retry_report.append(report)
        if state is not None and state_path is not None:
            state["metadata_retry_report"] = retry_report
            state["metadata_pending"] = report.get("failed_count", 0)
            state["metadata_resolved"] = len(jobs)
            write_json(state_path, state)

    def record_progress(report: dict[str, Any]) -> None:
        if state is not None and state_path is not None:
            state["metadata_current_attempt"] = report
            state["metadata_retry_report"] = retry_report
            state["metadata_resolved"] = len(jobs)
            write_json(state_path, state)

    if pending and args.metadata_backend in {"playwright", "auto"}:
        first_wait_ms = min(max(int(args.metadata_wait_ms), 1000), 3000) if not getattr(args, "no_metadata_retry", False) else max(int(args.metadata_wait_ms), 1000)
        wait_values = [first_wait_ms]
        if not getattr(args, "no_metadata_retry", False):
            for wait_ms in (10000, 15000):
                if wait_ms > wait_values[-1]:
                    wait_values.append(wait_ms)
        for attempt, wait_ms in enumerate(wait_values, start=1):
            if not pending:
                break
            if (
                args.metadata_backend == "auto"
                and not getattr(args, "no_metadata_retry", False)
                and attempt >= 3
                and len(retry_report) >= 2
                and retry_report[-1].get("resolved_count") == 0
                and retry_report[-2].get("resolved_count") == 0
            ):
                record_attempt({
                    "backend": "playwright",
                    "attempt": attempt,
                    "wait_ms": wait_ms,
                    "input_count": len(pending),
                    "resolved_count": 0,
                    "added_count": 0,
                    "failed_count": len(pending),
                    "skipped": True,
                    "message": "skipped after two zero-hit Playwright attempts",
                })
                break
            attempt_args = clone_args(args, metadata_wait_ms=wait_ms)
            input_count = len(pending)
            record_progress({
                "backend": "playwright",
                "attempt": attempt,
                "wait_ms": wait_ms,
                "input_count": input_count,
                "status": "running",
            })
            def progress_callback(progress: dict[str, Any]) -> None:
                progress_report = {
                    "backend": "playwright",
                    "attempt": attempt,
                    "wait_ms": wait_ms,
                    "status": "running",
                }
                progress_report.update(progress)
                progress_report["total_resolved_count"] = len(jobs) + int(progress.get("resolved_count", 0))
                record_progress(progress_report)

            batch_jobs, batch_failures = metadata_from_playwright_batch(pending, attempt_args, progress_callback)
            added = add_unique_jobs(jobs, seen_ids, batch_jobs)
            record_attempt({
                "backend": "playwright",
                "attempt": attempt,
                "wait_ms": wait_ms,
                "input_count": input_count,
                "resolved_count": len(batch_jobs),
                "added_count": added,
                "failed_count": len(batch_failures),
            })
            pending = failed_metadata_inputs(pending, batch_failures)
            failures = batch_failures
            if not pending:
                failures = []
                break
            if (
                args.metadata_backend == "auto"
                and not getattr(args, "no_metadata_retry", False)
                and len(batch_jobs) == 0
                and input_count >= 10
            ):
                record_attempt({
                    "backend": "playwright",
                    "attempt": attempt + 1,
                    "wait_ms": wait_values[min(attempt, len(wait_values) - 1)] if wait_values else wait_ms,
                    "input_count": len(pending),
                    "resolved_count": 0,
                    "added_count": 0,
                    "failed_count": len(pending),
                    "skipped": True,
                    "message": "skipped remaining Playwright attempts after a zero-hit batch",
                })
                break
        if args.metadata_backend == "playwright":
            return retry_report, failures

    if pending and args.metadata_backend in {"ytdlp", "auto"}:
        input_count = len(pending)
        ytdlp_args = clone_args(args, metadata_workers=1) if args.metadata_backend == "auto" and not getattr(args, "no_metadata_retry", False) else args
        record_progress({
            "backend": "ytdlp",
            "attempt": 1,
            "workers": max(int(ytdlp_args.metadata_workers), 1),
            "input_count": input_count,
            "status": "running",
        })
        def progress_callback(progress: dict[str, Any]) -> None:
            progress_report = {
                "backend": "ytdlp",
                "attempt": 1,
                "workers": max(int(ytdlp_args.metadata_workers), 1),
                "status": "running",
            }
            progress_report.update(progress)
            progress_report["total_resolved_count"] = len(jobs) + int(progress.get("resolved_count", 0))
            record_progress(progress_report)

        ytdlp_jobs, ytdlp_failures = metadata_from_ytdlp_batch(pending, ytdlp_args, progress_callback)
        added = add_unique_jobs(jobs, seen_ids, ytdlp_jobs)
        record_attempt({
            "backend": "ytdlp",
            "attempt": 1,
            "workers": max(int(ytdlp_args.metadata_workers), 1),
            "input_count": input_count,
            "resolved_count": len(ytdlp_jobs),
            "added_count": added,
            "failed_count": len(ytdlp_failures),
        })
        failures = ytdlp_failures
        pending = failed_metadata_inputs(pending, ytdlp_failures)

    return retry_report, failures


def extract_metadata(url: str, index: int, args: argparse.Namespace) -> VideoJob:
    yt_dlp = import_ytdlp()
    resolved = resolve_url(url) if ("v.douyin.com" in url or "iesdouyin.com" in url) else url
    try:
        with yt_dlp.YoutubeDL(ytdlp_opts(args, download=False)) as ydl:
            info = ydl.extract_info(resolved, download=False)
    except Exception as exc:
        if args.no_playwright_fallback:
            raise
        return metadata_from_playwright(resolved, index, args, exc)
    if not isinstance(info, dict):
        raise RuntimeError("yt-dlp returned no metadata")
    media_url = media_url_from_info(info)
    if not media_url:
        raise RuntimeError("no playable media URL found")
    aweme_id = aweme_id_from_info(info, resolved)
    title = clean_text(info.get("title") or info.get("description") or aweme_id)
    author = clean_text(info.get("uploader") or info.get("creator") or info.get("channel") or info.get("uploader_id") or "未知作者")
    duration = info.get("duration")
    try:
        duration_value = float(duration) if duration is not None else None
    except Exception:
        duration_value = None
    return VideoJob(
        index=index,
        input_url=url,
        resolved_url=resolved,
        aweme_id=aweme_id,
        title=title or aweme_id,
        author=author or "未知作者",
        media_url=media_url,
        duration=duration_value,
        webpage_url=info.get("webpage_url") or canonical_url(aweme_id),
    )


def make_run_dir(args: argparse.Namespace, raw_input: str) -> Path:
    stamp = now_local().strftime("%Y%m%d-%H%M%S")
    digest = hashlib.sha1(raw_input.encode("utf-8", errors="ignore")).hexdigest()[:8]
    root = Path(args.runs_dir or DEFAULT_RUNS_DIR)
    run_dir = root / f"{stamp}-{digest}"
    if run_dir.exists():
        run_dir = root / f"{stamp}-{digest}-{time.time_ns() % 1000000:06d}"
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir


def output_md_path(job: VideoJob, output_dir: Path, force: bool) -> Path:
    date_part = now_local().date().isoformat()
    filename = f"{date_part}_{safe_name(job.author, '未知作者', 24)}_{safe_name(job.title, job.aweme_id, 40)}_{job.aweme_id}.md"
    path = output_dir / filename
    if force or not path.exists():
        return path
    return path


def find_existing_output(aweme_id: str, output_dir: Path) -> Path | None:
    if not output_dir.exists():
        return None
    matches = sorted(output_dir.glob(f"*_{aweme_id}.md"))
    return matches[0] if matches else None


def ffmpeg_extract_audio_chunks(job: VideoJob, run_dir: Path, args: argparse.Namespace) -> list[AudioTask]:
    ffmpeg = require_executable("ffmpeg")
    audio_dir = run_dir / "audio" / job.aweme_id
    audio_dir.mkdir(parents=True, exist_ok=True)
    chunk_pattern = audio_dir / "chunk_%05d.wav"
    segment_seconds = max(int(args.chunk_seconds), 30)
    headers = "User-Agent: " + USER_AGENT + "\r\nReferer: https://www.douyin.com/\r\n"
    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-headers",
        headers,
        "-i",
        job.media_url,
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-f",
        "segment",
        "-segment_time",
        str(segment_seconds),
        "-reset_timestamps",
        "1",
        str(chunk_pattern),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=max(int((job.duration or 300) * 3), 300))
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "ffmpeg audio extraction failed")
    chunks = sorted(audio_dir.glob("chunk_*.wav"))
    if not chunks:
        raise RuntimeError("ffmpeg produced no audio chunks")
    return [AudioTask(job=job, audio_path=path, offset=index * segment_seconds) for index, path in enumerate(chunks)]


def get_asr_model(args: argparse.Namespace) -> Any:
    key = (args.asr_model, args.gpu_index, args.compute_type)
    if getattr(ASR_THREAD_LOCAL, "key", None) != key:
        from faster_whisper import WhisperModel  # type: ignore
        ASR_THREAD_LOCAL.model = WhisperModel(
            args.asr_model,
            device="cuda",
            device_index=args.gpu_index,
            compute_type=args.compute_type,
            cpu_threads=0,
            num_workers=1,
        )
        ASR_THREAD_LOCAL.key = key
    return ASR_THREAD_LOCAL.model


def transcribe_audio_task(task: AudioTask, args: argparse.Namespace) -> dict[str, Any]:
    model = get_asr_model(args)
    try:
        language = None if args.language.lower() == "auto" else args.language
        segments_iter, info = model.transcribe(str(task.audio_path), language=language, vad_filter=True)
        segments: list[dict[str, Any]] = []
        for segment in segments_iter:
            text = clean_text(segment.text)
            if not text:
                continue
            segments.append({
                "start": float(segment.start) + task.offset,
                "end": float(segment.end) + task.offset,
                "text": text,
            })
        return {
            "aweme_id": task.job.aweme_id,
            "audio": str(task.audio_path),
            "offset": task.offset,
            "language": getattr(info, "language", args.language),
            "duration": getattr(info, "duration", None),
            "segments": segments,
        }
    finally:
        gc.collect()


def render_markdown(job: VideoJob, transcript: dict[str, Any], args: argparse.Namespace, worker_plan: dict[str, Any]) -> str:
    created = now_local().isoformat(timespec="seconds")
    source_url = job.webpage_url or canonical_url(job.aweme_id)
    title = clean_text(job.title) or job.aweme_id
    author = clean_text(job.author) or "未知作者"
    lines = [
        "---",
        'source: "douyin"',
        'type: "transcript"',
        f'aweme_id: "{job.aweme_id}"',
        f'author: "{author.replace(chr(34), chr(39))}"',
        f'title: "{title.replace(chr(34), chr(39))}"',
        f'source_url: "{source_url}"',
        f'created: "{created}"',
        f'asr_model: "faster-whisper-{args.asr_model}"',
        'asr_device: "cuda"',
        f'asr_compute_type: "{args.compute_type}"',
        "tags:",
        "  - 平台/抖音",
        "  - 类型/逐字稿",
        "  - 状态/未处理",
        "---",
        "",
        f"# {title}",
        "",
        "## 元信息",
        "",
        "- 平台：抖音",
        f"- 作者：{author}",
        f"- 原链接：{source_url}",
        f"- 视频 ID：{job.aweme_id}",
        f"- 转写时间：{created}",
        f"- ASR：faster-whisper {args.asr_model} / CUDA / {args.compute_type}",
        f"- 并行：{worker_plan.get('selected_workers')} workers",
        "",
        "## 逐字稿",
        "",
    ]
    for item in transcript.get("segments") or []:
        lines.append(f"[{format_ts(item.get('start'))} - {format_ts(item.get('end'))}] {clean_text(item.get('text'))}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def build_transcript(job: VideoJob, chunk_results: list[dict[str, Any]], args: argparse.Namespace) -> dict[str, Any]:
    segments: list[dict[str, Any]] = []
    languages: list[str] = []
    for row in sorted(chunk_results, key=lambda item: float(item.get("offset") or 0)):
        segments.extend(row.get("segments") or [])
        lang = row.get("language")
        if lang and lang not in languages:
            languages.append(str(lang))
    segments.sort(key=lambda item: (float(item.get("start") or 0), float(item.get("end") or 0)))
    full_text = "\n".join(clean_text(item.get("text")) for item in segments if clean_text(item.get("text"))).strip()
    return {
        "aweme_id": job.aweme_id,
        "source_url": job.webpage_url or canonical_url(job.aweme_id),
        "title": job.title,
        "author": job.author,
        "duration": job.duration,
        "language": languages[0] if languages else args.language,
        "model": args.asr_model,
        "device": "cuda",
        "compute_type": args.compute_type,
        "chars": len(full_text),
        "segment_count": len(segments),
        "text": full_text,
        "segments": segments,
    }


def safe_remove(path: Path, run_dir: Path) -> bool:
    try:
        resolved = path.resolve()
        root = run_dir.resolve()
        if resolved == root or root not in resolved.parents:
            return False
        if resolved.is_dir():
            shutil.rmtree(resolved)
        elif resolved.exists():
            resolved.unlink()
        return True
    except Exception:
        return False


def preflight(args: argparse.Namespace) -> dict[str, Any]:
    require_executable("ffmpeg")
    assert_cuda_ready()
    gpu = query_gpu_stats(args.gpu_index)
    workers, worker_selection = choose_asr_workers(args, gpu)
    return {
        "mode": "gpu-only",
        "device": "cuda",
        "gpu_index": args.gpu_index,
        "model": args.asr_model,
        "compute_type": args.compute_type,
        "selected_workers": workers,
        "worker_selection": worker_selection,
        "gpu_before": gpu,
        "high_load_rule": {
            "utilization_gpu_gte": args.high_gpu_util,
            "memory_free_mb_lt": args.high_gpu_free_vram_mb,
            "high_load_workers": args.high_load_workers,
            "low_load_workers": args.low_load_workers,
        },
    }


def write_failure(run_dir: Path, error: dict[str, Any]) -> None:
    write_json(run_dir / "failure.json", error)
    lines = [
        "# 抖音逐字稿失败报告",
        "",
        f"- 时间：{now_local().isoformat(timespec='seconds')}",
        f"- 阶段：{error.get('stage')}",
        f"- 原因：{error.get('reason')}",
        f"- 信息：{error.get('message')}",
        "",
    ]
    (run_dir / "failure.md").write_text("\n".join(lines), encoding="utf-8")


def slim_outputs(outputs: list[dict[str, Any]], limit: int = 5) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in outputs[:limit]:
        rows.append({
            "aweme_id": item.get("aweme_id"),
            "status": item.get("status"),
            "output_md": item.get("output_md"),
            "chars": item.get("chars"),
            "segments": item.get("segments"),
        })
    return rows


def load_metadata_cache(path: str) -> tuple[list[VideoJob], list[dict[str, Any]]]:
    if not path:
        return [], []
    cache_path = Path(path)
    data = json.loads(cache_path.read_text(encoding="utf-8"))
    raw_jobs = data.get("resolved_jobs") or []
    jobs: list[VideoJob] = []
    failures: list[dict[str, Any]] = []
    for item in raw_jobs:
        if not isinstance(item, dict):
            continue
        media_url = str(item.get("media_url") or "")
        if not media_url or media_url == "<hidden>":
            failures.append({
                "stage": "metadata_cache",
                "reason": "hidden_media_url",
                "message": f"metadata cache cannot be reused without media_url: {cache_path}",
            })
            continue
        try:
            jobs.append(VideoJob(
                index=int(item.get("index") or 0),
                input_url=str(item.get("input_url") or ""),
                resolved_url=str(item.get("resolved_url") or item.get("input_url") or ""),
                aweme_id=str(item.get("aweme_id") or ""),
                title=str(item.get("title") or item.get("aweme_id") or ""),
                author=str(item.get("author") or ""),
                media_url=media_url,
                duration=float(item["duration"]) if item.get("duration") is not None else None,
                webpage_url=str(item.get("webpage_url") or ""),
            ))
        except Exception as exc:
            failures.append({"stage": "metadata_cache", "reason": type(exc).__name__, "message": str(exc)[:1200]})
    jobs = [job for job in jobs if job.aweme_id and job.media_url]
    return jobs, failures


def run(args: argparse.Namespace) -> int:
    raw_input = args.input
    run_dir = make_run_dir(args, raw_input)
    output_dir = Path(args.output_dir or DEFAULT_OUTPUT_DIR)
    output_dir.mkdir(parents=True, exist_ok=True)
    started = time.time()
    state: dict[str, Any] = {
        "run_id": run_dir.name,
        "run_dir": str(run_dir),
        "status": "RUNNING",
        "read_next": ["summary.json"],
    }
    write_json(run_dir / "state.json", state)
    write_json(run_dir / "input.json", {"input": raw_input, "created": now_local().isoformat(timespec="seconds")})

    outputs: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    try:
        inputs = build_inputs(raw_input)
        if not inputs:
            raise RuntimeError("no Douyin URL or aweme_id found")

        worker_plan = preflight(args)
        jobs: list[VideoJob] = []
        seen_ids: set[str] = set()
        metadata_inputs: list[tuple[int, str]] = []
        skipped = 0
        if args.metadata_cache_file:
            cached_jobs, cache_failures = load_metadata_cache(args.metadata_cache_file)
            jobs.extend(cached_jobs)
            seen_ids.update(job.aweme_id for job in cached_jobs)
            failures.extend(cache_failures)
            state["metadata_cache_file"] = args.metadata_cache_file
            state["metadata_resolved"] = len(jobs)
            write_json(run_dir / "state.json", state)
        for index, url in enumerate(inputs, start=1):
            aweme_id = input_aweme_id(url)
            if aweme_id and aweme_id in seen_ids:
                continue
            if aweme_id:
                existing = None if args.force else find_existing_output(aweme_id, output_dir)
                if existing:
                    skipped += 1
                    seen_ids.add(aweme_id)
                    outputs.append({
                        "aweme_id": aweme_id,
                        "status": "skipped_existing",
                        "output_md": str(existing),
                        "title": existing.stem,
                        "author": "",
                    })
                    continue
            metadata_inputs.append((index, url))

        metadata_retry_report: list[dict[str, Any]] = []
        metadata_failures: list[dict[str, Any]] = []
        if metadata_inputs:
            metadata_retry_report, metadata_failures = resolve_metadata_jobs(
                metadata_inputs,
                args,
                jobs,
                seen_ids,
                run_dir / "state.json",
                state,
            )
        failures.extend(metadata_failures)
        jobs.sort(key=lambda item: item.index)
        metadata_failed_links_file = None
        if metadata_failures:
            metadata_failed_links_file = run_dir / "metadata_failed_links.txt"
            write_lines(metadata_failed_links_file, [str(item.get("input_url") or "") for item in metadata_failures if item.get("input_url")])
        write_json(run_dir / "metadata_retry_report.json", metadata_retry_report)
        metadata_cache_path = run_dir / "metadata_cache.json"
        write_json(metadata_cache_path, {"resolved_jobs": [job.__dict__ for job in jobs]})

        if args.dry_run:
            write_jsonl(run_dir / "outputs.jsonl", outputs)
            summary = {
                "run_id": run_dir.name,
                "status": "DRY_RUN",
                "input_count": len(inputs),
                "resolved_jobs": [job.__dict__ | {"media_url": "<hidden>"} for job in jobs],
                "skipped_existing": skipped,
                "outputs_preview": slim_outputs(outputs),
                "outputs_file": str(run_dir / "outputs.jsonl") if outputs else None,
                "failures": failures,
                "metadata_retry_report": metadata_retry_report,
                "metadata_failed_links_file": str(metadata_failed_links_file) if metadata_failed_links_file else None,
                "metadata_cache_file": str(metadata_cache_path),
                "worker_plan": worker_plan,
            }
            write_json(run_dir / "summary.json", summary)
            state.update({"status": "DRY_RUN", "counts": {"input": len(inputs), "resolved": len(jobs), "skipped_existing": skipped, "failed": len(failures)}})
            write_json(run_dir / "state.json", state)
            print(json.dumps({"run_dir": str(run_dir), "state": str(run_dir / "state.json"), "status": "DRY_RUN"}, ensure_ascii=False))
            return 0

        active_jobs: list[VideoJob] = []
        for job in jobs:
            existing = None if args.force else find_existing_output(job.aweme_id, output_dir)
            if existing:
                skipped += 1
                outputs.append({
                    "aweme_id": job.aweme_id,
                    "status": "skipped_existing",
                    "output_md": str(existing),
                    "title": job.title,
                    "author": job.author,
                })
            else:
                active_jobs.append(job)

        all_tasks: list[AudioTask] = []
        if active_jobs:
            with concurrent.futures.ThreadPoolExecutor(max_workers=max(int(args.media_workers), 1), thread_name_prefix="dantiao-media") as executor:
                future_map = {executor.submit(ffmpeg_extract_audio_chunks, job, run_dir, args): job for job in active_jobs}
                for future in concurrent.futures.as_completed(future_map):
                    job = future_map[future]
                    try:
                        all_tasks.extend(future.result())
                    except Exception as exc:
                        failures.append({"aweme_id": job.aweme_id, "stage": "audio", "reason": type(exc).__name__, "message": str(exc)[:1200]})

        chunk_results_by_id: dict[str, list[dict[str, Any]]] = {job.aweme_id: [] for job in active_jobs}
        task_failures: list[AudioTask] = []
        workers = min(max(int(worker_plan["selected_workers"]), 1), max(len(all_tasks), 1))
        pending = list(all_tasks)
        while pending:
            oom_tasks: list[AudioTask] = []
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers, thread_name_prefix="dantiao-asr") as executor:
                future_map = {executor.submit(transcribe_audio_task, task, args): task for task in pending}
                pending = []
                for future in concurrent.futures.as_completed(future_map):
                    task = future_map[future]
                    try:
                        result = future.result()
                        chunk_results_by_id.setdefault(task.job.aweme_id, []).append(result)
                    except Exception as exc:
                        if is_oom_error(exc):
                            oom_tasks.append(task)
                        else:
                            failures.append({"aweme_id": task.job.aweme_id, "stage": "asr", "reason": type(exc).__name__, "message": str(exc)[:1200]})
            if oom_tasks and workers > 1:
                workers = max(1, 4 if workers > 4 else 2 if workers > 2 else 1)
                worker_plan["selected_workers"] = workers
                worker_plan.setdefault("oom_reductions", []).append(workers)
                pending = oom_tasks
                continue
            task_failures.extend(oom_tasks)
            for task in oom_tasks:
                failures.append({"aweme_id": task.job.aweme_id, "stage": "asr", "reason": "cuda_oom", "message": "CUDA out of memory at minimum worker count; no CPU fallback used"})
            break

        transcripts_dir = run_dir / "transcripts"
        for job in active_jobs:
            job_failures = [item for item in failures if item.get("aweme_id") == job.aweme_id]
            if job_failures:
                continue
            chunks = chunk_results_by_id.get(job.aweme_id) or []
            if not chunks:
                failures.append({"aweme_id": job.aweme_id, "stage": "asr", "reason": "no_segments", "message": "no transcript chunks were produced"})
                continue
            transcript = build_transcript(job, chunks, args)
            transcript_path = transcripts_dir / f"{job.aweme_id}.json"
            write_json(transcript_path, transcript)
            md_path = output_md_path(job, output_dir, args.force)
            md_path.parent.mkdir(parents=True, exist_ok=True)
            md_path.write_text(render_markdown(job, transcript, args, worker_plan), encoding="utf-8")
            outputs.append({
                "aweme_id": job.aweme_id,
                "status": "done",
                "output_md": str(md_path),
                "transcript_json": str(transcript_path),
                "title": job.title,
                "author": job.author,
                "chars": transcript["chars"],
                "segments": transcript["segment_count"],
            })

        if not args.keep_media:
            safe_remove(run_dir / "audio", run_dir)

        try:
            worker_plan["gpu_after"] = query_gpu_stats(args.gpu_index)
        except Exception as exc:
            worker_plan["gpu_after_error"] = str(exc)[:500]

        write_jsonl(run_dir / "failures.jsonl", failures)
        write_jsonl(run_dir / "outputs.jsonl", outputs)
        status = "DONE" if outputs and not failures else "PARTIAL" if outputs else "FAILED"
        counts = {
            "input": len(inputs),
            "resolved": len(jobs),
            "done": len([item for item in outputs if item.get("status") == "done"]),
            "skipped_existing": skipped,
            "failed": len(failures),
        }
        summary = {
            "run_id": run_dir.name,
            "status": status,
            "counts": counts,
            "output_dir": str(output_dir),
            "outputs_preview": slim_outputs(outputs),
            "outputs_file": str(run_dir / "outputs.jsonl"),
            "failures_file": str(run_dir / "failures.jsonl") if failures else None,
            "metadata_retry_report": metadata_retry_report,
            "metadata_failed_links_file": str(metadata_failed_links_file) if metadata_failed_links_file else None,
            "metadata_cache_file": str(metadata_cache_path),
            "worker_plan": worker_plan,
            "elapsed_seconds": round(time.time() - started, 2),
        }
        write_json(run_dir / "summary.json", summary)
        state.update({
            "status": status,
            "counts": counts,
            "read_next": ["summary.json", "failures.jsonl" if failures else ""],
            "outputs": [item.get("output_md") for item in outputs if item.get("output_md")],
        })
        state["read_next"] = [item for item in state["read_next"] if item]
        write_json(run_dir / "state.json", state)
        print(json.dumps({"run_dir": str(run_dir), "state": str(run_dir / "state.json"), "summary": str(run_dir / "summary.json"), "status": status, "counts": counts}, ensure_ascii=False))
        return 0 if outputs else 1
    except Exception as exc:
        error = {"stage": "run", "reason": type(exc).__name__, "message": str(exc)[:2000]}
        write_failure(run_dir, error)
        state.update({"status": "FAILED", "counts": {"done": len(outputs), "failed": len(failures) + 1}, "read_next": ["failure.json", "failure.md"]})
        write_json(run_dir / "state.json", state)
        print(json.dumps({"run_dir": str(run_dir), "state": str(run_dir / "state.json"), "status": "FAILED", "error": error}, ensure_ascii=False), file=sys.stderr)
        return 1


def doctor(args: argparse.Namespace) -> int:
    checks: dict[str, Any] = {}
    for exe in ("ffmpeg", "nvidia-smi"):
        checks[exe] = shutil.which(exe) or "missing"
    checks["yt_dlp"] = importlib.util.find_spec("yt_dlp") is not None
    checks["faster_whisper"] = importlib.util.find_spec("faster_whisper") is not None
    checks["playwright"] = importlib.util.find_spec("playwright") is not None
    if checks["playwright"]:
        try:
            from playwright.sync_api import sync_playwright  # type: ignore
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                browser.close()
            checks["playwright_chromium"] = True
        except Exception as exc:
            checks["playwright_chromium"] = False
            checks["playwright_error"] = str(exc)
    try:
        assert_cuda_ready()
        checks["cuda_ready"] = True
    except Exception as exc:
        checks["cuda_ready"] = False
        checks["cuda_error"] = str(exc)
    try:
        checks["gpu"] = query_gpu_stats(args.gpu_index)
    except Exception as exc:
        checks["gpu_error"] = str(exc)
    print(json.dumps(checks, ensure_ascii=False, indent=2))
    return 0 if (
        checks.get("cuda_ready")
        and checks.get("ffmpeg") != "missing"
        and checks.get("yt_dlp")
        and checks.get("playwright_chromium")
    ) else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Douyin dantiao transcript runner.")
    parser.add_argument("command", choices=["run", "doctor"])
    parser.add_argument("input", nargs="?", help="Douyin share text/link, aweme_id, or links.txt path")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--runs-dir", default=str(DEFAULT_RUNS_DIR))
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--keep-media", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--media-workers", type=int, default=2)
    parser.add_argument("--chunk-seconds", type=int, default=300)
    parser.add_argument("--asr-model", default="medium")
    parser.add_argument("--compute-type", default="float16")
    parser.add_argument("--language", default="zh")
    parser.add_argument("--gpu-index", type=int, default=0)
    parser.add_argument("--high-gpu-util", type=int, default=60)
    parser.add_argument("--high-gpu-free-vram-mb", type=int, default=6144)
    parser.add_argument("--high-load-workers", type=int, default=2)
    parser.add_argument("--low-load-workers", type=int, default=6)
    parser.add_argument("--gpu-reserved-vram-mb", type=int, default=1024)
    parser.add_argument("--cookies-from-browser", default="chrome", help="chrome, edge, or none")
    parser.add_argument("--cookie-file", default="")
    parser.add_argument("--metadata-backend", choices=["playwright", "ytdlp", "auto"], default="playwright")
    parser.add_argument("--metadata-workers", type=int, default=4)
    parser.add_argument("--metadata-wait-ms", type=int, default=5000)
    parser.add_argument("--metadata-goto-timeout-ms", type=int, default=20000)
    parser.add_argument("--metadata-zero-hit-limit", type=int, default=12)
    parser.add_argument("--metadata-profile-dir", default="")
    parser.add_argument("--metadata-cache-file", default="")
    parser.add_argument("--no-metadata-retry", action="store_true")
    parser.add_argument("--no-playwright-fallback", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "doctor":
        return doctor(args)
    if args.command == "run":
        if not args.input:
            parser.error("run requires input")
        return run(args)
    parser.error(f"unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
