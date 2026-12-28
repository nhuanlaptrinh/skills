#!/usr/bin/env python3
"""Create a long Muse video from independent scenes concurrently, then concat."""
from __future__ import annotations
import argparse, json, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT=Path('/root/Apps/member_vps/docker-users/data/05_giangle/root/.openclaw/workspace')
CLIENT=ROOT/'skills/openclaw-muse-video-telegram/muse-face-video/scripts/muse_video_client.py'
if not CLIENT.exists(): CLIENT=ROOT/'skills/openclaw-muse-video-zalo/muse-face-video/scripts/muse_video_client.py'

def run(*args):
 p=subprocess.run([sys.executable,str(CLIENT),*map(str,args)],text=True,capture_output=True)
 if p.returncode: raise RuntimeError((p.stdout or p.stderr)[-1000:])
 try:return json.loads(p.stdout.strip().splitlines()[-1])
 except Exception as e: raise RuntimeError(f'Invalid Muse response: {p.stdout[-500:]}') from e

def one(i,prompt,duration,out,aspect):
 key=f'long-{out.stem}-{i}-{int(time.time())}'
 created=run('create','--prompt',prompt,'--duration',duration,'--aspect-ratio',aspect,'--idempotency-key',key)
 tid=created.get('task_id')
 if not tid: raise RuntimeError(f'scene {i}: no task_id')
 for _ in range(180):
  st=run('status','--task-id',tid); status=str(st.get('status','')).lower()
  if status in ('succeeded','completed','success'):
   url=st.get('media_url') or ((st.get('output') or {}).get('video_url'))
   if not url: raise RuntimeError(f'scene {i}: succeeded without media_url')
   run('download','--url',url,'--dest',out)
   return {'scene':i,'task_id':tid,'path':str(out)}
  if status in ('failed','error','cancelled','canceled','expired'): raise RuntimeError(f'scene {i}: {st.get("error_message") or status}')
  time.sleep(5)
 raise RuntimeError(f'scene {i}: timeout ({tid})')

def main():
 ap=argparse.ArgumentParser(); ap.add_argument('--prompts',required=True,help='JSON array or path to JSON array'); ap.add_argument('--output',required=True); ap.add_argument('--duration',type=int,default=30); ap.add_argument('--aspect-ratio',default='9:16'); ap.add_argument('--parallel',type=int,default=2); a=ap.parse_args()
 prompts=json.loads(Path(a.prompts).read_text() if Path(a.prompts).exists() else a.prompts)
 if not isinstance(prompts,list) or not prompts: raise SystemExit('prompts must be a non-empty JSON array')
 if any(not isinstance(x,str) or not x.strip() for x in prompts): raise SystemExit('each prompt must be text')
 out=Path(a.output); out.parent.mkdir(parents=True,exist_ok=True); work=out.with_suffix('.scenes'); work.mkdir(exist_ok=True)
 results=[]; errors=[]
 with ThreadPoolExecutor(max_workers=max(1,min(a.parallel,len(prompts)))) as ex:
  futs={ex.submit(one,i+1,p,min(a.duration,30),work/f'scene{i+1:02d}.mp4',a.aspect_ratio):i+1 for i,p in enumerate(prompts)}
  for f in as_completed(futs):
   try: results.append(f.result())
   except Exception as e: errors.append(str(e))
 if errors: print(json.dumps({'ok':False,'errors':errors,'completed':results},ensure_ascii=False)); return 2
 results.sort(key=lambda x:x['scene'])
 concat=work/'concat.txt'; concat.write_text(''.join(f"file '{Path(x['path']).as_posix()}'\n" for x in results))
 p=subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-f','concat','-safe','0','-i',str(concat),'-c','copy',str(out)],capture_output=True,text=True)
 if p.returncode: raise SystemExit(p.stderr)
 print(json.dumps({'ok':True,'output':str(out),'scenes':results,'parallel':a.parallel},ensure_ascii=False))
if __name__=='__main__': main()
