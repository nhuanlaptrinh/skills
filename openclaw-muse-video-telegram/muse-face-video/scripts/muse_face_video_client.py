#!/usr/bin/env python3
"""Headless Muse face-presenter pipeline for Telegram/Zalo media commands.

Receives a source video and face image, submits them to Muse and downloads the
finished MP4.  No browser or local web server is required.
"""
from __future__ import annotations
import argparse, json, sys, time, subprocess, shutil
from pathlib import Path

try:
    from muse_face_video_core import (ToolError, TemporaryVideoHost,
        normalize_source_video, probe_video, upload_source_video, upload_source_media, wait_for_public_video, wait_for_public_media, upload_reference_image, build_prompt, mux_original_audio,
        create_task, read_task, download_video, suggest_script_from_video, parse_script_json)
except ImportError as exc:
    raise SystemExit(f"Thiếu runtime Muse face-video core: {exc}")

def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--video", default="", help="Local video is disabled; use --video-url.")
    p.add_argument("--video-url", default="", help="Public HTTPS MP4/MOV URL (required; no cloudflared).")
    p.add_argument("--audio-url", default="", help="Public HTTPS audio URL to preserve original speech/audio.")
    p.add_argument("--audio-original", action="store_true", help="(Mặc định với video cục bộ) giữ và tải audio gốc lên làm tham chiếu.")
    p.add_argument("--face", required=True)
    p.add_argument("--dialogue", default="", help="Approved dialogue; if omitted, AI suggests it from the source video.")
    p.add_argument("--suggest-script", action="store_true", help="Suggest dialogue from the source video (default when dialogue is omitted).")
    p.add_argument("--duration", type=int, default=10)
    p.add_argument("--aspect-ratio", default="9:16")
    p.add_argument("--output", default="")
    p.add_argument("--poll", type=int, default=10)
    a = p.parse_args(argv)
    work = Path(a.output).expanduser().resolve().parent if a.output else Path.cwd()
    work.mkdir(parents=True, exist_ok=True)
    normalized = work / f"muse-source-{int(time.time())}.mp4"
    host = None
    source_audio_path = None
    try:
        if a.video and a.video_url:
            raise ToolError("BLOCKED: chỉ truyền --video hoặc --video-url, không truyền cả hai.")
        video_url = (a.video_url or "").strip()
        if a.video:
            video_path = Path(a.video).expanduser().resolve()
            if not video_path.is_file():
                raise ToolError(f"Không thấy video mẫu: {video_path}")
            normalized = work / f"muse-source-{int(time.time())}.mp4"
            normalize_source_video(video_path, normalized)
            # Keep the untouched source for the final audio mux. The
            # normalized reference is deliberately re-encoded for Muse and
            # must never be used as the "original" soundtrack.
            source_audio_path = video_path if probe_video(video_path).get("has_audio") else None
            video_url = upload_source_video(normalized)
            wait_for_public_video(video_url)
        if not video_url.startswith("https://"):
            raise ToolError(
                "BLOCKED: cần --video (video mẫu cục bộ để upload lên media host HTTPS) "
                "hoặc --video-url HTTPS công khai ổn định."
            )
        host_name = video_url.split("//", 1)[1].split("/", 1)[0].split(":", 1)[0].lower()
        if host_name in {"localhost", "127.0.0.1", "::1"} or host_name.endswith(".local"):
            raise ToolError("BLOCKED: --video-url phải là host HTTPS công khai, không phải host nội bộ.")
        audio_url = (a.audio_url or "").strip()
        # Face replacement must never make Muse invent a new voice. When a
        # local source has audio, extract it automatically (the flag remains
        # for backwards-compatible explicit intent) and use the untouched
        # source again for the final bit-exact mux.
        if source_audio_path:
            if not normalized.is_file():
                raise ToolError("Không có bản video đã chuẩn hóa để tách audio gốc.")
            audio_path = work / f"muse-source-audio-{int(time.time())}.mp3"
            ffmpeg = shutil.which("ffmpeg")
            if not ffmpeg:
                raise ToolError("Thiếu ffmpeg để tách audio gốc.")
            try:
                subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source_audio_path or normalized), "-vn", "-ac", "2", "-ar", "44100", "-b:a", "192k", str(audio_path)], check=True, timeout=180)
                audio_url = upload_source_media(audio_path, mime="audio/mpeg", filename="source.mp3")
                wait_for_public_media(audio_url, expected_prefix="audio/")
            finally:
                try: audio_path.unlink(missing_ok=True)
                except OSError: pass
        image_url = upload_reference_image(Path(a.face))
        dialogue = (a.dialogue or "").strip()
        if not dialogue and not audio_url:
            suggested = suggest_script_from_video(Path(a.video) if a.video else normalized, duration=a.duration)
            dialogue = parse_script_json(suggested).get("dialogue", "").strip()
            if not dialogue:
                raise ToolError("AI không đề xuất được lời thoại từ video mẫu.")
        if audio_url:
            dialogue = "Giữ nguyên audio, giọng nói và lời thoại gốc của video mẫu; không tạo lời thoại mới."
        preserve_audio = bool(audio_url and source_audio_path)
        prompt = build_prompt(dialogue, a.duration, preserve_audio=bool(audio_url))
        task_id = create_task(prompt=prompt,
                              image_url=image_url, video_url=video_url, duration=a.duration,
                              aspect_ratio=a.aspect_ratio, job_id=f"face-{int(time.time()*1000)}",
                              audio_url=audio_url, preserve_audio=bool(audio_url))
        print(json.dumps({"ok": True, "task_id": task_id, "status": "queued"}, ensure_ascii=False), flush=True)
        while True:
            state = read_task(task_id)
            status = state.get("status", "")
            if status in {"succeeded", "completed", "success", "done"}:
                out = Path(a.output).expanduser().resolve() if a.output else work / f"muse-face-{task_id}.mp4"
                if preserve_audio:
                    generated = out.with_name(out.stem + ".muse-generated.mp4")
                    download_video(state["media_url"], generated)
                    mux_original_audio(source_audio_path, generated, out)
                    generated.unlink(missing_ok=True)
                else:
                    download_video(state["media_url"], out)
                print(json.dumps({"ok": True, "task_id": task_id, "status": status, "output": str(out)}, ensure_ascii=False), flush=True)
                return 0
            if status in {"failed", "error", "cancelled", "canceled", "expired"}:
                raise ToolError(state.get("error") or f"Muse task {status}")
            time.sleep(max(3, a.poll))
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), flush=True)
        return 2
    finally:
        if host:
            host.close()
        try: normalized.unlink(missing_ok=True)
        except OSError: pass

if __name__ == "__main__":
    raise SystemExit(main())
