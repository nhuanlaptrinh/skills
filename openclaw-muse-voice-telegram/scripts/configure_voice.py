#!/usr/bin/env python3
"""Store a customer-provided giongai key/voice in this skill's private .env.
Read the key from stdin so it is not placed in shell arguments or output.
"""
import argparse, os, re, stat, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / '.env'
KEY_RE = re.compile(r'^sk_[A-Za-z0-9._-]{12,}$')
DEFAULTS = {
    'GIONGAI_MALE_VOICE_ID': '3VnrjnYrskPMDsapTr8X',
    'GIONGAI_FEMALE_VOICE_ID': 'pGapy9MNHCukzJtjavF0',
}

def read_env():
    values = {}
    if ENV.exists():
        for raw in ENV.read_text().splitlines():
            line = raw.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            k, v = line.split('=', 1)
            values[k.strip()] = v.strip().strip('"\'')
    return values

def write_env(values):
    ROOT.mkdir(parents=True, exist_ok=True)
    content = ''.join(f'{k}={v}\n' for k, v in values.items())
    fd, tmp = tempfile.mkstemp(prefix='.env.', dir=ROOT, text=True)
    try:
        os.fchmod(fd, stat.S_IRUSR | stat.S_IWUSR)
        with os.fdopen(fd, 'w') as f:
            f.write(content)
            f.flush(); os.fsync(f.fileno())
        os.replace(tmp, ENV)
        os.chmod(ENV, 0o600)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--gender', choices=('male', 'female'))
    p.add_argument('--voice-id')
    p.add_argument('--api-key-stdin', action='store_true', help='read key from stdin and save it')
    a = p.parse_args()
    values = read_env()
    values.setdefault('GIONGAI_MALE_VOICE_ID', DEFAULTS['GIONGAI_MALE_VOICE_ID'])
    values.setdefault('GIONGAI_FEMALE_VOICE_ID', DEFAULTS['GIONGAI_FEMALE_VOICE_ID'])
    if a.api_key_stdin:
        key = sys.stdin.readline().strip()
        if not KEY_RE.fullmatch(key):
            raise SystemExit('BLOCKED: API key không đúng định dạng.')
        values['GIONGAI_API_KEY'] = key
    elif 'GIONGAI_API_KEY' not in values or not values['GIONGAI_API_KEY']:
        raise SystemExit('BLOCKED: dùng --api-key-stdin để lưu API key từ chat.')
    if a.voice_id:
        if not a.gender:
            raise SystemExit('Cần --gender khi cập nhật voice ID.')
        if not re.fullmatch(r'[A-Za-z0-9_-]{6,128}', a.voice_id):
            raise SystemExit('BLOCKED: voice ID không hợp lệ.')
        values[f'GIONGAI_{a.gender.upper()}_VOICE_ID'] = a.voice_id
    write_env(values)
    print('{"ok":true,"stored":true,"env":"skill-local","permissions":"600"}')

if __name__ == '__main__': main()
