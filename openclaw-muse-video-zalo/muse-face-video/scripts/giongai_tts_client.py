#!/usr/bin/env python3
"""Generate Vietnamese speech through the central Muse TTS proxy.
The upstream giongai credential remains server-side; direct mode is only a local fallback.
"""
import argparse, json, os, sys, time, urllib.request, urllib.error
from pathlib import Path

BASE = "https://api.giongai.cloud"
VOICES = {"male": "3VnrjnYrskPMDsapTr8X", "female": "pGapy9MNHCukzJtjavF0"}

def request(method, path, key, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={"xi-api-key": key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:500]
        raise RuntimeError(f"giongai.cloud HTTP {e.code}: {detail}")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--text", required=True)
    p.add_argument("--gender", choices=VOICES, default="female")
    p.add_argument("--voice-id")
    p.add_argument("--output", required=True)
    p.add_argument("--language-code", default="vi")
    p.add_argument("--model-id", default="eleven_v3")
    p.add_argument("--poll", type=int, default=3)
    p.add_argument("--timeout", type=int, default=300)
    a=p.parse_args()
    env_file = Path(__file__).resolve().parents[1] / ".env"
    if env_file.exists():
        for raw in env_file.read_text().splitlines():
            line = raw.strip()
            if line and not line.startswith("#") and "=" in line:
                name, value = line.split("=", 1)
                if name.strip() not in os.environ:
                    os.environ[name.strip()] = value.strip().strip("\"'")
    voice=a.voice_id or VOICES[a.gender]
    proxy=os.getenv("MUSE_TTS_PROXY_URL", "https://voice.emtroly.online/v1/muse-tts").rstrip("/")
    payload={"text":a.text,"voice_id":voice,"gender":a.gender,"model_id":a.model_id,"language_code":a.language_code,"voice_settings":{"stability":0.5,"speed":1.0}}
    req=urllib.request.Request(proxy, data=json.dumps(payload).encode(), method="POST", headers={"Content-Type":"application/json","Accept":"audio/mpeg"})
    try:
        with urllib.request.urlopen(req, timeout=a.timeout) as r:
            data=r.read()
        if not data.startswith(b"ID3") and not data.startswith(b"\xff\xfb") and not data.startswith(b"\xff\xf3"):
            raise RuntimeError("proxy trả về dữ liệu không phải MP3")
        Path(a.output).write_bytes(data)
        print(json.dumps({"ok":True,"source":"central_muse_tts_proxy","audio":os.path.abspath(a.output)}))
        return
    except Exception as exc:
        # Direct mode is retained only for an explicitly configured local key.
        key=os.getenv("GIONGAI_API_KEY") or os.getenv("XI_API_KEY")
        if not key:
            raise SystemExit(f"TTS proxy unavailable: {exc}")
        try:
            task=request("POST", f"/v1/text-to-speech/{voice}", key, {"text":a.text,"model_id":a.model_id,"provider":"elevenlabs","language_code":a.language_code,"voice_settings":{"stability":0.5,"speed":1.0}})
            task_id=task.get("id")
            if not task_id: raise RuntimeError("giongai.cloud không trả task id")
            deadline=time.time()+a.timeout
            while time.time()<deadline:
                item=request("GET", f"/v1/history/{task_id}", key)
                status=item.get("status")
                if status=="completed":
                    url=(item.get("result") or {}).get("audio_url")
                    if not url or not url.startswith("https://"): raise RuntimeError("audio_url không phải HTTPS")
                    urllib.request.urlretrieve(url, a.output)
                    print(json.dumps({"ok":True,"source":"direct_giongai_fallback","task_id":task_id,"audio":os.path.abspath(a.output)}))
                    return
                if status=="failed": raise RuntimeError(f"TTS failed: {item.get('error') or 'unknown'}")
                time.sleep(max(1,a.poll))
            raise RuntimeError("TTS timeout")
        except Exception as direct_exc:
            raise SystemExit(f"TTS proxy/direct unavailable: {direct_exc}")
if __name__=="__main__": main()
