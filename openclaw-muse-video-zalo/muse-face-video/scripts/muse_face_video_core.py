#!/usr/bin/env python3
"""Reusable Muse face-video core for headless OpenClaw jobs.

The app accepts a source video and a separate face image. It uploads the face
image through Token Codex, exposes the source video through a short-lived HTTPS
tunnel, and sends both references to the Muse video model that accepts video input.
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import os
import queue
from pathlib import Path
import re
import shutil
import subprocess
import sys
import stat
import platform
import threading
import time
import uuid
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


API_BASE = "https://codex.anhlaptrinh.vn/v1"
API_KEY_ENV = "TOKEN_CODEX_API_KEY"
SCRIPT_MODEL = "cx/gpt-6-luna"
SCRIPT_MODELS = ("cx/gpt-6-luna", "gpt-6.2-astra")
SCRIPT_ENDPOINT = "/chat/completions"
# The public Codex video endpoint exposes the routed Muse model under this
# identifier.  It will try GenWay first and automatically fall back to the
# BeatAPI implementation, while still accepting `images` and
# `reference_videos` in the task payload.
MODEL = "muse-video-2"
MIN_DURATION = 4
MAX_DURATION = 30
MAX_UPLOAD_BYTES = 500 * 1024 * 1024
POLL_SECONDS = 5
VIDEO_HOST_ENV = "MUSE_VIDEO_HOST_URL"
CLOUDFLARED_URLS = {
    "Windows": "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe",
    "Linux": "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64",
    "Darwin": "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-darwin-amd64",
}
TERMINAL_SUCCESS = {"succeeded", "completed", "success", "done"}
TERMINAL_FAILURE = {"failed", "error", "cancelled", "canceled", "expired"}
VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}


class ToolError(RuntimeError):
    pass


def load_env_file() -> None:
    """Nạp TOKEN_CODEX_API_KEY từ file .env cạnh script (nếu có)."""
    path = Path(__file__).resolve().parent / ".env"
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        if name and not os.environ.get(name):
            os.environ[name] = value.strip().strip('"').strip("'")


def read_api_key() -> str:
    key = os.environ.get(API_KEY_ENV, "").strip()
    if key.lower().startswith("bearer "):
        key = key[7:].strip()
    if not key:
        raise ToolError(f"Thiếu {API_KEY_ENV}. Hãy đặt biến môi trường trước khi chạy tool.")
    return key


def request_script(*, prompt: str, frames: list[dict[str, Any]], duration: int) -> str:
    """Ask the provider's OpenAI-compatible model for a Vietnamese script.

    Frames are sent as data URLs so the model can inspect the sample video's
    presenter, setting, gestures and on-screen text. The API key is never
    included in the browser or persisted in the job manifest.
    """
    key = read_api_key()
    extra = " ".join(str(prompt or "").split())[:1200]
    instruction = (
        f"Phân tích các khung hình của video mẫu và đề xuất kịch bản tiếng Việt dài khoảng {duration} giây. "
        "Bám đúng chủ đề, bối cảnh, nhân vật, nhịp nói và hành động nhìn thấy; không bịa thương hiệu hay thông tin "
        "không có trong video. Viết tự nhiên để người dẫn nói trước camera. Chỉ trả về JSON hợp lệ với các khóa: "
        "title (tiêu đề ngắn), summary (mô tả ý tưởng), dialogue (lời thoại hoàn chỉnh), "
        "scenes (mảng các cảnh gồm time, visual, dialogue)."
    )
    if extra:
        instruction += f" Yêu cầu thêm của người dùng: {extra}"
    content: list[dict[str, Any]] = [{
        "type": "text",
        "text": instruction,
    }]
    for frame in frames[:8]:
        data_url = str(frame.get("data_url") or "")
        if data_url.startswith("data:image/"):
            content.append({"type": "image_url", "image_url": {"url": data_url}})
    last_error: BaseException | None = None
    text = ""
    for model in SCRIPT_MODELS:
        payload = {
            "model": model,
            "temperature": 0.35,
            "max_tokens": 1800,
            "messages": [
                {"role": "system", "content": "Bạn là biên kịch video ngắn chuyên nghiệp, trả lời bằng tiếng Việt."},
                {"role": "user", "content": content},
            ],
        }
        try:
            with urlopen(
                Request(
                    API_BASE + SCRIPT_ENDPOINT,
                    data=json.dumps(payload).encode("utf-8"),
                    method="POST",
                    headers={
                        "Authorization": f"Bearer {key}",
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                    },
                ),
                timeout=180,
            ) as response:
                result = json.loads(response.read().decode("utf-8"))
            choices = result.get("choices") if isinstance(result, dict) else None
            text = str(((choices or [{}])[0].get("message") or {}).get("content") or "").strip()
            if text:
                break
            last_error = ToolError("Nhà cung cấp không trả về kịch bản.")
        except HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", errors="replace")[:300]
            except Exception:
                detail = ""
            last_error = ToolError(f"HTTP {exc.code} {detail}".strip())
        except (URLError, json.JSONDecodeError) as exc:
            last_error = exc
    if not text:
        raise ToolError(f"Không đề xuất được kịch bản từ video mẫu: {safe_error(last_error or ToolError('không có phản hồi'))}") from None
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return text
    if not isinstance(parsed, dict):
        return text
    return json.dumps(parsed, ensure_ascii=False, indent=2)


def parse_script_json(text: str) -> dict[str, Any]:
    """Best-effort parse of the model reply into title/summary/dialogue/scenes."""
    raw = (text or "").strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", raw, re.S)
    if fenced:
        raw = fenced.group(1).strip()
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {"dialogue": raw}
    if not isinstance(parsed, dict):
        return {"dialogue": raw}
    out: dict[str, Any] = {}
    for key in ("title", "summary"):
        value = parsed.get(key)
        if isinstance(value, str) and value.strip():
            out[key] = value.strip()
    dialogue = parsed.get("dialogue")
    if isinstance(dialogue, list):
        dialogue = " ".join(str(item).strip() for item in dialogue if str(item).strip())
    out["dialogue"] = str(dialogue or "").strip()
    scenes = parsed.get("scenes")
    if isinstance(scenes, list):
        out["scenes"] = scenes
    if not out["dialogue"]:
        out["dialogue"] = raw
    return out


def extract_video_frames(path: Path, *, count: int = 6) -> list[dict[str, Any]]:
    """Extract evenly spaced, small JPEG frames for the script vision request."""
    metadata = probe_video(path)
    duration = float(metadata["duration_seconds"])
    ffmpeg = find_binary("ffmpeg")
    output_dir = path.parent / f"script-frames-{uuid.uuid4().hex}"
    output_dir.mkdir(parents=True, exist_ok=True)
    frames: list[dict[str, Any]] = []
    try:
        for index in range(count):
            timestamp = 0.0 if count == 1 else min(duration - 0.05, duration * index / (count - 1))
            target = output_dir / f"frame-{index:02d}.jpg"
            run_media([
                ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{max(0, timestamp):.3f}",
                "-i", str(path), "-frames:v", "1", "-vf", "scale=768:-2:force_original_aspect_ratio=decrease",
                "-q:v", "6", str(target),
            ])
            if target.is_file():
                encoded = base64.b64encode(target.read_bytes()).decode("ascii")
                frames.append({"time": round(timestamp, 2), "data_url": f"data:image/jpeg;base64,{encoded}"})
        if not frames:
            raise ToolError("Không đọc được khung hình nào từ video mẫu.")
        return frames
    finally:
        shutil.rmtree(output_dir, ignore_errors=True)


def suggest_script_from_video(video: Path, *, duration: int, hint: str = "", count: int = 6) -> str:
    frames = extract_video_frames(video, count=count)
    return request_script(prompt=hint, frames=frames, duration=duration)


def safe_error(exc: BaseException) -> str:
    text = str(exc)
    key = os.environ.get(API_KEY_ENV, "").strip()
    if key:
        text = text.replace(key, "[REDACTED]")
    return text[:500]


def multipart_fields(body: bytes, content_type: str) -> dict[str, dict[str, Any]]:
    match = re.search(r'boundary="?([^";]+)"?', content_type)
    if not match:
        raise ToolError("Biểu mẫu tải tệp không hợp lệ.")
    boundary = b"--" + match.group(1).encode("utf-8")
    fields: dict[str, dict[str, Any]] = {}
    for part in body.split(boundary):
        if b"Content-Disposition" not in part:
            continue
        header_blob, _, data = part.partition(b"\r\n\r\n")
        data = data.removesuffix(b"\r\n")
        headers = header_blob.decode("utf-8", errors="replace")
        name_match = re.search(r'name="([^"]+)"', headers)
        if not name_match:
            continue
        filename_match = re.search(r'filename="([^"]*)"', headers)
        fields[name_match.group(1)] = {
            "filename": filename_match.group(1) if filename_match else "",
            "data": data,
        }
    return fields


def find_binary(name: str) -> str:
    value = shutil.which(name)
    if not value:
        raise ToolError(f"Không tìm thấy {name}. Hãy cài FFmpeg và thêm vào PATH.")
    return value


def run_media(command: list[str]) -> subprocess.CompletedProcess[str]:
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=True)
    except FileNotFoundError:
        raise ToolError(f"Không chạy được {command[0]}") from None
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "").strip().splitlines()
        raise ToolError(detail[-1] if detail else "FFmpeg thất bại") from None
    return result


def probe_video(path: Path) -> dict[str, Any]:
    if path.suffix.lower() not in VIDEO_SUFFIXES:
        raise ToolError("Video phải có định dạng MP4, MOV, M4V, WEBM hoặc MKV.")
    result = run_media(
        [
            find_binary("ffprobe"),
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=width,height,codec_type",
            "-of",
            "json",
            str(path),
        ]
    )
    try:
        data = json.loads(result.stdout or "{}")
        duration = float((data.get("format") or {}).get("duration") or 0)
    except (ValueError, TypeError, json.JSONDecodeError):
        raise ToolError("Không đọc được thông tin video nguồn.") from None
    if duration <= 0:
        raise ToolError("Video nguồn không có thời lượng hợp lệ.")
    streams = data.get("streams") if isinstance(data, dict) else []
    video_stream = next((s for s in streams or [] if s.get("codec_type") == "video"), {})
    audio_stream = next((s for s in streams or [] if s.get("codec_type") == "audio"), {})
    return {
        "duration_seconds": round(duration, 3),
        "width": int(video_stream.get("width") or 0),
        "height": int(video_stream.get("height") or 0),
        "has_audio": bool(audio_stream),
    }


def sniff_image_mime(data: bytes) -> str:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return ""


def normalize_source_video(source: Path, destination: Path) -> None:
    """Create a short MP4 that satisfies the API's 4-30 second video reference limit."""

    metadata = probe_video(source)
    duration = float(metadata["duration_seconds"])
    if duration < MIN_DURATION:
        raise ToolError("Video mẫu phải dài ít nhất 4 giây.")
    ffmpeg = find_binary("ffmpeg")
    run_media(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(source),
            "-t",
            str(MAX_DURATION),
            "-vf",
            "scale=720:-2:force_original_aspect_ratio=decrease",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "23",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            str(destination),
        ]
    )
    if not destination.is_file() or destination.stat().st_size < 10_000:
        raise ToolError("Không tạo được video mẫu MP4 để gửi cho Muse.")


def mux_original_audio(source_video: Path, generated_video: Path, destination: Path) -> None:
    """Replace the generated soundtrack with the original audio exactly.

    The first fallback keeps compatible source codecs untouched; if remuxing
    fails because of timestamp/codec constraints, the second pass re-encodes
    audio while keeping it as the only audio track and without target-length
    trimming. Video is always stream-copied.
    """
    ffmpeg = find_binary("ffmpeg")
    destination.parent.mkdir(parents=True, exist_ok=True)
    attempts = [
        [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(generated_video), "-i", str(source_video),
            "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "copy",
            "-map_metadata", "0", "-shortest", "-movflags", "+faststart", str(destination),
        ],
        [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(generated_video), "-i", str(source_video),
            "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
            "-b:a", "192k", "-map_metadata", "0", "-shortest", "-movflags", "+faststart", str(destination),
        ],
    ]
    for index, command in enumerate(attempts):
        try:
            run_media(command)
            if destination.is_file() and destination.stat().st_size > 10_000:
                return
        except ToolError:
            if index == len(attempts) - 1:
                raise
            destination.unlink(missing_ok=True)
    raise ToolError("Không ghép được audio gốc vào video Muse.")


def request_json(method: str, path: str, *, body: dict[str, Any] | None = None, idempotency_key: str = "") -> dict[str, Any]:
    headers = {"Accept": "application/json", "Authorization": f"Bearer {read_api_key()}"}
    raw = None
    if body is not None:
        raw = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    try:
        with urlopen(Request(API_BASE + path, data=raw, headers=headers, method=method), timeout=120) as response:
            decoded = response.read().decode("utf-8")
    except (HTTPError, URLError) as exc:
        detail = ""
        if isinstance(exc, HTTPError):
            detail = exc.read().decode("utf-8", errors="replace")[:400]
        raise ToolError(f"Muse API lỗi: {getattr(exc, 'code', '')} {detail or exc}") from None
    try:
        parsed = json.loads(decoded or "{}")
    except json.JSONDecodeError:
        raise ToolError("Muse API trả về dữ liệu không phải JSON.") from None
    if not isinstance(parsed, dict):
        raise ToolError("Muse API trả về JSON không hợp lệ.")
    return parsed


def upload_reference_image(path: Path) -> str:
    data = path.read_bytes()
    if len(data) > 8 * 1024 * 1024:
        raise ToolError(f"Ảnh khuôn mặt quá lớn, tối đa 8 MB: {path.name}")
    mime = sniff_image_mime(data)
    if not mime:
        raise ToolError("Ảnh khuôn mặt phải là JPEG, PNG hoặc WebP.")
    extension = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}[mime]
    boundary = "----MuseFaceVideo" + uuid.uuid4().hex
    crlf = b"\r\n"
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"reference.{extension}\"\r\n"
        f"Content-Type: {mime}\r\n\r\n"
    ).encode("utf-8") + data + crlf + f"--{boundary}--\r\n".encode("utf-8")
    try:
        with urlopen(
            Request(
                API_BASE + "/videos/reference-images",
                data=body,
                method="POST",
                headers={
                    "Accept": "application/json",
                    "Authorization": f"Bearer {read_api_key()}",
                    "Content-Type": f"multipart/form-data; boundary={boundary}",
                },
            ),
            timeout=120,
        ) as response:
            parsed = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, json.JSONDecodeError) as exc:
        raise ToolError(f"Không tải được ảnh khuôn mặt lên Muse: {safe_error(exc)}") from None
    url = str(parsed.get("url") or "") if isinstance(parsed, dict) else ""
    if not url.startswith("https://"):
        raise ToolError("Muse không trả URL HTTPS cho ảnh khuôn mặt.")
    return url


def wait_for_public_video(url: str, *, timeout_seconds: float = 60.0) -> None:
    """Wait until a temporary tunnel URL is resolvable and serves an MP4."""
    deadline = time.monotonic() + timeout_seconds
    last_error = ""
    while time.monotonic() < deadline:
        try:
            request = Request(
                url,
                headers={"Range": "bytes=0-31", "User-Agent": "MuseFaceVideoTool/1.0"},
            )
            with urlopen(request, timeout=5) as response:
                content_type = str(response.headers.get("Content-Type") or "").lower()
                status = int(getattr(response, "status", 200))
                if status in {200, 206} and (not content_type or "video/" in content_type):
                    return
                last_error = f"HTTP {status}, Content-Type {content_type or 'unknown'}"
        except (HTTPError, URLError, OSError, ValueError) as exc:
            last_error = safe_error(exc)
        time.sleep(0.75)
    raise ToolError(f"Đường dẫn HTTPS tạm cho video mẫu chưa sẵn sàng: {last_error or 'timeout'}")


def wait_for_public_media(url: str, *, expected_prefix: str, timeout_seconds: float = 60.0) -> None:
    """Wait until a temporary HTTPS URL serves the expected media type."""
    deadline = time.monotonic() + timeout_seconds
    last_error = ""
    while time.monotonic() < deadline:
        try:
            request = Request(url, headers={"Range": "bytes=0-31", "User-Agent": "MuseFaceVideoTool/1.0"})
            with urlopen(request, timeout=5) as response:
                content_type = str(response.headers.get("Content-Type") or "").lower()
                status = int(getattr(response, "status", 200))
                if status in {200, 206} and (not content_type or content_type.startswith(expected_prefix)):
                    return
                last_error = f"HTTP {status}, Content-Type {content_type or 'unknown'}"
        except (HTTPError, URLError, OSError, ValueError) as exc:
            last_error = safe_error(exc)
        time.sleep(0.75)
    raise ToolError(f"Đường dẫn HTTPS tạm cho media chưa sẵn sàng: {last_error or 'timeout'}")


def build_prompt(dialogue: str, duration: int, *, preserve_audio: bool = False) -> str:
    text = dialogue.strip()
    if not text and not preserve_audio:
        raise ToolError("Lời thoại không được để trống.")
    if preserve_audio:
        audio_instruction = (
            "Không tạo lời thoại, giọng đọc, voice-over hoặc audio mới; không yêu cầu nhân vật nói lại. "
            "Chỉ dựng phần hình ảnh, vì audio gốc sẽ được ghép lại nguyên bản sau khi Muse hoàn tất."
        )
        dialogue_instruction = "Không thêm bất kỳ lời thoại hay âm thanh mới nào."
    else:
        audio_instruction = "Đọc lời thoại bằng tiếng Việt với khẩu hình tự nhiên."
        dialogue_instruction = f'Lời thoại phải nói nguyên văn, không thêm câu: "{text}".'
    return (
        f"Tạo lại video dọc 9:16 dài đúng {duration} giây bằng tiếng Việt. "
        "Dùng @Video1 làm video mẫu cho bố cục, góc máy, tư thế, bối cảnh và nhịp chuyển động. "
        "Dùng ảnh tham chiếu làm khuôn mặt chính xác của người dẫn. Giữ đúng một người dẫn, không đổi khuôn mặt, "
        "không thêm người khác, chuyển động và khung hình ổn định. "
        f"{audio_instruction} {dialogue_instruction} Không phụ đề, không logo, không watermark."
    )


def create_task(*, prompt: str, image_url: str, video_url: str, duration: int, aspect_ratio: str, job_id: str, audio_url: str = "", preserve_audio: bool = False) -> str:
    payload = {
        "model": MODEL,
        "prompt": prompt,
        "resolution": "720p",
        "aspect_ratio": aspect_ratio,
        "duration": duration,
        "images": [image_url],
        "reference_videos": [video_url],
    }
    if audio_url:
        payload["reference_audios"] = [audio_url]
    if preserve_audio:
        # Prevent Muse from inventing a replacement voice. The final mux below
        # still uses the source audio bit-for-bit whenever the source codec is
        # MP4-compatible (normally AAC).
        payload["generate_audio"] = False
    result = request_json("POST", "/videos/tasks", body=payload, idempotency_key=job_id)
    data = result.get("data") if isinstance(result.get("data"), dict) else result
    task_id = str(data.get("id") or data.get("task_id") or "").strip()
    if not task_id:
        raise ToolError("Muse không trả task_id.")
    return task_id


def read_task(task_id: str) -> dict[str, Any]:
    result = request_json("GET", f"/videos/tasks/{task_id}")
    data = result.get("data") if isinstance(result.get("data"), dict) else result
    raw_output = data.get("output")
    if isinstance(raw_output, dict):
        media_url = raw_output.get("url") or raw_output.get("video_url") or raw_output.get("download_url")
    else:
        media_url = raw_output
    return {
        "status": str(data.get("status") or "").lower(),
        "media_url": str(media_url or ""),
        "error": str(data.get("error_message") or data.get("error") or ""),
        "poll_after_seconds": data.get("poll_after_seconds"),
    }


def download_video(url: str, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Media CDN (media.genway.io) rejects Python's default urllib user-agent
    # with HTTP 403 (Cloudflare error 1010).  Use normal browser-like headers
    # and retry transient CDN responses before reporting a real failure.
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36",
        "Accept": "video/mp4,video/*;q=0.9,*/*;q=0.8",
        "Referer": API_BASE + "/",
    }
    last_error: BaseException | None = None
    for attempt in range(3):
        try:
            with urlopen(Request(url, method="GET", headers=headers), timeout=180) as response:
                blob = response.read()
            break
        except (HTTPError, URLError) as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(2 * (attempt + 1))
                continue
            raise ToolError(f"Không tải được MP4: {safe_error(exc)}") from None
    else:  # pragma: no cover - loop always either breaks or raises
        raise ToolError(f"Không tải được MP4: {safe_error(last_error or RuntimeError('unknown error'))}")
    if len(blob) < 10_000 or blob[4:8] != b"ftyp":
        raise ToolError("Muse trả về tệp không phải MP4 hợp lệ.")
    destination.write_bytes(blob)


def upload_source_media(path: Path, *, mime: str = "video/mp4", filename: str = "source.mp4") -> str:
    host = os.environ.get(VIDEO_HOST_ENV, "").strip().rstrip("/")
    if not host.startswith("https://"):
        raise ToolError(f"Thiếu {VIDEO_HOST_ENV}. Đặt URL HTTPS công khai để Muse có thể tải media tham chiếu.")
    curl = shutil.which("curl")
    if not curl:
        raise ToolError("Thiếu curl để upload media lên host tạm.")
    try:
        result = subprocess.run(
            [curl, "--silent", "--show-error", "--fail-with-body", "--max-time", "300",
             "-H", "Accept: application/json", "-F", f"file=@{path};filename={filename};type={mime}",
             host + "/upload"],
            check=True, capture_output=True, text=True, timeout=330,
        )
        parsed = json.loads(result.stdout)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
        detail = getattr(exc, "stderr", "") or getattr(exc, "stdout", "") or str(exc)
        raise ToolError(f"Không tải được media mẫu lên host tạm: {str(detail)[:300]}") from None
    url = str(parsed.get("url") or "") if isinstance(parsed, dict) else ""
    if not url.startswith("https://"):
        raise ToolError("Host tạm không trả URL HTTPS cho video mẫu.")
    return url


def upload_source_video(path: Path) -> str:
    return upload_source_media(path, mime="video/mp4", filename="source.mp4")


class TemporaryVideoHost:
    """Publish through an operator-configured stable HTTPS host only.

    Quick tunnels are deliberately disabled: they are not reliable enough for
    the provider's fetcher and must never be downloaded or started implicitly.
    """

    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.public_url = ""

    def publish(self, video: Path) -> str:
        explicit = os.environ.get(VIDEO_HOST_ENV, "").strip().rstrip("/")
        if not explicit.startswith("https://"):
            raise ToolError(
                f"BLOCKED: cần {VIDEO_HOST_ENV}=https://<host> ổn định để tải video mẫu; "
                "không dùng cloudflared/Quick Tunnel."
            )
        host_name = explicit.split("//", 1)[1].split("/", 1)[0].split(":", 1)[0].lower()
        if host_name in {"localhost", "127.0.0.1", "::1"} or host_name.endswith(".local"):
            raise ToolError(f"BLOCKED: {VIDEO_HOST_ENV} phải là host HTTPS công khai, không phải host nội bộ.")
        self.public_url = upload_source_video(video)
        wait_for_public_video(self.public_url)
        return self.public_url

    def close(self) -> None:
        return


class JobStore:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.jobs_dir = data_dir / "jobs"
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.jobs: dict[str, dict[str, Any]] = {}

    def create(self, *, video: Path, face_image: Path, dialogue: str, duration: int, aspect_ratio: str) -> str:
        job_id = uuid.uuid4().hex
        job_dir = self.jobs_dir / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(video, job_dir / f"source{video.suffix.lower()}")
        shutil.copy2(face_image, job_dir / f"face{face_image.suffix.lower()}")
        job = {
            "id": job_id,
            "status": "queued",
            "message": "Đã nhận video và ảnh khuôn mặt.",
            "task_id": "",
            "dialogue": dialogue,
            "duration": duration,
            "aspect_ratio": aspect_ratio,
            # Face replacement jobs always preserve the reference soundtrack.
            # The flag is explicit in persisted jobs so older workers do not
            # silently fall back to Muse-generated speech.
            "preserve_audio": True,
            "dir": str(job_dir),
            "output": "",
        }
        with self.lock:
            self.jobs[job_id] = job
        self._save(job)
        return job_id

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self.lock:
            job = self.jobs.get(job_id)
            return dict(job) if job else None

    def update(self, job_id: str, **values: Any) -> None:
        with self.lock:
            if job_id not in self.jobs:
                return
            self.jobs[job_id].update(values)
            job = dict(self.jobs[job_id])
        self._save(job)

    def _save(self, job: dict[str, Any]) -> None:
        path = Path(job["dir"]) / "job.json"
        path.write_text(json.dumps({k: v for k, v in job.items() if k != "dir"}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def process_job(store: JobStore, job_id: str) -> None:
    job = store.get(job_id)
    if not job:
        return
    job_dir = Path(job["dir"])
    source = next((p for p in job_dir.iterdir() if p.name.startswith("source")), None)
    face = next((p for p in job_dir.iterdir() if p.name.startswith("face")), None)
    try:
        if not source or not face:
            raise ToolError("Thiếu video hoặc ảnh khuôn mặt trong job.")
        store.update(job_id, status="preparing", message="Đang chuẩn bị video mẫu và ảnh khuôn mặt.")
        normalized = job_dir / "source-reference.mp4"
        source_has_audio = bool(probe_video(source).get("has_audio"))
        normalize_source_video(source, normalized)
        face_url = upload_reference_image(face)
        host = TemporaryVideoHost(store.data_dir)
        try:
            video_url = host.publish(normalized)
            preserve_audio = bool(job.get("preserve_audio", True) and source_has_audio)
            # Match the generated visual duration to the source when keeping
            # its soundtrack. Rounding up prevents the final mux from cutting
            # the last fractional second of the original audio.
            requested_duration = int(job["duration"])
            if preserve_audio:
                requested_duration = min(MAX_DURATION, max(MIN_DURATION, math.ceil(float(probe_video(source)["duration_seconds"]))))
            prompt = build_prompt(str(job.get("dialogue") or ""), requested_duration, preserve_audio=preserve_audio)
            task_id = create_task(
                prompt=prompt,
                image_url=face_url,
                video_url=video_url,
                duration=requested_duration,
                aspect_ratio=str(job["aspect_ratio"]),
                job_id=job_id,
                preserve_audio=preserve_audio,
            )
            store.update(job_id, status="processing", message="Muse đang tạo video mới.", task_id=task_id)
            deadline = time.monotonic() + 30 * 60
            while True:
                state = read_task(task_id)
                if state["status"] in TERMINAL_SUCCESS:
                    if not state["media_url"]:
                        raise ToolError("Muse báo hoàn tất nhưng chưa có URL MP4.")
                    output = job_dir / "museai-face-video.mp4"
                    if preserve_audio:
                        generated = job_dir / "museai-face-video.muse-generated.mp4"
                        download_video(state["media_url"], generated)
                        mux_original_audio(source, generated, output)
                        generated.unlink(missing_ok=True)
                    else:
                        download_video(state["media_url"], output)
                    store.update(job_id, status="succeeded", message="Đã tạo xong video.", output=str(output))
                    return
                if state["status"] in TERMINAL_FAILURE:
                    raise ToolError(state["error"] or "Muse tạo video thất bại.")
                if time.monotonic() >= deadline:
                    raise ToolError("Hết thời gian chờ Muse. Có thể dùng task_id để kiểm tra lại.")
                try:
                    suggested_poll = float(state.get("poll_after_seconds") or POLL_SECONDS)
                except (TypeError, ValueError):
                    suggested_poll = POLL_SECONDS
                time.sleep(max(1.0, min(60.0, suggested_poll)))
        finally:
            host.close()
    except Exception as exc:
        store.update(job_id, status="failed", message=safe_error(exc))


HTML = """<!doctype html>
<html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>MuseAI Face Video Tool</title>
<style>
body{font-family:system-ui,-apple-system,Segoe UI,sans-serif;max-width:760px;margin:40px auto;padding:0 18px;background:#10131a;color:#eef2ff}
main{background:#191f2b;border:1px solid #33405a;border-radius:18px;padding:28px;box-shadow:0 20px 60px #0005}
h1{margin-top:0}.field{margin:17px 0}label{display:block;font-weight:700;margin-bottom:7px}
input[type=file],textarea,input[type=number],select{width:100%;box-sizing:border-box;background:#0e121a;color:#fff;border:1px solid #46536e;border-radius:9px;padding:11px}
textarea{min-height:90px;resize:vertical}button{background:#5d7cff;color:#fff;border:0;border-radius:9px;padding:12px 18px;font-weight:700;cursor:pointer}
button:disabled{opacity:.6;cursor:wait}.hint{color:#aeb9cf;font-size:.92rem}.status{margin-top:20px;padding:14px;border-radius:10px;background:#0e121a;white-space:pre-wrap}
a{color:#9db1ff}.ok{color:#8ef0b0}.err{color:#ff9b9b}
.previews{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px;margin-top:10px}
.preview{display:none;background:#0e121a;border:1px solid #33405a;border-radius:10px;padding:10px}
.preview.show{display:block}.preview strong{display:block;margin-bottom:7px;font-size:.9rem;color:#b9c5df}
.preview video,.preview img{display:block;width:100%;max-height:260px;object-fit:contain;border-radius:7px;background:#05070b}
.result-preview{margin-top:16px;display:none}.result-preview.show{display:block}.result-preview video{width:100%;max-height:520px;border-radius:10px;background:#05070b}
</style></head><body><main>
<h1>MuseAI Face Video Tool</h1>
<form id="form">
<div class="field"><label>Video mẫu</label><input name="video" type="file" accept="video/*" required><div class="previews"><div class="preview" id="source-preview"><strong>Video mẫu đã chọn</strong><video controls muted></video></div></div></div>
<div class="field"><label>Ảnh khuôn mặt người dẫn</label><input name="face_image" type="file" accept="image/jpeg,image/png,image/webp" required><div class="previews"><div class="preview" id="face-preview"><strong>Ảnh khuôn mặt đã chọn</strong><img alt="Ảnh khuôn mặt đã chọn"></div></div></div>
<div class="field"><label>Lời thoại</label><textarea name="dialogue">Xin chào, tôi muốn giới thiệu MuseAI, một công cụ giúp tạo video bằng trí tuệ nhân tạo.</textarea>
<input name="hint" type="text" placeholder="Yêu cầu thêm cho kịch bản (không bắt buộc), ví dụ: nhấn mạnh ưu đãi tháng 12" style="margin-top:9px">
<div style="margin-top:9px;display:flex;gap:10px;align-items:center;flex-wrap:wrap"><button type="button" id="suggest">Đề xuất kịch bản từ video mẫu</button><span id="script-hint" class="hint"></span></div></div>
<div class="field"><label>Thời lượng Muse</label><select name="duration"><option value="10" selected>10 giây</option><option value="15">15 giây</option><option value="20">20 giây</option></select></div>
<button id="submit">Tạo video</button></form><div id="status" class="status">Chưa có job.</div><div id="result-preview" class="result-preview"><strong>Video chính thức</strong><video id="result-video" controls></video></div>
</main><script>
const form=document.getElementById('form'), button=document.getElementById('submit'), out=document.getElementById('status');
const suggest=document.getElementById('suggest'), scriptHint=document.getElementById('script-hint'), dialogue=document.querySelector('[name=dialogue]');
let sourceObjectUrl='', faceObjectUrl='';
const sourceInput=form.querySelector('[name=video]'), faceInput=form.querySelector('[name=face_image]');
sourceInput.addEventListener('change',()=>{const box=document.getElementById('source-preview'), video=box.querySelector('video'); if(sourceObjectUrl)URL.revokeObjectURL(sourceObjectUrl); const file=sourceInput.files[0]; if(!file){box.classList.remove('show');return} sourceObjectUrl=URL.createObjectURL(file); video.src=sourceObjectUrl; box.classList.add('show');});
faceInput.addEventListener('change',()=>{const box=document.getElementById('face-preview'), img=box.querySelector('img'); if(faceObjectUrl)URL.revokeObjectURL(faceObjectUrl); const file=faceInput.files[0]; if(!file){box.classList.remove('show');return} faceObjectUrl=URL.createObjectURL(file); img.src=faceObjectUrl; box.classList.add('show');});
if(form){suggest.addEventListener('click',async()=>{const file=form.querySelector('[name=video]').files[0];if(!file){scriptHint.className='hint err';scriptHint.textContent='Chọn video mẫu trước.';return}
suggest.disabled=true;scriptHint.className='hint';scriptHint.textContent='Đang phân tích video mẫu...';
try{const fd=new FormData();fd.append('video',file);fd.append('duration',form.querySelector('[name=duration]').value);fd.append('hint',form.querySelector('[name=hint]').value);
const r=await fetch('/api/script',{method:'POST',body:fd});const j=await r.json();if(!r.ok||!j.ok)throw Error(j.error||'Không đề xuất được kịch bản');
const p=j.parsed||{};if(p.dialogue)dialogue.value=p.dialogue;else dialogue.value=j.script||'';
const parts=[];if(p.title)parts.push(p.title);if(p.summary)parts.push(p.summary);scriptHint.className='hint ok';scriptHint.textContent=parts.length?('Đã điền kịch bản: '+parts.join(' — ')):'Đã điền kịch bản đề xuất.';
}catch(err){scriptHint.className='hint err';scriptHint.textContent=err.message}finally{suggest.disabled=false}})}
function show(x,cls=''){out.className='status '+cls;out.innerHTML=x}
form.addEventListener('submit',async e=>{e.preventDefault();button.disabled=true;show('Đang tải tệp lên tool...');
try{const r=await fetch('/api/jobs',{method:'POST',body:new FormData(form)});const j=await r.json();if(!r.ok)throw Error(j.error||'Không tạo được job');poll(j.id)}catch(err){show(err.message,'err');button.disabled=false}});
async function poll(id){try{const r=await fetch('/api/jobs/'+id);const j=await r.json();let s='Trạng thái: '+j.status+'\\n'+(j.message||'');if(j.task_id)s+='\\nTask: '+j.task_id;if(j.status==='succeeded'){s+='\\n\\n<a href="/files/'+id+'" download>Tải video kết quả</a>';show(s,'ok');const rp=document.getElementById('result-preview'), rv=document.getElementById('result-video');rv.src='/files/'+id;rp.classList.add('show');button.disabled=false;return}if(j.status==='failed'){show(s,'err');button.disabled=false;return}show(s);setTimeout(()=>poll(id),3000)}catch(err){show('Không đọc được trạng thái: '+err.message,'err');button.disabled=false}}
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    store: JobStore

    def _json(self, payload: dict[str, Any], status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.path in {"/", "/index.html"}:
            body = HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.startswith("/api/jobs/"):
            job_id = self.path.rsplit("/", 1)[-1]
            job = self.store.get(job_id)
            if not job:
                self._json({"error": "Không tìm thấy job."}, 404)
                return
            self._json({k: v for k, v in job.items() if k != "dir"})
            return
        if self.path.startswith("/files/"):
            job_id = self.path.rsplit("/", 1)[-1]
            job = self.store.get(job_id)
            output = Path(job["output"]) if job and job.get("output") else None
            if not output or not output.is_file():
                self.send_error(404, "Chưa có video kết quả")
                return
            blob = output.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Disposition", f'attachment; filename="museai-face-video-{job_id[:8]}.mp4"')
            self.send_header("Content-Length", str(len(blob)))
            self.end_headers()
            self.wfile.write(blob)
            return
        self.send_error(404)

    def do_POST(self) -> None:  # noqa: N802
        if self.path == "/api/script":
            self._handle_script()
            return
        if self.path != "/api/jobs":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > MAX_UPLOAD_BYTES:
                raise ToolError("Tổng tệp tải lên tối đa 500 MB.")
            body = self.rfile.read(length)
            form = multipart_fields(body, self.headers.get("Content-Type", ""))
            video_item = form.get("video")
            face_item = form.get("face_image")
            if not video_item or not video_item.get("filename") or not face_item or not face_item.get("filename"):
                raise ToolError("Cần gửi cả video mẫu và ảnh khuôn mặt.")
            duration = int(str(form.get("duration", {}).get("data", b"10").decode("utf-8") or "10"))
            if duration < MIN_DURATION or duration > MAX_DURATION:
                raise ToolError(f"Thời lượng phải từ {MIN_DURATION} đến {MAX_DURATION} giây.")
            dialogue = form.get("dialogue", {}).get("data", b"").decode("utf-8").strip()
            if not dialogue:
                raise ToolError("Lời thoại không được để trống.")
            suffix_video = Path(str(video_item["filename"])).suffix.lower()
            suffix_face = Path(str(face_item["filename"])).suffix.lower()
            if suffix_video not in VIDEO_SUFFIXES or suffix_face not in IMAGE_SUFFIXES:
                raise ToolError("Định dạng video hoặc ảnh không được hỗ trợ.")
            temporary = self.store.data_dir / "uploads" / uuid.uuid4().hex
            temporary.mkdir(parents=True, exist_ok=True)
            video_path = temporary / f"source{suffix_video}"
            face_path = temporary / f"face{suffix_face}"
            video_path.write_bytes(video_item["data"])
            face_path.write_bytes(face_item["data"])
            if video_path.stat().st_size > MAX_UPLOAD_BYTES or face_path.stat().st_size > 8 * 1024 * 1024:
                raise ToolError("Video tối đa 500 MB, ảnh khuôn mặt tối đa 8 MB.")
            # Validate before moving into a job directory so an invalid upload fails fast.
            if not sniff_image_mime(face_path.read_bytes()):
                raise ToolError("Ảnh khuôn mặt không phải JPEG, PNG hoặc WebP hợp lệ.")
            job_id = self.store.create(video=video_path, face_image=face_path, dialogue=dialogue, duration=duration, aspect_ratio="9:16")
            threading.Thread(target=process_job, args=(self.store, job_id), daemon=True).start()
            self._json({"ok": True, "id": job_id}, 202)
        except Exception as exc:
            self._json({"ok": False, "error": safe_error(exc)}, 400)

    def _handle_script(self) -> None:
        """Suggest a script from the uploaded sample video using the provider model."""
        temporary: Path | None = None
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > MAX_UPLOAD_BYTES:
                raise ToolError("Tổng tệp tải lên tối đa 500 MB.")
            body = self.rfile.read(length)
            form = multipart_fields(body, self.headers.get("Content-Type", ""))
            video_item = form.get("video")
            if not video_item or not video_item.get("filename"):
                raise ToolError("Cần chọn video mẫu để đề xuất kịch bản.")
            suffix = Path(str(video_item["filename"])).suffix.lower()
            if suffix not in VIDEO_SUFFIXES:
                raise ToolError("Video phải có định dạng MP4, MOV, M4V, WEBM hoặc MKV.")
            try:
                duration = int(str(form.get("duration", {}).get("data", b"10").decode("utf-8") or "10"))
            except ValueError:
                duration = 10
            duration = max(MIN_DURATION, min(MAX_DURATION, duration))
            hint = form.get("hint", {}).get("data", b"").decode("utf-8", errors="replace")
            temporary = self.store.data_dir / "uploads" / uuid.uuid4().hex
            temporary.mkdir(parents=True, exist_ok=True)
            video_path = temporary / f"source{suffix}"
            video_path.write_bytes(video_item["data"])
            script = suggest_script_from_video(video_path, duration=duration, hint=hint)
            self._json({"ok": True, "script": script, "parsed": parse_script_json(script)})
        except Exception as exc:
            self._json({"ok": False, "error": safe_error(exc)}, 400)
        finally:
            if temporary is not None:
                shutil.rmtree(temporary, ignore_errors=True)

    def log_message(self, format: str, *args: Any) -> None:
        sys.stderr.write("[muse-face-video] " + (format % args) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Chạy ứng dụng riêng nhận video + ảnh mặt và tạo video MuseAI.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data-dir", default=str(Path(__file__).resolve().parent / "data"))
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)
    load_env_file()
    store = JobStore(Path(args.data_dir).expanduser().resolve())
    Handler.store = store
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    address = f"http://{args.host}:{args.port}"
    print(f"MuseAI Face Video Tool: {address}", flush=True)
    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(address)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nĐã dừng tool.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
