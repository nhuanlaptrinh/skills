#!/usr/bin/env python3
"""Generate Vietnamese speech using the selected channel's private giongai key."""
import argparse, json, os, time, urllib.request, urllib.error
from pathlib import Path

BASE = 'https://api.giongai.cloud'
VOICES = {'male': 'q4pr8jxuSwaoNFLRwZqm', 'female': 'a5T2ut45uqUwQa1LFwmm'}
ROOT = Path(__file__).resolve().parents[1]
USER_AGENT = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'

def load_env(channel):
    path = ROOT / f'.env.{channel}'
    if not path.exists():
        return
    for raw in path.read_text().splitlines():
        if '=' not in raw or raw.lstrip().startswith('#'):
            continue
        name, value = raw.split('=', 1)
        os.environ.setdefault(name.strip(), value.strip().strip('"\''))

def request(method, path, key, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
        headers={'xi-api-key': key, 'Content-Type': 'application/json', 'User-Agent': USER_AGENT, 'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            return json.loads(response.read().decode())
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors='replace')[:500]
        raise RuntimeError(f'giongai.cloud HTTP {error.code}: {detail}')

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--channel', choices=('telegram', 'zalo'), required=True)
    parser.add_argument('--text', required=True)
    parser.add_argument('--gender', choices=VOICES, default='female')
    parser.add_argument('--voice-id')
    parser.add_argument('--output', required=True)
    parser.add_argument('--language-code', default='vi')
    parser.add_argument('--model-id', default='eleven_v3')
    parser.add_argument('--poll', type=int, default=3)
    parser.add_argument('--timeout', type=int, default=300)
    args = parser.parse_args()
    load_env(args.channel)
    key = os.getenv('GIONGAI_API_KEY') or os.getenv('XI_API_KEY')
    if not key:
        raise SystemExit('BLOCKED: chưa có API key trong file kênh riêng')
    voice = args.voice_id or os.getenv(f'GIONGAI_{args.gender.upper()}_VOICE_ID') or VOICES[args.gender]
    task = request('POST', f'/v1/text-to-speech/{voice}', key, {
        'text': args.text, 'model_id': args.model_id, 'provider': 'elevenlabs',
        'language_code': args.language_code,
        'voice_settings': {'stability': 0.5, 'speed': 1.0},
    })
    task_id = task.get('id')
    if not task_id:
        raise SystemExit('giongai.cloud không trả task id')
    deadline = time.time() + args.timeout
    while time.time() < deadline:
        item = request('GET', f'/v1/history/{task_id}', key)
        status = item.get('status')
        if status == 'completed':
            url = (item.get('result') or {}).get('audio_url')
            if not url or not url.startswith('https://'):
                raise SystemExit('BLOCKED: audio_url không phải HTTPS')
            audio_req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Accept': '*/*'})
            with urllib.request.urlopen(audio_req, timeout=120) as audio_response:
                audio_data = audio_response.read()
            with open(args.output, 'wb') as audio_file:
                audio_file.write(audio_data)
            print(json.dumps({'ok': True, 'channel': args.channel, 'task_id': task_id,
                              'audio': os.path.abspath(args.output)}))
            return
        if status == 'failed':
            raise SystemExit(f"TTS failed: {item.get('error') or 'unknown'}")
        time.sleep(max(1, args.poll))
    raise SystemExit('TTS timeout')

if __name__ == '__main__':
    main()
