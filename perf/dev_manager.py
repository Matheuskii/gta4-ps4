"""Liberty Dev Manager — transport and benchmark parsing (standard library)."""
from __future__ import annotations
import argparse, ftplib, hashlib, io, ipaddress, json, os, posixpath, re, socket, struct, sys, time, uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

ROOT = Path(os.getenv('LIBERTY_STATE', str(Path.home()/'.local/state/liberty-dev-manager')))
# Machine-specific connection settings remain outside the repository.
connection = ROOT/'connection.json'
local = json.loads(connection.read_text()) if connection.is_file() else {}
DEFAULTS = dict(host=os.getenv('LIBERTY_PS4_HOST',local.get('host','')), port=2121, user='anonymous',
                proxy=os.getenv('LIBERTY_PROXY',local.get('proxy','127.0.0.1:32122')),
                repo=str(Path(__file__).resolve().parents[1]), pkg_dir='/data/pkg',
                game_dir='/data/LibertyRecomp', interval=30, absolute_log=True)

def stamp(): return datetime.now().strftime('%Y%m%d-%H%M%S-%f')
def digest(p):
    with Path(p).open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def safe_name(s):
    if not re.fullmatch(r'[A-Za-z0-9_.-]+',s) or s in ('.','..'): raise ValueError('Invalid build name: '+s)
    return s

def remote_path(s):
    if not s.startswith('/') or any(c in s for c in '\r\n\x00') or '..' in s.split('/'): raise ValueError('Invalid remote path: '+s)
    return posixpath.normpath(s)

def safe_filename(s):
    # Windows filenames, including reserved device names.
    s=re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_',s).rstrip(' .') or '_'
    if s.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}: s='_'+s
    return s

def verify_build(folder,required=False):
    folder=Path(folder); pkg=folder/'GTA4.pkg'; cfg=folder/'native.toml'
    if not pkg.is_file() or not cfg.is_file(): raise ValueError('Directory must contain GTA4.pkg and native.toml.')
    with pkg.open('rb') as f:
        if f.read(4)!=b'\x7fCNT': raise ValueError('Invalid PKG header (expected 7f434e54).')
    import tomllib
    tomllib.loads(cfg.read_text(encoding='utf-8-sig'))
    manifest=folder/'SHA256SUMS'
    if not manifest.is_file():
        if required: raise ValueError('Missing SHA256SUMS; refusing unverified deployment.')
        return False
    expected={}
    for line in manifest.read_text(encoding='utf-8').splitlines():
        m=re.fullmatch(r'([a-fA-F0-9]{64})\s+\*?(.+)',line.strip())
        if m: expected[m[2].removeprefix('./')]=m[1].lower()
    for p in (pkg,cfg):
        if expected.get(p.name)!=digest(p): raise ValueError('SHA256 mismatch: '+p.name)
    return True

def prepared_toml(data,game_dir,absolute=True):
    import tomllib
    text=data.decode('utf-8-sig'); before=tomllib.loads(text)
    if not absolute: return data, before.get('log_file','')
    name=posixpath.basename(str(before.get('log_file') or 'Liberty Recompiled.log').replace('\\','/'))
    if not name or name in ('.','..') or any(c in name for c in '\r\n\x00'): raise ValueError('Invalid log name')
    path=remote_path(game_dir)+'/logs/'+name
    line='log_file = '+json.dumps(path,ensure_ascii=False)
    if 'log_file' in before:
        text,n=re.subn(r'(?m)^\s*log_file\s*=.*$',lambda _:line,text,count=1)
        if n!=1: raise ValueError('Cannot safely adjust log_file.')
    else: text=line+'\n'+text
    after=tomllib.loads(text)
    if after != before|{'log_file':path}: raise ValueError('TOML adjustment would modify other keys; aborted.')
    return text.encode('utf-8'),path

class Console:
    def __init__(self,cfg,log=lambda x:None,progress=lambda x,y:None): self.cfg,self.log,self.progress=cfg,log,progress
    @contextmanager
    def connect(self):
        if not self.cfg.get('host'): raise ValueError('Set LIBERTY_PS4_HOST or pass --host before connecting.')
        f=ProxyFTP(self.cfg['proxy'],timeout=30) if self.cfg.get('proxy') else ftplib.FTP(timeout=30)
        try:
            f.connect(self.cfg['host'],int(self.cfg['port'])); f.login(self.cfg.get('user') or 'anonymous',''); f.set_pasv(True); f.voidcmd('TYPE I'); yield f
        finally:
            try: f.quit()
            except Exception: f.close()
    def mkdirs(self,f,path):
        path=remote_path(path)
        for i in range(1,len(path.split('/'))):
            p='/'.join(path.split('/')[:i+1]);
            if not p: continue
            try: f.cwd(p)
            except ftplib.error_perm:
                f.mkd(p); f.cwd(p)
        f.cwd('/')
    def exists(self,f,path):
        try: return f.size(path) is not None
        except ftplib.error_perm:
            # GoldHEN variants may not implement SIZE. Listing must confirm absence.
            directory,base=posixpath.split(path)
            return any(posixpath.basename(n.rstrip('/'))==base for n in f.nlst(directory))
    def read(self,f,path):
        b=io.BytesIO(); f.retrbinary('RETR '+path,b.write); return b.getvalue()
    def upload(self,f,src,dest,total):
        sent=0
        def tick(b):
            nonlocal sent
            sent+=len(b); self.progress(sent,total)
        f.storbinary('STOR '+dest,src,blocksize=128*1024,callback=tick)
        try: actual=f.size(dest)
        except ftplib.error_perm: actual=None
        if actual is not None and actual!=total: raise IOError(f'Incorrect remote size: {actual}/{total}')
        if actual is None: self.log('FTP SIZE unavailable; server confirmed transfer but remote size was not verified.')
    def deploy(self,folder,package=True):
        folder=Path(folder); verified=verify_build(folder, required=True); self.log('SHA256 verified.' if verified else 'Local build without SHA256SUMS; only header and TOML checked.')
        game=remote_path(self.cfg['game_dir']); pkg_dir=remote_path(self.cfg['pkg_dir']); data,path=prepared_toml((folder/'native.toml').read_bytes(),game,self.cfg.get('absolute_log',True))
        # Unique PKG filename prevents overwriting packages that may be in use.
        label=safe_filename(folder.name); pkg_remote=posixpath.join(pkg_dir,'Liberty-'+label+'-'+stamp()+'.pkg')
        config=game+'/native.toml'; token=uuid.uuid4().hex[:12]; temp=config+'.'+token+'.part'; backup=config+'.'+token+'.bak'
        local=ROOT/'backups'/stamp(); local.mkdir(parents=True,exist_ok=True)
        with self.connect() as f:
            self.mkdirs(f,game+'/logs')
            if package:
                self.mkdirs(f,pkg_dir); partial=pkg_remote+'.part'; self.log('Uploading PKG: '+pkg_remote)
                try:
                    with (folder/'GTA4.pkg').open('rb') as src: self.upload(f,src,partial,(folder/'GTA4.pkg').stat().st_size)
                    f.rename(partial,pkg_remote)
                except Exception:
                    try: f.delete(partial)
                    except Exception: pass
                    raise
            old=None
            if self.exists(f,config):
                old=self.read(f,config); (local/'native.toml').write_bytes(old); self.log('Previous TOML saved to '+str(local))
            (local/'native.sent.toml').write_bytes(data)
            moved=False
            try:
                self.upload(f,io.BytesIO(data),temp,len(data))
                if self.read(f,temp)!=data: raise IOError('Remote TOML verification failed.')
                if old is not None: f.rename(config,backup); moved=True
                f.rename(temp,config)
            except Exception:
                if moved:
                    try: f.rename(backup,config)
                    except Exception as exc: self.log('WARNING: manually restore TOML from '+backup+'; '+str(exc))
                try: f.delete(temp)
                except Exception: pass
                if package: self.log('PKG uploaded but TOML update failed. Do not install until corrected.')
                raise
        self.log('TOML verified. Log path: '+str(path))
        return pkg_remote if package else None
    def restore_config(self,data):
        import tomllib
        tomllib.loads(data.decode('utf-8-sig'))
        game=remote_path(self.cfg['game_dir']); config=game+'/native.toml'; token=uuid.uuid4().hex[:12]; temp=config+'.'+token+'.part'; backup=config+'.'+token+'.bak'
        local=ROOT/'backups'/stamp(); local.mkdir(parents=True,exist_ok=True)
        with self.connect() as f:
            self.mkdirs(f,game+'/logs'); old=self.read(f,config) if self.exists(f,config) else None
            if old is not None: (local/'native.toml').write_bytes(old)
            (local/'native.sent.toml').write_bytes(data); moved=False
            try:
                self.upload(f,io.BytesIO(data),temp,len(data))
                if self.read(f,temp)!=data: raise IOError('Remote TOML verification failed.')
                if old is not None: f.rename(config,backup); moved=True
                f.rename(temp,config)
            except Exception:
                if moved:
                    try: f.rename(backup,config)
                    except Exception as exc: self.log('Manually restore '+backup+': '+str(exc))
                try: f.delete(temp)
                except Exception: pass
                raise
    def log_files(self,f):
        game=remote_path(self.cfg['game_dir']); files=[]
        for directory in (game+'/logs',game,'/data/LBTY00001','/data/Liberty Recompiled/logs'):
            try: entries=f.nlst(directory)
            except ftplib.error_perm as exc:
                self.log('Cannot list '+directory+': '+str(exc)); continue
            for name in entries:
                base=posixpath.basename(name.rstrip('/'))
                if not re.search(r'\.log(?:[._-]\d+)?$|\.\d+\.log$|\.log\.\d+\.gz$',base,re.I): continue
                p=directory+'/'+base
                if p not in files: files.append(p)
        return files
    def collect(self,session,known):
        session=Path(session); session.mkdir(parents=True,exist_ok=True); changed=[]
        with self.connect() as f:
            for p in self.log_files(f):
                try: size=f.size(p)
                except ftplib.error_perm: size=None
                try: modified=f.sendcmd('MDTM '+p).removeprefix('213 ')
                except ftplib.error_perm: modified=None
                sig=(size,modified)
                # Never rely on size alone for rotating logs.
                if modified is not None and size is not None and known.get(p)==sig: continue
                directory=posixpath.dirname(p); tag={'/data/LBTY00001':'title','/data/Liberty Recompiled/logs':'legacy'}.get(directory,'logs' if directory.endswith('/logs') else 'root'); target=session/(tag+'--'+safe_filename(posixpath.basename(p)))
                tmp=target.with_suffix(target.suffix+'.part')
                try:
                    limit=32*1024*1024
                    if size is not None and size>limit:
                        self.log('Skipping log above 32 MiB: '+p); continue
                    received=0
                    def bounded_write(chunk):
                        nonlocal received
                        received+=len(chunk)
                        if received>limit: raise IOError('Log exceeds 32 MiB limit')
                        file.write(chunk)
                    with tmp.open('wb') as file: f.retrbinary('RETR '+p,bounded_write,blocksize=128*1024)
                    if target.exists() and digest(target)==digest(tmp): tmp.unlink(); known[p]=sig; continue
                    if target.exists():
                        # A replaced/rotated file must not destroy the prior session contents.
                        with target.open('rb') as a,tmp.open('rb') as b:
                            same_prefix=True
                            while True:
                                block=a.read(131072)
                                if not block: break
                                if block!=b.read(len(block)): same_prefix=False; break
                        if not same_prefix: target.rename(target.with_name('archived-'+stamp()+'--'+target.name))
                    tmp.replace(target); known[p]=sig; changed.append(target)
                except (OSError,ftplib.Error) as exc:
                    tmp.unlink(missing_ok=True); raise RuntimeError('Collection failed for '+p+': '+str(exc)) from exc
        return changed

BENCH=re.compile(r'ps4 benchmark (\d+)( \(so far\))?(?: \(variant [AB]\))?: (\d+) s, (?:(\d+) frames, )?([\d.]+) FPS average, worst second (\d+) FPS; hitches (\d+) over 100 ms(?: \([^)]*\))?, (\d+) over 300 ms, longest (\d+) ms; audio (?:(\d+) gaps, )?([\d.]+) s of silence')
START=re.compile(r'ps4 benchmark (\d+): started at frame (\d+)')
BUILD=re.compile(r'ps4 build: (\S+)')
DISPLAY=re.compile(r'ps4 benchmark display: number=(\d+) frame=(\d+).*?display-fps=([\d.]+).*?method=(\S+)')

def parse_log(path):
    import gzip
    path=Path(path); opener=gzip.open if path.suffix=='.gz' else open
    build='unknown'; results=[]; active={}; displays={}; latest_time=''; start={}
    with opener(path,'rt',encoding='utf-8',errors='replace') as f:
        for line in f:
            ts=line[1:24] if re.match(r'^\[\d{4}-',line) else ''
            if ts: latest_time=ts
            if m:=BUILD.search(line): build=m[1]; active={}; displays={}; start={}
            if m:=START.search(line): active.pop(m[1],None); displays.pop(m[1],None); start[m[1]]=int(m[2])
            if m:=DISPLAY.search(line): displays[m[1]]=(int(m[2]),float(m[3]),m[4])
            if m:=BENCH.search(line):
                num,partial,seconds,frames,fps,worst,h100,h300,longest,gaps,silence=m.groups(); secs=int(seconds); d=displays.get(num)
                if frames is None and d and num in start: frames=max(0,d[0]-start[num])
                row=dict(build=build,number=int(num),partial=bool(partial),seconds=secs,frames=int(frames) if frames is not None else None,fps=float(fps),worst=int(worst),h100=int(h100),h300=int(h300),longest=int(longest),gaps=int(gaps) if gaps is not None else None,silence=float(silence),silence_pct=float(silence)*100/secs if secs else None,display_fps=d[1] if d else None,method=d[2] if d else 'unknown',timestamp=ts,file=str(path))
                if num in active: results[active[num]]=row
                else: active[num]=len(results); results.append(row)
    return dict(file=str(path),build=build,last_timestamp=latest_time,benchmarks=results)

# SSH reverse dynamic forwarding: all control and passive data sockets use SOCKS5.
def recv_exact(sock,n):
    data=bytearray()
    while len(data)<n:
        b=sock.recv(n-len(data))
        if not b: raise ConnectionError('SOCKS closed connection')
        data.extend(b)
    return bytes(data)

def socks_connect(proxy,host,port,timeout=30):
    address,sep,proxy_port=proxy.rpartition(':')
    if not sep or address not in ('127.0.0.1','localhost'):
        raise ValueError('SOCKS must be local (127.0.0.1:32122)')
    target=ipaddress.IPv4Address(host)
    if not target.is_private or not 1<=int(port)<=65535:
        raise ValueError('FTP destination must be a private IPv4 address and valid port')
    s=socket.create_connection((address,int(proxy_port)),timeout)
    try:
        s.sendall(b'\x05\x01\x00')
        if recv_exact(s,2)!=b'\x05\x00': raise ConnectionError('SOCKS rejected connection')
        s.sendall(b'\x05\x01\x00\x01'+target.packed+struct.pack('!H',port))
        ver,status,reserved,kind=recv_exact(s,4)
        if ver!=5 or status!=0 or reserved!=0: raise ConnectionError(f'SOCKS failed (status {status})')
        if kind==1: recv_exact(s,4)
        elif kind==4: recv_exact(s,16)
        elif kind==3: recv_exact(s,recv_exact(s,1)[0])
        else: raise ConnectionError('Invalid SOCKS response')
        recv_exact(s,2); return s
    except BaseException:
        s.close(); raise

class ProxyFTP(ftplib.FTP):
    def __init__(self,proxy,**kw):
        self.proxy=proxy; super().__init__(**kw)
    def connect(self,host='',port=0,timeout=None,source_address=None):
        self.host=host or self.host; self.port=port or self.port
        if timeout is not None: self.timeout=timeout
        self.sock=socks_connect(self.proxy,self.host,self.port,self.timeout)
        self.af=socket.AF_INET
        self.file=self.sock.makefile('r',encoding=self.encoding)
        self.welcome=self.getresp(); return self.welcome
    def ntransfercmd(self,cmd,rest=None):
        if not self.passiveserver: raise ValueError('Only passive FTP is supported through the tunnel')
        # Ignore PASV IP: only the explicitly configured PS4 is trusted.
        _,port=ftplib.parse227(self.sendcmd('PASV'))
        conn=socks_connect(self.proxy,self.host,port,self.timeout)
        try:
            if rest is not None: self.sendcmd('REST '+str(rest))
            resp=self.sendcmd(cmd)
            if resp.startswith('2'): resp=self.getresp()
            if not resp.startswith('1'): raise ftplib.error_reply(resp)
            size=ftplib.parse150(resp) if resp.startswith('150') else None
            return conn,size
        except BaseException:
            conn.close(); raise

def builds(repo):
    return sorted((p for p in (repo/'out').iterdir() if p.is_dir() and (p/'GTA4.pkg').is_file() and (p/'native.toml').is_file()),key=lambda p:(p/'GTA4.pkg').stat().st_mtime,reverse=True)

def select(repo,name):
    names=builds(repo)
    if name=='latest':
        if not names: raise ValueError('No builds found')
        return names[0]
    safe_name(name)
    found=[p for p in names if p.name==name or p.name.startswith('slim-'+name+'-')]
    if len(found)!=1: raise ValueError('Missing or ambiguous build: '+name+'; use list')
    return found[0]

def progress(sent,total):
    if sent==total or sent%(8*1024*1024)==0:
        print(f'Uploaded: {sent/1048576:.1f}/{total/1048576:.1f} MiB',flush=True)

def main():
    p=argparse.ArgumentParser(description='Liberty Dev Manager CLI — no dependencies, uses existing builds')
    p.add_argument('--repo',default=os.getenv('LIBERTY_REPO',DEFAULTS['repo']))
    p.add_argument('--host',default=DEFAULTS['host']); p.add_argument('--port',type=int,default=2121)
    p.add_argument('--proxy',default=os.getenv('LIBERTY_PROXY',DEFAULTS['proxy']))
    p.add_argument('--direct',action='store_true',help='Only on a private network that can reach the PS4')
    p.add_argument('--pkg-dir',default=DEFAULTS['pkg_dir']); p.add_argument('--game-dir',default=DEFAULTS['game_dir'])
    sub=p.add_subparsers(dest='cmd',required=True)
    sub.add_parser('list'); sub.add_parser('check'); sub.add_parser('backups')
    for name in ('deploy','config'):
        q=sub.add_parser(name); q.add_argument('build')
    q=sub.add_parser('restore'); q.add_argument('backup')
    q=sub.add_parser('logs'); q.add_argument('--session',default='current'); q.add_argument('--watch',type=int,metavar='SECONDS')
    q=sub.add_parser('analyze'); q.add_argument('paths',nargs='*'); q.add_argument('--json',action='store_true')
    args=p.parse_args(); repo=Path(args.repo)
    cfg=DEFAULTS|dict(host=args.host,port=args.port,proxy=None if args.direct else args.proxy,pkg_dir=args.pkg_dir,game_dir=args.game_dir)
    c=Console(cfg,print,progress)
    if args.cmd=='list':
        for b in builds(repo): print(b.name, f'{(b/"GTA4.pkg").stat().st_size/1048576:.1f} MiB', 'SHA256 present' if (b/'SHA256SUMS').is_file() else 'NO SHA256')
    elif args.cmd=='check':
        with c.connect() as f:
            print('FTP control OK:',f.getwelcome()); print('Game directory:',cfg['game_dir']); print('FTP data OK:',len(f.nlst(cfg['game_dir'])),'entries')
    elif args.cmd in ('deploy','config'):
        folder=select(repo,args.build); print('Build:',folder)
        result=c.deploy(folder,package=args.cmd=='deploy')
        if result: print('Close game and install using Package Installer:',result)
    elif args.cmd=='backups':
        for b in sorted((ROOT/'backups').glob('*/native.toml')): print(b.parent.name)
    elif args.cmd=='restore':
        c.restore_config((ROOT/'backups'/safe_name(args.backup)/'native.toml').read_bytes()); print('Configuration restored (executable unchanged)')
    elif args.cmd=='logs':
        session=ROOT/'sessions'/safe_name(args.session); known={}
        if args.watch is not None and args.watch<30: p.error('--watch must be >=30 seconds')
        while True:
            changed=c.collect(session,known); print(f'{len(changed)} new/updated logs in {session}',flush=True)
            if args.watch is None: break
            time.sleep(args.watch)
    else:
        paths=[Path(s) for s in args.paths] or [ROOT/'sessions']; files=[]
        for x in paths: files.extend(y for y in x.rglob('*') if y.is_file() and re.search(r'\.log(?:[._-]\d+)?$|\.\d+\.log$|\.log\.\d+\.gz$',y.name,re.I)) if x.is_dir() else files.append(x)
        rows=[]
        for f in sorted(set(files)): rows.extend(parse_log(f)['benchmarks'])
        if args.json: print(json.dumps(rows,ensure_ascii=False,indent=2))
        else:
            for r in rows:
                silence = f'{r["silence_pct"]:.1f}%' if r['silence_pct'] is not None else 'n/d'
                print(f'{Path(r["file"]).name}: {r["build"]} | {r["seconds"]} s | producer FPS {r["fps"]:.2f} | display {r["display_fps"]} | silence {silence} | hitches>100ms {r["h100"]} | {"partial" if r["partial"] else "final"}')
            if not rows: print('No benchmarks found. Use L3+R3 in game to record.')
    return 0

if __name__=='__main__':
    try: sys.exit(main())
    except KeyboardInterrupt: sys.exit(130)
    except (OSError,ValueError,RuntimeError,ftplib.Error) as exc:
        print('ERROR:',exc,file=sys.stderr); sys.exit(1)
