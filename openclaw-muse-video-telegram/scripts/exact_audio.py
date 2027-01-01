#!/usr/bin/env python3
"""Replace a Muse video soundtrack with the supplied giongai audio.

Also installs automatic audio replacement into muse_video_client.py.
Does not perform lip synchronization.
"""
# exact-audio-runtime-start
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
# exact-audio-runtime-end


def _ea_replace_once(s, old, new):
    if s.count(old) != 1:
        raise RuntimeError(f"Không thể vá muse_video_client.py; điểm cần sửa xuất hiện {s.count(old)} lần: {old!r}")
    return s.replace(old, new, 1)


def patch_source(s):
    if _EA_MARK in s:
        return s
    source = _EAPath(__file__).read_text(encoding="utf-8")
    runtime = source.split("# exact-audio-runtime-start\n", 1)[1].split("# exact-audio-runtime-end", 1)[0]
    block = "\n" + _EA_MARK + "\n" + runtime + "\n_ea_install_runtime(globals())\n\n"
    s = _ea_replace_once(s, "\ndef main(", block + "def main(")
    s = _ea_replace_once(
        s,
        '    download.add_argument("--dest", required=True)\n',
        '    download.add_argument("--dest", required=True)\n'
        '    download.add_argument("--audio", default="", help="Giongai MP3 to use as the final soundtrack.")\n'
        '    download.add_argument("--task-id", default="", help="Task id; its saved giongai audio is applied automatically.")\n'
        '\n    mux = sub.add_parser("mux-audio", help="Replace the soundtrack of an existing local video.")\n'
        '    mux.add_argument("--video", required=True)\n'
        '    mux.add_argument("--audio", required=True)\n'
        '    mux.add_argument("--dest", required=True)\n',
    )
    s = _ea_replace_once(
        s,
        "            audio_prompt = args.audio_prompt\n",
        "            try:\n"
        "                exact_audio = _ea_prepare_create(args)\n"
        "            except Exception as exc:\n"
        "                raise MuseVideoError(str(exc), status=\"BLOCKED\") from exc\n"
        "            audio_prompt = args.audio_prompt\n",
    )
    s = _ea_replace_once(
        s,
        "            if fallback:\n                result.update(fallback)\n            _print(result)\n",
        "            if fallback:\n                result.update(fallback)\n"
        "            if exact_audio:\n"
        "                try:\n"
        "                    _ea_save_task(result[\"task_id\"], exact_audio)\n"
        "                except Exception as exc:\n"
        "                    raise MuseVideoError(\n"
        "                        f\"Task {result.get('task_id')} đã tạo nhưng chưa lưu được audio: {exc}. \"\n"
        "                        \"Không tạo lại task; tải bằng download --audio <MP3>.\"\n"
        "                    ) from exc\n"
        "                result.update({\n"
        "                    \"voice\": \"giongai\", \"use_giongai_audio\": True,\n"
        "                    \"exact_audio\": \"applied_on_download\", \"lip_sync_guaranteed\": False,\n"
        "                })\n"
        "            _print(result)\n",
    )
    s = _ea_replace_once(
        s,
        "        _print(download_mp4(args.url, Path(args.dest)))\n        return 0\n",
        "        if args.command == \"mux-audio\":\n"
        "            try:\n"
        "                _print(replace_with_exact_audio(args.video, args.audio, args.dest))\n"
        "            except Exception as exc:\n"
        "                raise MuseVideoError(str(exc), status=\"BLOCKED\") from exc\n"
        "            return 0\n"
        "        _print(download_mp4(args.url, Path(args.dest), audio=args.audio or None, task_id=args.task_id or None))\n"
        "        return 0\n",
    )
    compile(s, "muse_video_client.py", "exec")
    return s


def patch_client_file(path):
    path = _EAPath(path)
    s = path.read_text(encoding="utf-8")
    new = patch_source(s)
    if new == s:
        return "already"
    st = path.stat()
    fd, name = _ea_tempfile.mkstemp(prefix=".exact-patch-", dir=str(path.parent))
    try:
        with _ea_os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(new)
            f.flush()
            _ea_os.fsync(f.fileno())
        _ea_os.chmod(name, _ea_stat.S_IMODE(st.st_mode))
        _ea_os.replace(name, path)
    finally:
        if _ea_os.path.exists(name):
            _ea_os.unlink(name)
    return "patched"


def _ea_main():
    p = _ea_argparse.ArgumentParser(description=__doc__)
    p.add_argument("--install-client", help="Patch an installed muse_video_client.py atomically.")
    p.add_argument("--video")
    p.add_argument("--audio")
    p.add_argument("--output")
    a = p.parse_args()
    if a.install_client:
        print(_ea_json.dumps({"ok": True, "client": a.install_client, "result": patch_client_file(a.install_client)}))
        return 0
    if not (a.video and a.audio and a.output):
        p.error("--video, --audio and --output are required")
    print(_ea_json.dumps(replace_with_exact_audio(a.video, a.audio, a.output), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    _ea_sys.exit(_ea_main())
