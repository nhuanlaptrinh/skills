#!/usr/bin/env python3
"""Analyze and render a multi-scene video timeline with FFmpeg."""
from __future__ import annotations
import argparse, json, shutil, subprocess, sys, tempfile, shlex
import os
from pathlib import Path

FFMPEG_BIN = "ffmpeg"
FFPROBE_BIN = "ffprobe"


def resolve_binary(requested, env_name, default_name):
    candidate = requested or os.environ.get(env_name) or default_name
    resolved = shutil.which(candidate)
    if resolved:
        return resolved
    path = Path(candidate).expanduser()
    if path.is_file() and os.access(path, os.X_OK):
        return str(path.resolve())
    raise RuntimeError(
        f"Không tìm thấy {default_name}. Đặt {env_name} hoặc truyền đường dẫn bằng tùy chọn CLI."
    )


def run(command):
    return subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)

def probe(path):
    result = run([FFPROBE_BIN, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)])
    if result.returncode or not result.stdout:
        raise RuntimeError(f"Không đọc được video {path}: {result.stderr[-500:]}")
    data = json.loads(result.stdout); streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video: raise RuntimeError(f"Tệp không có luồng video: {path}")
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    return {"path": str(path.resolve()), "duration": float(data.get("format", {}).get("duration") or video.get("duration") or 0), "width": video.get("width"), "height": video.get("height"), "fps": video.get("r_frame_rate"), "video_codec": video.get("codec_name"), "audio": bool(audio), "audio_codec": audio.get("codec_name") if audio else None}

def analyze(args):
    scenes = []
    for raw in args.videos:
        path = Path(raw).expanduser()
        if not path.is_file(): raise RuntimeError(f"Không thấy tệp: {path}")
        info = probe(path); scenes.append({"id": f"scene-{len(scenes)+1}", "source": info["path"], "metadata": info})
    payload = {"version": 1, "settings": {"width": args.width, "height": args.height, "fps": args.fps}, "scenes": scenes}
    Path(args.output).expanduser().write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2)); return 0


def _can_stream_copy(scenes, sources, width, height, fps):
    if any(scene.get("start") is not None or scene.get("end") is not None for scene in scenes):
        return False
    infos = [probe(source) for source in sources]
    first = infos[0]
    # concat demuxer requires identical stream parameters. Keep this check
    # strict so the fast path never creates a broken or drifting output.
    for info in infos:
        if (info["width"], info["height"], info["fps"], info["video_codec"], info["audio"], info["audio_codec"]) != (first["width"], first["height"], first["fps"], first["video_codec"], first["audio"], first["audio_codec"]):
            return False
    return first["video_codec"] in {"h264", "hevc", "mpeg4", "vp9", "av1"}

def render(args):
    data = json.loads(Path(args.timeline).expanduser().read_text(encoding="utf-8")); settings = data.get("settings", {})
    width, height, fps = args.width or settings.get("width", 1280), args.height or settings.get("height", 720), args.fps or settings.get("fps", 30)
    scenes = data.get("scenes", [])
    if not scenes: raise RuntimeError("Timeline không có cảnh")
    sources = []
    for scene in scenes:
        source = Path(scene.get("source", "")).expanduser()
        if not source.is_file(): raise RuntimeError(f"Không thấy source của {scene.get('id', 'cảnh')}: {source}")
        sources.append(source)
    output = Path(args.output).expanduser(); output.parent.mkdir(parents=True, exist_ok=True)

    # Fast path for a pure join. When every input already has matching MP4
    # streams and there are no trims, concatenating packets avoids decoding
    # and re-encoding the same frames twice. Fall back to the safe normalizer
    # below for mixed formats, dimensions, FPS, audio, or timeline cuts.
    if not args.preview and _can_stream_copy(scenes, sources, width, height, fps):
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as listing:
            listing_path = Path(listing.name)
            for source in sources:
                listing.write("file " + shlex.quote(str(source.resolve())) + "\n")
        try:
            result = run([FFMPEG_BIN, "-y", "-f", "concat", "-safe", "0", "-i", str(listing_path), "-c", "copy", "-movflags", "+faststart", str(output)])
            if result.returncode == 0:
                print(json.dumps({"output": str(output.resolve()), "preview": False, "scenes": len(scenes), "mode": "stream-copy"}, ensure_ascii=False)); return 0
        finally:
            listing_path.unlink(missing_ok=True)

    with tempfile.TemporaryDirectory(prefix="long-video-") as temp:
        normalized = []
        for index, (scene, source) in enumerate(zip(scenes, sources)):
            target = Path(temp) / f"scene-{index:04d}.mp4"
            vf = f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,fps={fps},format=yuv420p"
            input_args = [FFMPEG_BIN, "-y"]
            if scene.get("start") is not None:
                input_args += ["-ss", str(float(scene["start"]))]
            if scene.get("end") is not None and scene.get("start") is not None:
                length = float(scene["end"]) - float(scene["start"])
                if length <= 0: raise RuntimeError(f"Khoảng thời gian không hợp lệ ở {scene.get('id', index+1)}")
                input_args += ["-t", str(length)]
            input_args += ["-i", str(source), "-vf", vf, "-map", "0:v:0", "-map", "0:a:0?", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-shortest", str(target)]
            result = run(input_args)
            if result.returncode: raise RuntimeError(f"Chuẩn hóa {scene.get('id', index+1)} thất bại: {result.stderr[-1000:]}")
            normalized.append(target)
        # Use the concat *filter*, not the concat demuxer. The demuxer can
        # preserve inconsistent input timestamps and produce a file whose
        # audio duration exceeds its video duration (or appears silent).
        inputs = []
        filters = []
        for i, path in enumerate(normalized):
            inputs += ["-i", str(path)]
            filters.append(f"[{i}:v:0]setpts=PTS-STARTPTS[v{i}]")
            filters.append(f"[{i}:a:0]aresample=48000,asetpts=PTS-STARTPTS[a{i}]")
        links = "".join(f"[v{i}][a{i}]" for i in range(len(normalized)))
        filters.append(f"{links}concat=n={len(normalized)}:v=1:a=1[vout][aout]")
        vf = "[vout]scale=640:-2" if args.preview else "[vout]"
        if args.preview:
            filters.append("[vout]scale=640:-2[vfinal]"); vf = "[vfinal]"
        cmd = ["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(filters), "-map", vf, "-map", "[aout]", "-c:v", "libx264", "-preset", "veryfast" if args.preview else "medium", "-crf", "28" if args.preview else "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", str(output)]
        result = run(cmd)
        if result.returncode: raise RuntimeError(f"Ghép timeline thất bại: {result.stderr[-1200:]}")
    print(json.dumps({"output": str(output.resolve()), "preview": bool(args.preview), "scenes": len(scenes)}, ensure_ascii=False)); return 0

def inspect(args):
    out = Path(args.output).expanduser(); out.mkdir(parents=True, exist_ok=True)
    results = []
    for raw in args.videos:
        source = Path(raw).expanduser()
        if not source.is_file(): raise RuntimeError(f"Không thấy tệp: {source}")
        stem = source.stem.replace(" ", "_")
        audio = out / f"{stem}-audio.wav"
        duration = probe(source)["duration"]
        points = [args.at] if args.samples <= 1 else sorted(set(max(0.0, min(duration - 0.05, duration * n / args.samples)) for n in range(args.samples)))
        frames = []
        for index, point in enumerate(points, 1):
            frame = out / f"{stem}-frame-{index:02d}.jpg"
            frame_result = run([FFMPEG_BIN, "-y", "-ss", str(point), "-i", str(source), "-frames:v", "1", "-q:v", "2", str(frame)])
            if frame_result.returncode: raise RuntimeError(f"Không trích được khung hình {source}: {frame_result.stderr[-500:]}")
            frames.append(str(frame.resolve()))
        audio_result = run([FFMPEG_BIN, "-y", "-i", str(source), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(audio)])
        results.append({"source": str(source.resolve()), "frames": frames, "audio": str(audio.resolve()), "has_audio": audio_result.returncode == 0, "duration": duration})
    print(json.dumps({"items": results}, ensure_ascii=False, indent=2)); return 0

def main():
    parser = argparse.ArgumentParser(description=__doc__); sub = parser.add_subparsers(dest="command", required=True)
    parser.add_argument("--ffmpeg", help="Đường dẫn ffmpeg. Mặc định dùng FFMPEG_BIN hoặc PATH.")
    parser.add_argument("--ffprobe", help="Đường dẫn ffprobe. Mặc định dùng FFPROBE_BIN hoặc PATH.")
    a = sub.add_parser("analyze"); a.add_argument("--output", required=True); a.add_argument("--width", type=int, default=1280); a.add_argument("--height", type=int, default=720); a.add_argument("--fps", type=int, default=30); a.add_argument("videos", nargs="+"); a.set_defaults(func=analyze)
    r = sub.add_parser("render"); r.add_argument("--timeline", required=True); r.add_argument("--output", required=True); r.add_argument("--preview", action="store_true"); r.add_argument("--width", type=int); r.add_argument("--height", type=int); r.add_argument("--fps", type=int); r.set_defaults(func=render)
    i = sub.add_parser("inspect", help="Trích khung hình đại diện và WAV để trợ lý phân tích nội dung")
    i.add_argument("--output", required=True); i.add_argument("--at", type=float, default=0); i.add_argument("--samples", type=int, default=3, help="Số khung hình đại diện mỗi video"); i.add_argument("videos", nargs="+"); i.set_defaults(func=inspect)
    args = parser.parse_args()
    global FFMPEG_BIN, FFPROBE_BIN
    try:
        FFMPEG_BIN = resolve_binary(args.ffmpeg, "FFMPEG_BIN", "ffmpeg")
        FFPROBE_BIN = resolve_binary(args.ffprobe, "FFPROBE_BIN", "ffprobe")
    except RuntimeError as exc:
        parser.error(str(exc))
    try: return args.func(args)
    except (OSError, RuntimeError, json.JSONDecodeError) as exc: print(f"long-video-editor: {exc}", file=sys.stderr); return 2

if __name__ == "__main__": raise SystemExit(main())
