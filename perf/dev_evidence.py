"""Bounded read-only evidence collection and allowlisted PS4 diagnostic commands.
All video decoding is temporary; no complete MP4 is downloaded by sample.
"""
from __future__ import annotations
import argparse, contextlib, ftplib, http.server, io, json, os, pathlib, posixpath, re, shutil, subprocess, tempfile, threading, time, uuid
import dev_manager as dm
import critical_path
import sustained
from datetime import datetime,timedelta
from statistics import median
from math import dist

TITLE='/user/av_contents/video/NPXS20001/LBTY00001'
VERBS={'start','stop','auto-on','auto-off','profile','mark','status'}
SCENES={0:'unknown',1:'frontend',2:'gameplay-candidate'}

def status_parse(data):
    fields=data.decode('ascii').strip().split()
    if len(fields)!=8: raise ValueError('Invalid status')
    session,ack,running,auto,scene,frame,mono=map(int,fields[:7])
    if not session or ack<0 or running not in (0,1) or auto not in (0,1) or scene not in SCENES or frame<0 or mono<0 or not fields[7].startswith('slim-'): raise ValueError('Invalid status')
    return dict(session=session,ack=ack,running=bool(running),auto=bool(auto),scene=SCENES[scene],frame=frame,monotonic_ns=mono,build=fields[7])

def status(c,f=None):
    if f is None:
        with c.connect() as f: return status(c,f)
    s=status_parse(c.read(f,dm.remote_path(c.cfg['game_dir'])+'/dev-status.txt'))
    try: s['mdtm']=f.sendcmd('MDTM '+dm.remote_path(c.cfg['game_dir'])+'/dev-status.txt').removeprefix('213 ')
    except ftplib.error_perm: s['mdtm']=None
    return s

def request(c,verb,arg=0,timeout=12):
    if verb not in VERBS or not (20<=arg<=60 if verb=='profile' else arg==0): raise ValueError('Command not allowed: profile requires 20–60 s; others require arg=0')
    game=dm.remote_path(c.cfg['game_dir']); final=game+'/dev-command.txt'
    temp=final+'.'+uuid.uuid4().hex[:12]+'.part'; backup=temp+'.bak'
    with c.connect() as f:
        before=status(c,f); ident=max(time.time_ns(),before['ack']+1)
        payload=f"{before['session']} {ident} {verb} {arg}\n".encode('ascii')
        moved=False
        try:
            c.upload(f,io.BytesIO(payload),temp,len(payload))
            if c.read(f,temp)!=payload: raise IOError('Command not verified')
            if c.exists(f,final): f.rename(final,backup); moved=True
            f.rename(temp,final)
        except Exception:
            if moved:
                try: f.rename(backup,final)
                except Exception: pass
            try: f.delete(temp)
            except Exception: pass
            raise
        if moved:
            try: f.delete(backup)
            except ftplib.error_perm: pass
    until=time.monotonic()+timeout
    while time.monotonic()<until:
        time.sleep(.7)
        after=status(c)
        if after['session']!=before['session']: raise RuntimeError('Game restarted; command not acknowledged')
        if after['ack']==ident: return after
        if after['ack']>ident: raise RuntimeError('Another command superseded the request')
    raise RuntimeError('No game acknowledgement. Status may be from a closed session.')

def list_entries(f,p):
    lines=[]; f.retrlines('LIST '+dm.remote_path(p),lines.append)
    rows=[]
    for line in lines:
        x=line.split(maxsplit=8)
        if len(x)!=9 or x[-1] in ('.','..') or '/' in x[-1] or any(q in x[-1] for q in '\r\n\x00'): continue
        try: size=int(x[4])
        except ValueError: continue
        rows.append(dict(path=posixpath.join(p,x[-1]),size=size,mtime_display=' '.join(x[5:8]),directory=x[0].startswith('d'),regular=x[0].startswith('-')))
    return rows

def video_inventory(c):
    rows=[]
    with c.connect() as f:
        def visit(p,depth):
            if depth>3: return
            for e in list_entries(f,p):
                if e['directory']: visit(e['path'],depth+1)
                elif e['regular'] and e['path'].lower().endswith('.mp4'): rows.append(e)
        visit(TITLE,0)
    return sorted(rows,key=lambda e:posixpath.basename(e['path']),reverse=True)

def crash_inventory(c,download=None):
    # Do not collect unrelated apps or large core dumps.
    rows=[]; base=dm.remote_path(c.cfg['game_dir'])
    with c.connect() as f:
        for path in ['/data/gta4-ps4-startup-error.log']:
            try:
                n=f.size(path)
                if n is not None: rows.append(dict(path=path,size=n))
            except ftplib.error_perm: pass
        for directory in [base+'/logs','/data/LBTY00001','/data/sce_coredumps']:
            try: entries=list_entries(f,directory)
            except ftplib.error_perm: continue
            for e in entries:
                name=posixpath.basename(e['path'])
                if e['regular'] and (re.search(r'crash|fatal|startup-error|gpu-flight|stall-probe',name,re.I) if directory!='/data/sce_coredumps' else re.search(r'LBTY00001|Liberty|GTA4',name,re.I)): rows.append(e)
        if download is not None:
            download.mkdir(parents=True,exist_ok=True)
            for e in rows:
                if e['size']>4*1024*1024 or not re.search(r'\.(log|txt|jsonl|json|csv)$',e['path'],re.I): continue
                dest=download/dm.safe_filename(posixpath.basename(e['path']))
                data=c.read(f,e['path'])
                if len(data)<=4*1024*1024: dest.write_bytes(data)
    return rows

def identity(c):
    result={}
    with c.connect() as f:
        try: result['runtime_status']=status(c,f)
        except (ftplib.error_perm,ValueError): result['runtime_status']=None
        import hashlib,tomllib
        cfg=c.read(f,dm.remote_path(c.cfg['game_dir'])+'/native.toml')
        result['config_sha256']=hashlib.sha256(cfg).hexdigest(); result['log_file']=tomllib.loads(cfg.decode('utf-8-sig')).get('log_file')
        try: result['installed_pkg_bytes']=f.size('/user/app/LBTY00001/app.pkg')
        except ftplib.error_perm: result['installed_pkg_bytes']=None
    # Size alone never proves build identity.
    result['identity_note']='Runtime build marker is authoritative when fresh; package size is not a hash.'
    return result

def ffmpeg_path():
    explicit=os.getenv('LIBERTY_FFMPEG')
    if explicit and pathlib.Path(explicit).is_file(): return explicit
    if f:=shutil.which('ffmpeg'): return f
    f=next(pathlib.Path('/tmp/liberty-video-tools').glob('imageio_ffmpeg/binaries/ffmpeg-*'),None)
    if f: return str(f)
    raise RuntimeError('FFmpeg unavailable. Set LIBERTY_FFMPEG or install imageio-ffmpeg in temporary storage.')

def sample_video(c,entry,times,out):
    remote=dm.remote_path(entry['path']); size=entry['size']
    if not remote.startswith(TITLE+'/') or not remote.endswith('.mp4') or size<=0: raise ValueError('Video outside title directory')
    if not 1<=len(times)<=12 or any(not 0<=x<=7200 for x in times): raise ValueError('Up to 12 samples between 0 and 7200 s')
    out.mkdir(parents=True,exist_ok=True)
    count=[0]; lock=threading.Lock(); budget=96*1024*1024
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_HEAD(self):
            if self.path!='/video.mp4': self.send_error(404); return
            self.send_response(200); self.send_header('Content-Length',str(size)); self.send_header('Accept-Ranges','bytes'); self.end_headers()
        def do_GET(self):
            if self.path!='/video.mp4': self.send_error(404); return
            r=self.headers.get('Range',''); m=re.fullmatch(r'bytes=(\d+)-(\d*)',r)
            if r and not m: self.send_error(416); return
            a=int(m[1]) if m else 0; b=min(int(m[2]),size-1) if m and m[2] else size-1
            if a>b or a>=size: self.send_error(416); return
            try:
                with c.connect() as f:
                    sock,_=f.ntransfercmd('RETR '+remote,rest=a if a else None)
                    with sock:
                        self.send_response(206 if m else 200)
                        if m: self.send_header('Content-Range',f'bytes {a}-{b}/{size}')
                        self.send_header('Content-Length',str(b-a+1)); self.send_header('Accept-Ranges','bytes'); self.send_header('Content-Type','video/mp4'); self.end_headers()
                        remain=b-a+1
                        while remain:
                            with lock:
                                allowed=min(remain,65536,budget-count[0])
                                if allowed<=0: break
                                count[0]+=allowed
                            data=sock.recv(allowed)
                            with lock: count[0]-=allowed-len(data)
                            if not data: break
                            self.wfile.write(data); remain-=len(data)
            except (OSError,ftplib.Error): pass
        def log_message(self,*args): pass
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler); server.daemon_threads=True
    worker=threading.Thread(target=server.serve_forever,daemon=True); worker.start()
    rows=[]; ff=ffmpeg_path()
    try:
        for t in times:
            dest=out/f'frame-{t:g}s.jpg'
            # Input-side seeking uses the MP4 index; no persistent video download.
            cmd=[ff,'-hide_banner','-nostdin','-ss',str(t),'-seekable','1','-rw_timeout','10000000','-i',f'http://127.0.0.1:{server.server_port}/video.mp4','-map','0:v:0','-frames:v','1','-vf','scale=960:-2','-q:v','3','-update','1','-y',str(dest)]
            try:
                p=subprocess.run(cmd,capture_output=True,text=True,timeout=30)
                m=re.search(r'creation_time\s*:\s*(\S+)',p.stderr)
                dur=re.search(r'Duration:\s*(\d+:\d+:\d+\.\d+)',p.stderr)
                rows.append(dict(offset_s=t,image=str(dest) if p.returncode==0 and dest.exists() else None,creation_time=m[1] if m else None,duration=dur[1] if dur else None,exit=p.returncode))
            except subprocess.TimeoutExpired: rows.append(dict(offset_s=t,image=None,error='timeout'))
    finally: server.shutdown(); server.server_close()
    return dict(video=entry,samples=rows,transferred_bytes=count[0],transfer_budget_bytes=budget,alignment='MP4 metadata approximate; use overlay frame serial for exact log anchor.')

def correlate(path,frame):
    # Explicitly recognize producer frame IDs. Do not match counts such as
    # "per frame 1619 cached", delayed semaphore traces, or ring serials.
    patterns=(r'ps5 hitch: frame (\d+) took',r'ps4 pacing: last-frame=(\d+)',
              r'ps4 frame cpu: role=guest-render end-frame=(\d+)',
              r'ps4 audio window: present=(\d+)',r'ps4 benchmark display: number=\d+ frame=(\d+)',
              r'ps4 benchmark \d+: started at frame (\d+)',
              r'ps4 dev (?:route|scene|marker|benchmark start|benchmark stop): .*?\bframe=(\d+)')
    rows=[]
    for line in pathlib.Path(path).read_text(encoding='utf-8',errors='replace').splitlines():
        if not line.startswith('['): continue
        for pattern in patterns:
            if m:=re.search(pattern,line):
                n=int(m[1]); rows.append((abs(n-frame),n,line)); break
    return [dict(frame=n,distance_frames=d,line=line[:1000]) for d,n,line in sorted(rows,key=lambda x:x[0])[:10]]

ROUTE=re.compile(r'ps4 dev route: session=(\d+) number=(\d+) frame=(\d+) monotonic-ns=(\d+) x=(-?[\d.]+) y=(-?[\d.]+) z=(-?[\d.]+) vehicle=(true|false) wanted=(\d+) episode=(\d+)')
def routes(lines):
    result={}
    for l in lines:
        if m:=ROUTE.search(l):
            session,number,frame,mono,x,y,z,vehicle,wanted,episode=m.groups()
            result.setdefault(f'{session}:{number}',[]).append(dict(frame=int(frame),monotonic_ns=int(mono),xyz=[float(x),float(y),float(z)],vehicle=vehicle=='true',wanted=int(wanted),episode=int(episode)))
    return result
def compare_route(a,b,threshold=30.0):
    if not a or not b: raise ValueError('Both routes require samples')
    # Bound memory/time. Discrete Fréchet preserves order without assuming equal speeds.
    a=a[::max(1,(len(a)+511)//512)]; b=b[::max(1,(len(b)+511)//512)]
    prev=None
    for i,p in enumerate(a):
        row=[]
        for j,q in enumerate(b):
            d=dist(p['xyz'],q['xyz'])
            if i==0 and j==0: v=d
            elif i==0: v=max(d,row[-1])
            elif j==0: v=max(d,prev[0])
            else: v=max(d,min(prev[j],row[-1],prev[j-1]))
            row.append(v)
        prev=row
    frechet=prev[-1]
    return dict(discrete_frechet_guest_units=frechet,start_distance=dist(a[0]['xyz'],b[0]['xyz']),end_distance=dist(a[-1]['xyz'],b[-1]['xyz']),threshold=threshold,spatially_similar=frechet<=threshold,vehicle_fraction=[sum(p['vehicle'] for p in a)/len(a),sum(p['vehicle'] for p in b)/len(b)],wanted_levels=[sorted({p['wanted'] for p in a}),sorted({p['wanted'] for p in b})],episode=[sorted({p['episode'] for p in a}),sorted({p['episode'] for p in b})],note='Spatial similarity does not imply identical traffic, speed, mission, weather or workload.')
def align(log,anchors):
    if not anchors: raise ValueError('Supply at least one overlay second:frame pair')
    offsets=[]; evidence=[]
    for pair in anchors:
        second,serial=pair.split(':',1); second=float(second); serial=int(serial)
        matches=correlate(log,serial)
        if not matches: continue
        best=matches[0]; t=datetime.fromisoformat(best['line'][1:24])
        offset=t-timedelta(seconds=second)
        offsets.append(offset.timestamp())
        evidence.append(dict(video_second=second,overlay_frame=serial,logged_frame=best['frame'],distance_frames=best['distance_frames'],log_timestamp=t.isoformat()))
    if not offsets: raise ValueError('No anchors found')
    med=median(offsets); origin=datetime.fromtimestamp(med)
    return dict(log_clock_at_video_zero=origin.isoformat(),anchor_evidence=evidence,max_anchor_residual_s=max(abs(t-med) for t in offsets),note='Producer serial alignment; nearby log timestamps approximate frame time. No video timezone assumed.')
def report(session):
    rows=[]
    for p in sorted(session.glob('*.log')):
        lines=p.read_text(encoding='utf-8',errors='replace').splitlines()
        if not any('ps4 benchmark ' in l for l in lines): continue
        info=dm.parse_log(p)
        row=dict(file=p.name,benchmarks=info['benchmarks'],routes=routes(lines),
                 dev_worst=[l for l in lines if 'ps4 dev worst:' in l][-30:],
                 dev_scenes=[l for l in lines if 'ps4 dev scene:' in l][-200:],
                 crash_hints=[l[:1000] for l in lines if re.search(r'uncaught|terminate trace|\[fatal\]|\[critical\]|GPU device lost|allocation failed',l,re.I)][-30:])
        try: row['critical_path']=critical_path.parse(lines)
        except (ValueError,KeyError,ZeroDivisionError) as e: row['critical_path_error']=str(e)
        try: row['sustained']=sustained.audit(lines,target=20.0,minimum_seconds=180)
        except (ValueError,KeyError,ZeroDivisionError) as e: row['sustained_unavailable']=str(e)
        rows.append(row)
    result=dict(generated=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),logs=rows)
    (session/'report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,default=str))
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host',default=dm.DEFAULTS['host']); p.add_argument('--proxy',default=dm.DEFAULTS['proxy']); p.add_argument('--direct',action='store_true')
    sub=p.add_subparsers(dest='cmd',required=True)
    for x in ('status','identity','videos'): sub.add_parser(x)
    q=sub.add_parser('command'); q.add_argument('verb',choices=sorted(VERBS)); q.add_argument('arg',type=int,nargs='?',default=0)
    q=sub.add_parser('crashes'); q.add_argument('--collect',action='store_true')
    q=sub.add_parser('sample'); q.add_argument('--video',default='latest'); q.add_argument('seconds',nargs='+',type=float)
    q=sub.add_parser('correlate'); q.add_argument('log'); q.add_argument('frame',type=int)
    q=sub.add_parser('report'); q.add_argument('session')
    q=sub.add_parser('align'); q.add_argument('log'); q.add_argument('anchors',nargs='+')
    q=sub.add_parser('route-compare'); q.add_argument('reference_log'); q.add_argument('reference_id'); q.add_argument('candidate_log'); q.add_argument('candidate_id'); q.add_argument('--threshold',type=float,default=30.0)
    q=sub.add_parser('sync'); q.add_argument('--session',default='current'); q.add_argument('--watch',type=int)
    a=p.parse_args(); c=dm.Console(dm.DEFAULTS|{'host':a.host,'proxy':None if a.direct else a.proxy},lambda s:print(s,file=__import__('sys').stderr))
    if a.cmd=='status': r=status(c)
    elif a.cmd=='identity': r=identity(c)
    elif a.cmd=='command': r=request(c,a.verb,a.arg)
    elif a.cmd=='videos': r=video_inventory(c)
    elif a.cmd=='crashes': r=crash_inventory(c,dm.ROOT/'crashes'/dm.stamp() if a.collect else None)
    elif a.cmd=='sample':
        videos=video_inventory(c)
        chosen=videos[:1] if a.video=='latest' else [e for e in videos if posixpath.basename(e['path'])==a.video]
        if len(chosen)!=1: raise ValueError('Missing or ambiguous video')
        out=pathlib.Path('/tmp/liberty-video-evidence')/dm.stamp()
        r=sample_video(c,chosen[0],a.seconds,out); (out/'samples.json').write_text(json.dumps(r,indent=2))
    elif a.cmd=='correlate': r=correlate(a.log,a.frame)
    elif a.cmd=='report': r=report(dm.ROOT/'sessions'/dm.safe_name(a.session))
    elif a.cmd=='align': r=align(a.log,a.anchors)
    elif a.cmd=='route-compare':
        if not 0<a.threshold<=1000: raise ValueError('Threshold out of range')
        x=routes(pathlib.Path(a.reference_log).read_text(errors='replace').splitlines()); y=routes(pathlib.Path(a.candidate_log).read_text(errors='replace').splitlines())
        if a.reference_id not in x or a.candidate_id not in y: raise ValueError('Missing route ID; see report.json')
        r=compare_route(x[a.reference_id],y[a.candidate_id],a.threshold)
    else:
        session=dm.ROOT/'sessions'/dm.safe_name(a.session); known={}
        if a.watch is not None and a.watch<60: p.error('--watch >=60 seconds')
        while True:
            try:
                changed=c.collect(session,known)
                result=report(session)
                # Inventory only once per sync cycle; no automatic video downloads.
                (session/'identity.json').write_text(json.dumps(identity(c),indent=2))
                (session/'videos.json').write_text(json.dumps(video_inventory(c),indent=2))
                (session/'crashes.json').write_text(json.dumps(crash_inventory(c,session/'crashes'),indent=2))
                print(json.dumps(dict(session=str(session),changed=len(changed),benchmarks=len(result['logs'])),ensure_ascii=False),flush=True)
            except (OSError,ftplib.Error,RuntimeError,ValueError) as e:
                if a.watch is None: raise
                print('sync error:',e,flush=True)
            if a.watch is None: return
            time.sleep(a.watch)
    print(json.dumps(r,indent=2,ensure_ascii=False,default=str))
if __name__=='__main__':
    try: main()
    except KeyboardInterrupt: raise SystemExit(130)
    except (OSError,ValueError,ftplib.Error,RuntimeError) as e:
        print('ERROR:',e,file=__import__('sys').stderr); raise SystemExit(1)
