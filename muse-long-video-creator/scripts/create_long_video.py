#!/usr/bin/env python3
"""Create a long Muse video from independent scenes concurrently, then concat."""
from __future__ import annotations
import argparse, json, os, subprocess, sys, time
import shutil
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
SKILLS_ROOT = SCRIPT_DIR.parent.parent.parent


def resolve_file(requested, env_names, candidates, label):
    values = []
    if requested:
        values.append(requested)
    values.extend(os.environ.get(name, "").strip() for name in env_names)
    values.extend(str(path) for path in candidates)
    seen = set()
    for raw in values:
        if not raw or raw in seen:
            continue
        seen.add(raw)
        path = Path(raw).expanduser()
        if path.is_file():
            return path.resolve()
    hint = " hoặc ".join(env_names)
    raise RuntimeError(f"Không tìm thấy {label}. Truyền --client hoặc đặt {hint}.")


def client_candidates():
    relative = (
        Path("skills/openclaw-muse-video-telegram/muse-face-video/scripts/muse_video_client.py"),
        Path("skills/openclaw-muse-video-zalo/muse-face-video/scripts/muse_video_client.py"),
        Path("scripts/muse_video_client.py"),
    )
    roots = []
    for name in ("MUSE_SKILLS_ROOT", "MUSE_WORKSPACE", "OPENCLAW_WORKSPACE", "OPENCLAW_WORKSPACE_DIR", "OPENCLAW_STATE_DIR"):
        value = os.environ.get(name, "").strip()
        if value:
            root = Path(value).expanduser()
            roots.extend((root, root / "workspace", root / "workspace-beatapi-video"))
    roots.append(SKILLS_ROOT)
    candidates = []
    for root in roots:
        candidates.extend(root / path for path in relative)
    return candidates


def resolve_binary(requested, env_name, default_name):
    candidate = requested or os.environ.get(env_name) or default_name
    resolved = shutil.which(candidate)
    if resolved:
        return resolved
    path = Path(candidate).expanduser()
    if path.is_file() and os.access(path, os.X_OK):
        return str(path.resolve())
    raise RuntimeError(f"Không tìm thấy {default_name}. Đặt {env_name} hoặc truyền tùy chọn CLI.")

def run(client, *args):
 p=subprocess.run([sys.executable,str(client),*map(str,args)],text=True,capture_output=True)
 if p.returncode: raise RuntimeError((p.stdout or p.stderr)[-1000:])
 try:return json.loads(p.stdout.strip().splitlines()[-1])
 except Exception as e: raise RuntimeError(f'Invalid Muse response: {p.stdout[-500:]}') from e

def one(i,prompt,duration,out,aspect,client,ffprobe):
 key=f'long-{out.stem}-{i}-{int(time.time())}'
 created=run(client,'create','--prompt',prompt,'--duration',duration,'--aspect-ratio',aspect,'--idempotency-key',key)
 tid=created.get('task_id')
 if not tid: raise RuntimeError(f'scene {i}: no task_id')
 for _ in range(180):
  st=run(client,'status','--task-id',tid); status=str(st.get('status','')).lower()
  if status in ('succeeded','completed','success'):
   url=st.get('media_url') or ((st.get('output') or {}).get('video_url'))
   if not url: raise RuntimeError(f'scene {i}: succeeded without media_url')
   run(client,'download','--url',url,'--dest',out)
   probe=subprocess.run([ffprobe,'-v','error','-select_streams','v:0','-show_entries','stream=codec_type','-of','csv=p=0',str(out)],text=True,capture_output=True)
   if probe.returncode or 'video' not in probe.stdout:
    raise RuntimeError(f'scene {i}: downloaded file has no valid video stream')
   return {'scene':i,'task_id':tid,'path':str(out)}
  if status in ('failed','error','cancelled','canceled','expired'): raise RuntimeError(f'scene {i}: {st.get("error_message") or status}')
  time.sleep(5)
 raise RuntimeError(f'scene {i}: timeout ({tid})')

def main():
 ap=argparse.ArgumentParser(); ap.add_argument('--prompts',required=True,help='JSON array or path to JSON array'); ap.add_argument('--output',required=True); ap.add_argument('--duration',type=int,default=30); ap.add_argument('--aspect-ratio',default='9:16'); ap.add_argument('--parallel',type=int,default=2); ap.add_argument('--client',help='Đường dẫn muse_video_client.py. Mặc định tự tìm trong skill/workspace.'); ap.add_argument('--ffmpeg',help='Đường dẫn ffmpeg. Mặc định dùng FFMPEG_BIN hoặc PATH.'); ap.add_argument('--ffprobe',help='Đường dẫn ffprobe. Mặc định dùng FFPROBE_BIN hoặc PATH.'); a=ap.parse_args()
 try:
  client=resolve_file(a.client, ('MUSE_VIDEO_CLIENT','OPENCLAW_MUSE_VIDEO_CLIENT'), client_candidates(), 'muse_video_client.py')
  ffmpeg=resolve_binary(a.ffmpeg,'FFMPEG_BIN','ffmpeg')
  ffprobe=resolve_binary(a.ffprobe,'FFPROBE_BIN','ffprobe')
 except RuntimeError as exc:
  ap.error(str(exc))
 prompts=json.loads(Path(a.prompts).read_text() if Path(a.prompts).exists() else a.prompts)
 if not isinstance(prompts,list) or not prompts: raise SystemExit('prompts must be a non-empty JSON array')
 if any(not isinstance(x,str) or not x.strip() for x in prompts): raise SystemExit('each prompt must be text')
 out=Path(a.output); out.parent.mkdir(parents=True,exist_ok=True); work=out.with_suffix('.scenes'); work.mkdir(exist_ok=True)
 results=[]; errors=[]
 with ThreadPoolExecutor(max_workers=max(1,min(a.parallel,len(prompts)))) as ex:
  futs={ex.submit(one,i+1,p,min(a.duration,30),work/f'scene{i+1:02d}.mp4',a.aspect_ratio,client,ffprobe):i+1 for i,p in enumerate(prompts)}
  for f in as_completed(futs):
   try: results.append(f.result())
   except Exception as e: errors.append(str(e))
 if errors: print(json.dumps({'ok':False,'errors':errors,'completed':results},ensure_ascii=False)); return 2
 results.sort(key=lambda x:x['scene'])
 concat=work/'concat.txt'; concat.write_text(''.join(f"file '{Path(x['path']).as_posix()}'\n" for x in results))
 p=subprocess.run([ffmpeg,'-hide_banner','-loglevel','error','-y','-f','concat','-safe','0','-i',str(concat),'-c','copy',str(out)],capture_output=True,text=True)
 if p.returncode: raise SystemExit(p.stderr)
 final_probe=subprocess.run([ffprobe,'-v','error','-select_streams','v:0','-show_entries','stream=codec_type','-of','csv=p=0',str(out)],text=True,capture_output=True)
 if final_probe.returncode or 'video' not in final_probe.stdout: raise SystemExit('Video cuối không có video stream hợp lệ.')
 print(json.dumps({'ok':True,'output':str(out),'scenes':results,'parallel':a.parallel},ensure_ascii=False))
if __name__=='__main__': main()
