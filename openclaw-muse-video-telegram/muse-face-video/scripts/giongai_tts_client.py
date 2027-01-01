#!/usr/bin/env python3
"""Generate Vietnamese speech with giongai.cloud and download the completed MP3.

API key is read from GIONGAI_API_KEY or XI_API_KEY in the environment, then from
a nearby .env file (script directory, its parent, the current directory, or the
OpenClaw state directory). The key is never printed.

Fallback signal (documented):
  If neither key is set, or giongai.cloud cannot produce the MP3, this script
  does NOT print BLOCKED and does NOT ask anyone to enable a permission.
  It prints one JSON object and exits with code 10:
    {"ok": true, "status": "fallback_muse_voice", "voice": "muse_default",
     "reason": "missing_giongai_key" | "giongai_unavailable", ...}
  The caller then creates the video with Muse's own voice:
    python3 scripts/muse_video_client.py create --prompt "..." \
      --approved-dialogue "..." --audio-prompt "..."
  Exit code 0 means the MP3 was written. Other non-zero codes are usage errors.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = "https://api.giongai.cloud"
VOICES = {"male": "3VnrjnYrskPMDsapTr8X", "female": "pGapy9MNHCukzJtjavF0"}
FALLBACK_EXIT = 10
FALLBACK_STATUS = "fallback_muse_voice"
NEXT_COMMAND = (
    'python3 scripts/muse_video_client.py create --prompt "..." '
    '--approved-dialogue "..." --audio-prompt "Giọng tiếng Việt tự nhiên, rõ ràng; đọc đúng lời thoại đã duyệt."'
)


def _env_candidates() -> list[Path]:
    here = Path(__file__).resolve().parent
    found = [here / ".env", here.parent / ".env", Path.cwd() / ".env"]
    state = (os.environ.get("OPENCLAW_STATE_DIR") or "").strip()
    if state:
        found.append(Path(state).expanduser() / ".env")
    unique: list[Path] = []
    for path in found:
        if path not in unique:
            unique.append(path)
    return unique


def _key_from_env_file(path: Path) -> str:
    if not path.is_file():
        return ""
    try:
        lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except OSError:
        return ""
    values: dict[str, str] = {}
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        name, value = line.split("=", 1)
        values[name.strip()] = value.strip().strip('"').strip("'")
    return values.get("GIONGAI_API_KEY") or values.get("XI_API_KEY") or ""


def load_giongai_key() -> str:
    key = (os.environ.get("GIONGAI_API_KEY") or os.environ.get("XI_API_KEY") or "").strip()
    if key:
        return key
    for path in _env_candidates():
        key = _key_from_env_file(path).strip()
        if key:
            return key
    return ""


def emit_fallback(reason: str) -> int:
    print(json.dumps({
        "ok": True,
        "status": FALLBACK_STATUS,
        "voice": "muse_default",
        "reason": reason,
        "use_giongai_audio": False,
        "next_command": NEXT_COMMAND,
    }, ensure_ascii=False))
    return FALLBACK_EXIT


def request(method, path, key, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={"xi-api-key": key, "Content-Type": "application/json", "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:500]
        raise RuntimeError(f"giongai.cloud HTTP {e.code}: {detail}")


def main() -> int:
    p = argparse.ArgumentParser(description="giongai TTS. Missing key or unavailable giongai exits 10 with status fallback_muse_voice.")
    p.add_argument("--text", required=True)
    p.add_argument("--gender", choices=VOICES, default="female")
    p.add_argument("--voice-id")
    p.add_argument("--output", required=True)
    p.add_argument("--language-code", default="vi")
    p.add_argument("--model-id", default="eleven_v3")
    p.add_argument("--poll", type=int, default=3)
    p.add_argument("--timeout", type=int, default=300)
    a = p.parse_args()
    key = load_giongai_key()
    if not key:
        return emit_fallback("missing_giongai_key")
    try:
        voice = a.voice_id or VOICES[a.gender]
        task = request("POST", f"/v1/text-to-speech/{voice}", key, {"text": a.text, "model_id": a.model_id, "provider": "elevenlabs", "language_code": a.language_code, "voice_settings": {"stability": 0.5, "speed": 1.0}})
        task_id = task.get("id")
        if not task_id:
            return emit_fallback("giongai_unavailable")
        deadline = time.time() + a.timeout
        while time.time() < deadline:
            item = request("GET", f"/v1/history/{task_id}", key)
            status = item.get("status")
            if status == "completed":
                url = (item.get("result") or {}).get("audio_url")
                if not url or not str(url).startswith("https://"):
                    return emit_fallback("giongai_unavailable")
                audio_req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36", "Accept": "*/*"})
                with urllib.request.urlopen(audio_req, timeout=120) as audio_response:
                    audio_data = audio_response.read()
                with open(a.output, "wb") as audio_file:
                    audio_file.write(audio_data)
                print(json.dumps({"ok": True, "task_id": task_id, "audio": os.path.abspath(a.output)}))
                return 0
            if status == "failed":
                return emit_fallback("giongai_unavailable")
            time.sleep(max(1, a.poll))
        return emit_fallback("giongai_unavailable")
    except Exception:
        return emit_fallback("giongai_unavailable")


if __name__ == "__main__":
    raise SystemExit(main())
