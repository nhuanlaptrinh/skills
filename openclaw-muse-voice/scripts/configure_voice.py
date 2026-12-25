#!/usr/bin/env python3
"""Store a customer-provided giongai key/voice in a channel-local .env file."""
import argparse, os, re, stat, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULTS = {
    'GIONGAI_MALE_VOICE_ID': '3VnrjnYrskPMDsapTr8X',
    'GIONGAI_FEMALE_VOICE_ID': 'pGapy9MNHCukzJtjavF0',
}
KEY_RE = re.compile(r'^sk_[A-Za-z0-9._-]{12,}$')
VOICE_RE = re.compile(r'^[A-Za-z0-9_-]{6,128}$')

def env_path(channel):
    return ROOT / f'.env.{channel}'

def read_env(path):
    values = {}
    if path.exists():
        for raw in path.read_text().splitlines():
            line = raw.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, value = line.split('=', 1)
            values[key.strip()] = value.strip().strip('"\'')
    return values

def write_env(path, values):
    fd, tmp = tempfile.mkstemp(prefix=path.name + '.', dir=ROOT, text=True)
    try:
        os.fchmod(fd, stat.S_IRUSR | stat.S_IWUSR)
        with os.fdopen(fd, 'w') as handle:
            handle.write(''.join(f'{key}={value}\n' for key, value in values.items()))
            handle.flush(); os.fsync(handle.fileno())
        os.replace(tmp, path)
        os.chmod(path, 0o600)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--channel', choices=('telegram', 'zalo'), required=True)
    parser.add_argument('--gender', choices=('male', 'female'))
    parser.add_argument('--voice-id')
    parser.add_argument('--api-key-stdin', action='store_true')
    args = parser.parse_args()
    if args.voice_id and not args.gender:
        raise SystemExit('Cần --gender khi cập nhật voice ID.')
    if args.voice_id and not VOICE_RE.fullmatch(args.voice_id):
        raise SystemExit('BLOCKED: voice ID không hợp lệ.')
    path = env_path(args.channel)
    values = read_env(path)
    for key, value in DEFAULTS.items():
        values.setdefault(key, value)
    if args.api_key_stdin:
        key = sys.stdin.readline().strip()
        if not KEY_RE.fullmatch(key):
            raise SystemExit('BLOCKED: API key không đúng định dạng.')
        values['GIONGAI_API_KEY'] = key
    elif not values.get('GIONGAI_API_KEY'):
        raise SystemExit('BLOCKED: dùng --api-key-stdin để lưu API key từ chat.')
    if args.voice_id:
        values[f'GIONGAI_{args.gender.upper()}_VOICE_ID'] = args.voice_id
    write_env(path, values)
    print('{"ok":true,"stored":true,"channel":"%s","permissions":"600"}' % args.channel)

if __name__ == '__main__':
    main()
