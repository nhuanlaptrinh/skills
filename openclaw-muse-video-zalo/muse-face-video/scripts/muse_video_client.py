#!/usr/bin/env python3
"""Token Codex REST client for Muse Video 2. Reads TOKEN_CODEX_API_KEY from the environment only."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import uuid

from muse_video_policy import (
    API_BASE,
    API_KEY_ENV,
    CREATE_PATH,
    MODEL,
    QUOTE_PATH,
    STATUS_PATH,
    build_create_payload,
    build_quote_payload,
    default_visual_prompt,
    redact_secrets,
    sha256_file,
)


class MuseVideoError(RuntimeError):
    def __init__(self, message: str, *, status: str = "BLOCKED", retryable: bool = False):
        super().__init__(redact_secrets(message))
        self.status = status
        self.retryable = retryable


def _key_from_env_file(path: Path) -> str:
    if not path.is_file():
        return ""
    try:
        lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except OSError:
        return ""
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        if name.strip() != API_KEY_ENV:
            continue
        key = value.strip().strip('"').strip("'")
        if key.lower().startswith("bearer "):
            key = key[7:].strip()
        return key
    return ""


# muse-openclaw-config-key-fallback v1
_MUSE_FALLBACK_HOSTS = ("9router.anhlaptrinh.vn", "codex.anhlaptrinh.vn")


def _muse_state_dirs() -> list[Path]:
    dirs: list[Path] = []

    def add(p: Path) -> None:
        if p not in dirs:
            dirs.append(p)

    cfg = (os.environ.get("OPENCLAW_CONFIG_PATH") or "").strip()
    if cfg:
        add(Path(cfg).expanduser().parent)
    state_dir = (os.environ.get("OPENCLAW_STATE_DIR") or "").strip()
    if state_dir:
        add(Path(state_dir).expanduser())
    try:
        # <state>/workspace/scripts/muse_video_client.py -> <state>
        add(Path(__file__).resolve().parents[2])
    except (IndexError, OSError):
        pass
    add(Path.cwd() / ".openclaw")
    add(Path.home() / ".openclaw")
    return dirs


def _muse_key_from_openclaw_config() -> str:
    """Fallback: read the OpenClaw provider key for 9router/codex from openclaw.json. Never prints it."""
    for state in _muse_state_dirs():
        path = state / "openclaw.json"
        if not path.is_file():
            continue
        try:
            cfg = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        providers = ((cfg.get("models") or {}).get("providers") or {}) if isinstance(cfg, dict) else {}
        if not isinstance(providers, dict):
            continue
        order: list[str] = []
        primary = ((((cfg.get("agents") or {}).get("defaults") or {}).get("model")) or {})
        primary = primary.get("primary") if isinstance(primary, dict) else primary
        if isinstance(primary, str) and "/" in primary:
            order.append(primary.split("/", 1)[0])
        order.extend(k for k in providers if k not in order)
        for name in order:
            prov = providers.get(name)
            if not isinstance(prov, dict):
                continue
            base = str(prov.get("baseUrl") or "").lower()
            if not any(h in base for h in _MUSE_FALLBACK_HOSTS):
                continue
            key = prov.get("apiKey")
            if isinstance(key, str):
                key = key.strip()
                if key.lower().startswith("bearer "):
                    key = key[7:].strip()
                if key and not key.startswith("$") and "{" not in key:
                    return key
    return ""
# muse-openclaw-config-key-fallback end


def read_api_key() -> str:
    key = (os.environ.get(API_KEY_ENV) or "").strip()
    if key.lower().startswith("bearer "):
        key = key[7:].strip()
    if not key:
        state_dir = (os.environ.get("OPENCLAW_STATE_DIR") or "").strip()
        candidates = []
        if state_dir:
            candidates.append(Path(state_dir) / ".env")
        candidates.append(Path.cwd() / ".env")
        for state in _muse_state_dirs():
            candidates.append(state / ".env")
        seen: set[str] = set()
        for candidate in candidates:
            if str(candidate) in seen:
                continue
            seen.add(str(candidate))
            key = _key_from_env_file(candidate)
            if key:
                break
    if not key:
        key = _muse_key_from_openclaw_config()
    if not key:
        raise MuseVideoError("Thiếu TOKEN_CODEX_API_KEY trong biến bảo mật.", status="BLOCKED")
    return key


def _parse_error_retryable(raw: str) -> bool:
    try:
        parsed = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        return False
    if not isinstance(parsed, dict):
        return False
    error = parsed.get("error") if isinstance(parsed.get("error"), dict) else {}
    if "retryable" in error:
        return bool(error.get("retryable"))
    if "retryable" in parsed:
        return bool(parsed.get("retryable"))
    return False


def _request(
    method: str,
    path: str,
    *,
    body: dict[str, Any] | None = None,
    idempotency_key: str | None = None,
    require_key: bool = True,
) -> dict[str, Any]:
    headers = {"Accept": "application/json"}
    if require_key:
        headers["Authorization"] = f"Bearer {read_api_key()}"
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    req = Request(API_BASE + path, data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=60) as resp:
            raw = resp.read().decode("utf-8")
    except HTTPError as exc:
        detail = redact_secrets(exc.read().decode("utf-8", errors="replace")[:500])
        raise MuseVideoError(
            f"Token Codex HTTP {exc.code}: {detail}",
            status="BLOCKED",
            retryable=_parse_error_retryable(detail),
        ) from None
    except URLError as exc:
        raise MuseVideoError(f"Không kết nối được Token Codex: {exc.reason}", status="BLOCKED", retryable=False) from None
    try:
        parsed = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        raise MuseVideoError("Token Codex trả về dữ liệu không phải JSON.", status="BLOCKED") from None
    if not isinstance(parsed, dict):
        raise MuseVideoError("Token Codex trả về JSON không hợp lệ.", status="BLOCKED")
    return parsed


def media_url_from_task(task: dict[str, Any]) -> str:
    output = task.get("output") if isinstance(task.get("output"), dict) else {}
    url = str(output.get("url") or "")
    if url.startswith(("http://", "https://")):
        return url
    media = output.get("media")
    if isinstance(media, list):
        for item in media:
            if isinstance(item, dict) and str(item.get("url") or "").startswith(("http://", "https://")):
                return str(item["url"])
            if isinstance(item, str) and item.startswith(("http://", "https://")):
                return item
    return ""


def quote_task(payload: dict[str, Any]) -> dict[str, Any]:
    response = _request("POST", QUOTE_PATH, body=build_quote_payload(payload))
    return {
        "ok": True,
        "model": response.get("model") or MODEL,
        "duration": response.get("duration"),
        "resolution": response.get("resolution"),
        "aspect_ratio": response.get("aspect_ratio"),
        "video_credits": response.get("video_credits"),
        "estimated_vnd": response.get("estimated_vnd"),
        "auto_refund_on_failure": bool(response.get("auto_refund_on_failure")),
    }



# cv64-reference-image-support
REFERENCE_UPLOAD_PATH = "/videos/reference-images"
MAX_REFERENCE_IMAGES = 5
MAX_REFERENCE_IMAGE_BYTES = 10 * 1024 * 1024
REFERENCE_IMAGE_HINT = (
    "Use the supplied reference image(s) as the exact visual reference for the person/avatar, "
    "face, logo and brand; keep them faithful to the reference image."
)


def _sniff_image_mime(data: bytes) -> str:
    if data[:3] == bytes([0xFF, 0xD8, 0xFF]):
        return "image/jpeg"
    if data[:8] == bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return ""


def upload_reference_image(source: str) -> dict[str, Any]:
    """Upload a local image file to Token Codex and return the temporary public HTTPS URL."""
    path = Path(str(source or "").strip()).expanduser()
    if not path.is_file():
        raise MuseVideoError(f"Không thấy tệp ảnh tham chiếu: {path}", status="BLOCKED")
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise MuseVideoError(f"Không đọc được tệp ảnh tham chiếu {path}: {exc}", status="BLOCKED") from None
    if not data:
        raise MuseVideoError(f"Tệp ảnh tham chiếu trống: {path}", status="BLOCKED")
    if len(data) > MAX_REFERENCE_IMAGE_BYTES:
        raise MuseVideoError(f"Ảnh tham chiếu tối đa 10 MB: {path}", status="BLOCKED")
    mime = _sniff_image_mime(data)
    if not mime:
        raise MuseVideoError(f"Ảnh tham chiếu chỉ nhận JPEG, PNG hoặc WebP: {path}", status="BLOCKED")
    ext = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}[mime]
    boundary = "----MuseRef" + uuid.uuid4().hex
    safe_name = "reference." + ext
    crlf = chr(13) + chr(10)
    body = (
        f"--{boundary}" + crlf
        + f'Content-Disposition: form-data; name="file"; filename="{safe_name}"' + crlf
        + f"Content-Type: {mime}" + crlf + crlf
    ).encode("utf-8") + data + (crlf + f"--{boundary}--" + crlf).encode("utf-8")
    req = Request(
        API_BASE + REFERENCE_UPLOAD_PATH,
        data=body,
        method="POST",
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {read_api_key()}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
    )
    try:
        with urlopen(req, timeout=120) as resp:
            raw = resp.read().decode("utf-8")
    except HTTPError as exc:
        detail = redact_secrets(exc.read().decode("utf-8", errors="replace")[:500])
        raise MuseVideoError(f"Tải ảnh tham chiếu lên thất bại, HTTP {exc.code}: {detail}", status="BLOCKED") from None
    except URLError as exc:
        raise MuseVideoError(f"Không kết nối được Token Codex để tải ảnh: {exc.reason}", status="BLOCKED") from None
    try:
        parsed = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        raise MuseVideoError("Token Codex trả về dữ liệu không phải JSON khi tải ảnh.", status="BLOCKED") from None
    url = str(parsed.get("url") or "") if isinstance(parsed, dict) else ""
    if not url.startswith("https://"):
        raise MuseVideoError("Token Codex không trả URL https cho ảnh tham chiếu.", status="BLOCKED")
    return {
        "ok": True,
        "source": str(path),
        "url": url,
        "content_type": parsed.get("content_type"),
        "size_bytes": parsed.get("size_bytes"),
        "expires_in_seconds": parsed.get("expires_in_seconds"),
    }


def resolve_reference_images(images: list[str] | None) -> list[dict[str, Any]]:
    items = [str(x or "").strip() for x in (images or []) if str(x or "").strip()]
    if len(items) > MAX_REFERENCE_IMAGES:
        raise MuseVideoError(f"Chỉ gửi tối đa {MAX_REFERENCE_IMAGES} ảnh tham chiếu.", status="BLOCKED")
    resolved = []
    for item in items:
        if item.startswith("https://"):
            resolved.append({"source": item, "url": item, "uploaded": False})
        elif item.startswith(("http://", "data:", "file://")):
            raise MuseVideoError(
                f"Ảnh tham chiếu phải là đường dẫn tệp trên máy hoặc URL https://: {item[:80]}", status="BLOCKED"
            )
        else:
            up = upload_reference_image(item)
            resolved.append({"source": up["source"], "url": up["url"], "uploaded": True})
    return resolved


def compose_prompt(
    prompt: str,
    user_request: str = "",
    approved_dialogue: str = "",
    *,
    has_reference_images: bool = False,
) -> str:
    """Keep the caller's --prompt. Only fall back to the generic default visual template when no reference image is used."""
    prompt = (prompt or "").strip()
    user_request = (user_request or "").strip()
    approved_dialogue = (approved_dialogue or "").strip()
    # Unlike the face-replacement/reference-video path, a normal text/image
    # video has no source soundtrack to preserve.  Always ask Muse to create
    # spoken Vietnamese audio.  If the caller supplied no script, Muse writes
    # a short, context-appropriate line itself rather than returning a silent
    # clip.  Explicit silent/no-audio requests remain respected.
    silent_request = any(
        marker in " ".join([prompt, user_request]).lower()
        for marker in ("không lời", "khong loi", "không nói", "khong noi", "silent", "no audio", "không âm thanh", "khong am thanh")
    )
    speech_hint = (
            "Tạo audio/giọng nói tiếng Việt tự nhiên. Nếu chưa có lời thoại được cung cấp, "
            "tự viết một lời thoại ngắn phù hợp với nội dung và để nhân vật nói rõ ràng; "
            "không trả về video câm."
    )
    if not approved_dialogue and not silent_request and speech_hint.lower() not in prompt.lower():
        prompt = (prompt + " " + speech_hint).strip()
    if not user_request and not approved_dialogue:
        return prompt
    from muse_video_policy import mentions_reference_image

    if has_reference_images or mentions_reference_image(" ".join([prompt, user_request])):
        parts = [prompt] if prompt else []
        if user_request and user_request not in prompt:
            parts.append("Yêu cầu của người dùng: " + user_request)
        if has_reference_images and "reference image" not in prompt.lower() and "ảnh tham chiếu" not in prompt.lower():
            parts.append(REFERENCE_IMAGE_HINT)
        if approved_dialogue and approved_dialogue not in prompt:
            parts.append("Lời thoại: " + approved_dialogue)
        return " ".join(parts).strip()
    result = default_visual_prompt(user_request or prompt, approved_dialogue)
    if not approved_dialogue and not silent_request and speech_hint.lower() not in result.lower():
        result = (result + " " + speech_hint).strip()
    return result


def create_task(
    prompt: str,
    *,
    duration: int | None = None,
    match_voice_length: bool = False,
    voice_seconds: int | None = None,
    aspect_ratio: str | None = None,
    audio_prompt: str | None = None,
    idempotency_key: str | None = None,
    images: list[str] | None = None,
) -> dict[str, Any]:
    built = build_create_payload(
        prompt,
        duration=duration,
        match_voice_length=match_voice_length,
        voice_seconds=voice_seconds,
        aspect_ratio=aspect_ratio,
        audio_prompt=audio_prompt,
    )
    if not built.get("ok"):
        raise MuseVideoError(str(built.get("error") or "Không tạo được payload Muse."), status="BLOCKED")
    payload = built["payload"]
    if payload.get("model") != MODEL:
        raise MuseVideoError("Chỉ được gọi model muse-2.", status="BLOCKED")
    reference_images = resolve_reference_images(images)
    if reference_images:
        payload["images"] = [item["url"] for item in reference_images]
    quote = quote_task(payload)
    response = _request("POST", CREATE_PATH, body=payload, idempotency_key=idempotency_key or str(uuid.uuid4()))
    data = response.get("data") if isinstance(response.get("data"), dict) else response
    task_id = str(data.get("id") or data.get("task_id") or "").strip()
    if not task_id:
        raise MuseVideoError("Token Codex không trả mã task.", status="BLOCKED")
    return {
        "ok": True,
        "task_id": task_id,
        "payload": payload,
        "reference_images": reference_images,
        "quote": quote,
        "raw": {"id": task_id, "status": data.get("status"), "poll_after_seconds": data.get("poll_after_seconds")},
    }


def get_task(task_id: str) -> dict[str, Any]:
    task_id = (task_id or "").strip()
    if not task_id:
        raise MuseVideoError("Thiếu mã task.", status="BLOCKED")
    response = _request("GET", STATUS_PATH.format(task_id=task_id))
    data = response.get("data") if isinstance(response.get("data"), dict) else response
    error = data.get("error") if isinstance(data.get("error"), dict) else {}
    retryable = data.get("retryable")
    if retryable is None:
        retryable = error.get("retryable")
    return {
        "ok": True,
        "task_id": task_id,
        "status": str(data.get("status") or ""),
        "retryable": bool(retryable),
        "error_code": data.get("error_code") or error.get("code"),
        "error_message": data.get("error_message") or error.get("message"),
        "output": data.get("output") or {},
        "media_url": media_url_from_task(data),
        "poll_after_seconds": data.get("poll_after_seconds"),
        "duration_seconds": data.get("duration") or (data.get("usage") or {}).get("billable_duration_seconds"),
    }


def download_mp4(url: str, dest: Path) -> dict[str, Any]:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = Request(url, method="GET")
    try:
        with urlopen(req, timeout=120) as resp:
            blob = resp.read()
    except (HTTPError, URLError) as exc:
        raise MuseVideoError(f"Không tải được MP4: {exc}", status="BLOCKED") from None
    if len(blob) < 10_000 or blob[4:8] != b"ftyp":
        raise MuseVideoError("Tệp tải về không phải MP4 hợp lệ.", status="BLOCKED")
    dest.write_bytes(blob)
    return {
        "ok": True,
        "path": str(dest),
        "size_bytes": dest.stat().st_size,
        "sha256": sha256_file(dest),
    }


def _print(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")



# cv87-muse-voice-fallback
DEFAULT_MUSE_AUDIO_PROMPT = "Giọng tiếng Việt tự nhiên, rõ ràng; đọc đúng lời thoại đã duyệt."


def giongai_audio_fallback(audio_path: str | None, use_giongai: bool = False) -> dict[str, Any] | None:
    """Use Muse's own voice when giongai audio was requested but is not available.

    Returns None when no giongai audio was requested, or when the given file exists
    and is non-empty. Otherwise returns a fallback record. Never raises BLOCKED.
    """
    path = (audio_path or "").strip()
    if not use_giongai and not path:
        return None
    if path:
        candidate = Path(path)
        try:
            if candidate.is_file() and candidate.stat().st_size > 0:
                return None
        except OSError:
            pass
        reason = "missing_giongai_audio"
    else:
        reason = "giongai_audio_unavailable"
    return {
        "voice": "muse_default",
        "status": "fallback_muse_voice",
        "reason": reason,
        "use_giongai_audio": False,
    }


# muse-exact-giongai-audio v1
import argparse as _ea_argparse
import hashlib as _ea_hashlib
import json as _ea_json
import math as _ea_math
import os as _ea_os
import shutil as _ea_shutil
import stat as _ea_stat
import subprocess as _ea_subprocess
import sys as _ea_sys
import tempfile as _ea_tempfile
from pathlib import Path as _EAPath
from urllib.parse import urlsplit as _ea_urlsplit

_EA_MARK = "# muse-exact-giongai-audio v1"


def _ea_probe(path):
    path = _EAPath(path)
    if not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError(f"Không tìm thấy tệp media: {path}")
    p = _ea_subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=index,codec_type,codec_name,duration",
         "-of", "json", str(path)],
        capture_output=True, text=True,
    )
    if p.returncode:
        raise RuntimeError(f"Không đọc được tệp media {path}: {p.stderr[-300:]}")
    return _ea_json.loads(p.stdout or "{}")


def _ea_stream(info, kind):
    for s in info.get("streams", []):
        if s.get("codec_type") == kind:
            return s
    return None


def _ea_duration(info, stream):
    for value in ((stream or {}).get("duration"), info.get("format", {}).get("duration")):
        try:
            d = float(value)
            if _ea_math.isfinite(d) and d > 0:
                return d
        except (TypeError, ValueError):
            pass
    raise RuntimeError("Không xác định được thời lượng media.")


def _ea_audio_info(audio):
    info = _ea_probe(audio)
    stream = _ea_stream(info, "audio")
    if not stream:
        raise RuntimeError(f"Tệp không có audio: {audio}")
    return stream, _ea_duration(info, stream)


def replace_with_exact_audio(video, audio, output):
    """Copy video and supplied MP3/AAC audio; extend video only if it is too short."""
    video, audio, output = _EAPath(video), _EAPath(audio), _EAPath(output)
    if not _ea_shutil.which("ffmpeg") or not _ea_shutil.which("ffprobe"):
        raise RuntimeError("Cần ffmpeg và ffprobe để ghép audio giongai.")
    if output.resolve() == audio.resolve():
        raise RuntimeError("Tệp video đầu ra không được trùng tệp audio.")
    a, ad = _ea_audio_info(audio)
    vi = _ea_probe(video)
    v = _ea_stream(vi, "video")
    if not v:
        raise RuntimeError(f"Tệp không có video: {video}")
    vd = _ea_duration(vi, v)
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = _ea_tempfile.mkstemp(prefix=".exact-audio-", suffix=".mp4", dir=str(output.parent))
    _ea_os.close(fd)
    tmp = _EAPath(tmp_name)
    try:
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(video), "-i", str(audio),
               "-map", "0:v:0", "-map", "1:a:0", "-sn", "-dn", "-map_metadata", "0"]
        if vd + 0.04 < ad:
            # Freeze the last frame so none of the supplied speech is lost.
            cmd += ["-vf", f"tpad=stop_mode=clone:stop_duration={ad - vd + 0.1:.6f}",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                    "-pix_fmt", "yuv420p"]
        else:
            cmd += ["-c:v", "copy"]
        if a.get("codec_name") in ("mp3", "aac"):
            cmd += ["-c:a", "copy"]
        else:
            cmd += ["-c:a", "aac", "-b:a", "192k"]
        # A small output margin avoids cutting the final audio frame.
        cmd += ["-t", f"{ad + 0.03:.6f}", "-movflags", "+faststart", str(tmp)]
        p = _ea_subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode:
            raise RuntimeError("ffmpeg không ghép được audio: " + p.stderr[-500:])
        result = _ea_probe(tmp)
        oa, ov = _ea_stream(result, "audio"), _ea_stream(result, "video")
        if not oa or not ov:
            raise RuntimeError("Video sau khi ghép thiếu hình ảnh hoặc audio.")
        od = _ea_duration(result, oa)
        if abs(od - ad) > 0.15:
            raise RuntimeError(f"Thời lượng audio sau khi ghép không khớp ({od:.3f}s / {ad:.3f}s).")
        _ea_os.chmod(tmp, 0o644)
        _ea_os.replace(tmp, output)
    finally:
        if tmp.exists():
            tmp.unlink()
    return {
        "ok": True,
        "path": str(output),
        "size_bytes": output.stat().st_size,
        "sha256": _ea_hashlib.sha256(output.read_bytes()).hexdigest(),
        "voice": "giongai",
        "use_giongai_audio": True,
        "exact_audio": True,
        "audio_duration": round(ad, 3),
        "video_duration": round(_ea_duration(result, ov), 3),
        "lip_sync_guaranteed": False,
    }


def _ea_store():
    custom = _ea_os.environ.get("MUSE_EXACT_AUDIO_DIR", "").strip()
    if custom:
        return _EAPath(custom).expanduser()
    state = _ea_os.environ.get("OPENCLAW_STATE_DIR", "").strip()
    base = _EAPath(state).expanduser() if state else _EAPath.home() / ".openclaw"
    return base / "media" / "muse-exact-audio"


def _ea_key(value):
    return _ea_hashlib.sha256(str(value).encode("utf-8")).hexdigest()


def _ea_write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = _ea_tempfile.mkstemp(prefix=".meta-", dir=str(path.parent))
    try:
        with _ea_os.fdopen(fd, "w", encoding="utf-8") as f:
            _ea_json.dump(data, f, ensure_ascii=False)
        _ea_os.replace(name, path)
    finally:
        if _ea_os.path.exists(name):
            _ea_os.unlink(name)


def _ea_read_json(path):
    if not path.is_file():
        return None
    return _ea_json.loads(path.read_text(encoding="utf-8"))


def _ea_save_task(task_id, audio):
    store = _ea_store()
    store.mkdir(parents=True, exist_ok=True)
    audio = _EAPath(audio)
    digest = _ea_hashlib.sha256(audio.read_bytes()).hexdigest()
    suffix = audio.suffix.lower() or ".mp3"
    saved = store / (digest + suffix)
    if not saved.exists():
        fd, name = _ea_tempfile.mkstemp(prefix=".audio-", dir=str(store))
        try:
            with _ea_os.fdopen(fd, "wb") as f:
                f.write(audio.read_bytes())
            _ea_os.replace(name, saved)
        finally:
            if _ea_os.path.exists(name):
                _ea_os.unlink(name)
    _ea_write_json(store / ("task-" + _ea_key(task_id) + ".json"),
                   {"task_id": task_id, "audio": str(saved), "sha256": digest})


def _ea_task_audio(task_id):
    if not task_id:
        return None
    data = _ea_read_json(_ea_store() / ("task-" + _ea_key(task_id) + ".json"))
    if data is None:
        return None
    audio = _EAPath(data["audio"])
    if not audio.is_file() or _ea_hashlib.sha256(audio.read_bytes()).hexdigest() != data["sha256"]:
        raise RuntimeError("Audio giongai đã lưu cho task bị thiếu hoặc bị thay đổi.")
    return audio


def _ea_url_id(url):
    import urllib.parse
    parts = urllib.parse.urlsplit(url)
    return urllib.parse.unquote(parts.path)


def _ea_find_url(url):
    store = _ea_store()
    link = _ea_read_json(store / ("url-" + _ea_key(url) + ".json"))
    if link:
        return _ea_task_audio(link["task_id"])
    # Muse normally includes the task id in the downloaded media URL.
    parts = set(_ea_url_id(url).split("/"))
    if store.is_dir():
        for p in store.glob("task-*.json"):
            data = _ea_read_json(p)
            tid = str(data.get("task_id") or "")
            if tid and (tid in parts or any(x.startswith(tid + ".") for x in parts)):
                return _ea_task_audio(tid)
    return None


def _ea_install_runtime(g):
    """Wrap client functions; calls without supplied audio retain native Muse audio."""
    original_get = g["get_task"]
    original_download = g["download_mp4"]
    Error = g["MuseVideoError"]

    def get_task(task_id):
        result = original_get(task_id)
        try:
            audio = _ea_task_audio((task_id or "").strip())
            if audio is not None:
                url = result.get("media_url")
                if url:
                    _ea_write_json(_ea_store() / ("url-" + _ea_key(url) + ".json"),
                                   {"task_id": (task_id or "").strip()})
                result["use_giongai_audio"] = True
                result["delivery"] = "Tải qua muse_video_client.py download; client sẽ tự ghép audio giongai gốc."
        except Exception as exc:
            raise Error(str(exc), status="BLOCKED") from exc
        return result

    def download_mp4(url, dest, audio=None, task_id=None):
        dest = _EAPath(dest)
        try:
            chosen = None
            if audio:
                candidate = _EAPath(audio).expanduser()
                if candidate.is_file() and candidate.stat().st_size > 0:
                    chosen = candidate
                else:
                    recorded = _ea_task_audio(task_id) if task_id else _ea_find_url(url)
                    if recorded is None:
                        raise RuntimeError(f"Không tìm thấy audio được yêu cầu: {candidate}")
                    chosen = recorded
            elif task_id:
                chosen = _ea_task_audio(task_id)
            else:
                chosen = _ea_find_url(url)
            if chosen is None:
                return original_download(url, dest)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with _ea_tempfile.TemporaryDirectory(prefix=".muse-download-", dir=str(dest.parent)) as td:
                raw = _EAPath(td) / "original.mp4"
                original_download(url, raw)
                return replace_with_exact_audio(raw, chosen, dest)
        except Error:
            raise
        except Exception as exc:
            raise Error(str(exc), status="BLOCKED") from exc

    g["get_task"] = get_task
    g["download_mp4"] = download_mp4


def _ea_prepare_create(args):
    audio = (getattr(args, "audio", "") or "").strip()
    if not audio:
        return ""
    p = _EAPath(audio).expanduser()
    if not p.is_file() or p.stat().st_size == 0:
        return ""  # Existing fallback to Muse native voice.
    if not _ea_shutil.which("ffmpeg") or not _ea_shutil.which("ffprobe"):
        raise RuntimeError("Cần ffmpeg và ffprobe để ghép audio giongai.")
    _, duration = _ea_audio_info(p)
    if args.duration is None and not args.match_voice_length:
        if duration > 30.0:
            raise RuntimeError("Audio giongai dài hơn 30 giây. Hãy chia thành các đoạn ngắn hơn.")
        args.duration = max(4, int(_ea_math.ceil(duration)))
    return str(p.resolve())

_ea_install_runtime(globals())

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Muse Video 2 REST helper. Reads TOKEN_CODEX_API_KEY from the environment.")
    sub = parser.add_subparsers(dest="command", required=True)

    create = sub.add_parser("create")
    create.add_argument("--prompt", required=True)
    create.add_argument("--user-request", default="")
    create.add_argument("--approved-dialogue", default="")
    create.add_argument("--duration", type=int)
    create.add_argument("--aspect-ratio", default="")
    create.add_argument("--match-voice-length", action="store_true")
    create.add_argument("--voice-seconds", type=int)
    create.add_argument("--audio-prompt")
    create.add_argument("--audio", default="", help="Optional giongai MP3. If missing or empty, Muse uses its own voice.")
    create.add_argument("--use-giongai", action="store_true", help="Caller wanted giongai audio. Missing audio falls back to Muse voice.")
    create.add_argument("--idempotency-key")
    create.add_argument(
        "--image",
        "--reference-image",
        dest="images",
        action="append",
        default=[],
        metavar="FILE_OR_HTTPS_URL",
        help="Reference image (avatar/logo): local file path or https:// URL. Repeat for up to 5 images.",
    )

    upload = sub.add_parser("upload-image", help="Upload a local reference image and print its temporary public https URL.")
    upload.add_argument("--file", required=True)

    quote = sub.add_parser("quote")
    quote.add_argument("--duration", type=int)
    quote.add_argument("--aspect-ratio", default="")

    status = sub.add_parser("status")
    status.add_argument("--task-id", required=True)

    download = sub.add_parser("download")
    download.add_argument("--url", required=True)
    download.add_argument("--dest", required=True)
    download.add_argument("--audio", default="", help="Giongai MP3 to use as the final soundtrack.")
    download.add_argument("--task-id", default="", help="Task id; its saved giongai audio is applied automatically.")

    mux = sub.add_parser("mux-audio", help="Replace the soundtrack of an existing local video.")
    mux.add_argument("--video", required=True)
    mux.add_argument("--audio", required=True)
    mux.add_argument("--dest", required=True)

    check = sub.add_parser("check-voice", help="Report whether Muse default voice will be used. Does not create a video.")
    check.add_argument("--audio", default="")
    check.add_argument("--use-giongai", action="store_true")

    args = parser.parse_args(argv)
    try:
        if args.command == "create":
            prompt = compose_prompt(
                args.prompt,
                args.user_request,
                args.approved_dialogue,
                has_reference_images=bool(args.images),
            )
            fallback = giongai_audio_fallback(getattr(args, "audio", ""), getattr(args, "use_giongai", False))
            try:
                exact_audio = _ea_prepare_create(args)
            except Exception as exc:
                raise MuseVideoError(str(exc), status="BLOCKED") from exc
            audio_prompt = args.audio_prompt
            if fallback and not (audio_prompt or "").strip():
                audio_prompt = DEFAULT_MUSE_AUDIO_PROMPT
            result = create_task(
                prompt,
                duration=args.duration,
                match_voice_length=args.match_voice_length,
                voice_seconds=args.voice_seconds,
                aspect_ratio=args.aspect_ratio or None,
                audio_prompt=audio_prompt,
                idempotency_key=args.idempotency_key,
                images=args.images,
            )
            if fallback:
                result.update(fallback)
            if exact_audio:
                try:
                    _ea_save_task(result["task_id"], exact_audio)
                except Exception as exc:
                    raise MuseVideoError(
                        f"Task {result.get('task_id')} đã tạo nhưng chưa lưu được audio: {exc}. "
                        "Không tạo lại task; tải bằng download --audio <MP3>."
                    ) from exc
                result.update({
                    "voice": "giongai", "use_giongai_audio": True,
                    "exact_audio": "applied_on_download", "lip_sync_guaranteed": False,
                })
            _print(result)
            return 0
        if args.command == "upload-image":
            _print(upload_reference_image(args.file))
            return 0
        if args.command == "check-voice":
            fallback = giongai_audio_fallback(args.audio, args.use_giongai)
            if fallback:
                _print({"ok": True, **fallback})
            else:
                _print({"ok": True, "status": "giongai_audio_available" if (args.audio or "").strip() else "muse_default", "voice": "muse_default" if not (args.audio or "").strip() else "giongai_audio"})
            return 0
        if args.command == "quote":
            built = build_create_payload("quote", duration=args.duration, aspect_ratio=args.aspect_ratio or None)
            if not built.get("ok"):
                raise MuseVideoError(str(built.get("error") or "Không tạo được báo giá."), status="BLOCKED")
            _print(quote_task(built["payload"]))
            return 0
        if args.command == "status":
            _print(get_task(args.task_id))
            return 0
        if args.command == "mux-audio":
            try:
                _print(replace_with_exact_audio(args.video, args.audio, args.dest))
            except Exception as exc:
                raise MuseVideoError(str(exc), status="BLOCKED") from exc
            return 0
        _print(download_mp4(args.url, Path(args.dest), audio=args.audio or None, task_id=args.task_id or None))
        return 0
    except MuseVideoError as exc:
        _print({"ok": False, "status": exc.status, "retryable": exc.retryable, "error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
