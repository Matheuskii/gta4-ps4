import unittest, tempfile, pathlib, io, ftplib, hashlib
from contextlib import contextmanager
from unittest.mock import patch
import dev_manager as core
class FakeFTP:
    def __init__(self): self.files={'/data/LibertyRecomp/native.toml':b'log_file = "old.log"\n'}; self.dirs={'/','/data','/data/LibertyRecomp'}; self.fail_target=None; self.clock=0
    def cwd(self,p):
        if p not in self.dirs: raise ftplib.error_perm('550 absent')
    def mkd(self,p): self.dirs.add(p)
    def size(self,p):
        if p not in self.files: raise ftplib.error_perm('550 absent')
        return len(self.files[p])
    def nlst(self,p):
        if p not in self.dirs: raise ftplib.error_perm('550 absent')
        return [x for x in self.files if x.rsplit('/',1)[0]==p]
    def storbinary(self,cmd,src,blocksize=8192,callback=None):
        p=cmd[5:]; data=src.read(); self.files[p]=data
        if callback: callback(data)
    def retrbinary(self,cmd,callback,blocksize=8192): callback(self.files[cmd[5:]])
    def rename(self,a,b):
        if b==self.fail_target and a.endswith('.part'): raise ftplib.error_perm('550 simulated rename failure')
        self.files[b]=self.files.pop(a)
    def delete(self,p): self.files.pop(p,None)
    def sendcmd(self,c): return '213 '+str(self.clock)
class Test(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=pathlib.Path(self.tmp.name); self.folder=self.root/'build'; self.folder.mkdir(); (self.folder/'GTA4.pkg').write_bytes(b'\x7fCNT'+b'payload'); (self.folder/'native.toml').write_bytes(b'log_file = "new.log"\nquality = 1\n'); self.manifest(); self.fake=FakeFTP(); self.c=core.Console(core.DEFAULTS)
        @contextmanager
        def connect(): yield self.fake
        self.c.connect=connect
        self.patch=patch.object(core,'ROOT',self.root); self.patch.start()
    def tearDown(self): self.patch.stop(); self.tmp.cleanup()
    def manifest(self): (self.folder/'SHA256SUMS').write_text(''.join(core.digest(self.folder/n)+'  '+n+'\n' for n in ('GTA4.pkg','native.toml')))
    def test_hash(self):
        self.assertTrue(core.verify_build(self.folder,True)); (self.folder/'GTA4.pkg').write_bytes(b'\x7fCNTBAD'); self.assertRaises(ValueError,core.verify_build,self.folder,True)
    def test_toml(self):
        data,path=core.prepared_toml(b'log_file = "new.log"\nquality=1\n', '/data/LibertyRecomp'); self.assertIn(b'quality=1',data); self.assertEqual(path,'/data/LibertyRecomp/logs/new.log')
    def test_deploy(self):
        p=self.c.deploy(self.folder); self.assertTrue(p.startswith('/data/pkg/')); self.assertEqual(self.fake.files[p],(self.folder/'GTA4.pkg').read_bytes()); self.assertIn(b'/logs/new.log',self.fake.files['/data/LibertyRecomp/native.toml']); self.assertTrue(any(k.endswith('.bak') for k in self.fake.files)); self.assertTrue(list((self.root/'backups').glob('*/native.toml')))
    def test_failure_restore(self):
        self.fake.fail_target='/data/LibertyRecomp/native.toml'; self.assertRaises(ftplib.error_perm,self.c.deploy,self.folder,False); self.assertEqual(self.fake.files[self.fake.fail_target],b'log_file = "old.log"\n')
    def test_restore(self):
        self.c.restore_config(b'log_file = "restore.log"\n'); self.assertEqual(self.fake.files['/data/LibertyRecomp/native.toml'],b'log_file = "restore.log"\n')
    def test_logs_rotation(self):
        d='/data/LibertyRecomp/logs'; self.fake.dirs.add(d); p=d+'/x.log'; self.fake.files[p]=b'first'; s=self.root/'session'; known={}; self.assertEqual(len(self.c.collect(s,known)),1); self.assertEqual(len(self.c.collect(s,known)),0); self.fake.clock+=1; self.fake.files[p]=b'next!'; self.c.collect(s,known); self.assertEqual((s/'logs--x.log').read_bytes(),b'next!'); self.assertEqual(next(s.glob('archived-*')).read_bytes(),b'first')
    def test_parse(self):
        p=self.root/'x.log'; p.write_text('ps4 build: v3.34 config=x\nps4 benchmark 1: started at frame 10; variant -\nps4 benchmark display: number=1 frame=110 display-frames=200 display-fps=30.00 history-lost=0 method=producer-ring\nps4 benchmark 1 (so far): 10 s, 10.0 FPS average, worst second 8 FPS; hitches 2 over 100 ms, 0 over 300 ms, longest 120 ms; audio 1.0 s of silence\nps4 benchmark 1: 20 s, 220 frames, 11.0 FPS average, worst second 8 FPS; hitches 3 over 100 ms (9 per minute), 0 over 300 ms, longest 120 ms; audio 10 gaps, 2.0 s of silence\n'); rows=core.parse_log(p)['benchmarks']; self.assertEqual(len(rows),1); self.assertEqual(rows[0]['fps'],11); self.assertEqual(rows[0]['display_fps'],30); self.assertFalse(rows[0]['partial']); self.assertEqual(rows[0]['silence_pct'],10)
    def test_path(self): self.assertRaises(ValueError,core.remote_path,'/data/../etc'); self.assertRaises(ValueError,core.safe_name,'../../oops')
if __name__=='__main__': unittest.main()

class TunnelTest(unittest.TestCase):
    def test_socks_wire(self):
        import socket, threading, struct
        a,b=socket.socketpair(); observed=[]
        def server():
            with b:
                observed.append(core.recv_exact(b,3)); b.sendall(b'\x05'); b.sendall(b'\x00')
                observed.append(core.recv_exact(b,10)); b.sendall(b'\x05\x00\x00\x01'+b'\0'*6)
        t=threading.Thread(target=server); t.start()
        with patch.object(core.socket,'create_connection',return_value=a):
            with core.socks_connect('127.0.0.1:32121','192.168.0.42',2121): pass
        t.join(); self.assertEqual(observed,[b'\x05\x01\x00',b'\x05\x01\x00\x01\xc0\xa8\x00\x2a'+struct.pack('!H',2121)])
    def test_passive_destination(self):
        f=core.ProxyFTP('127.0.0.1:32121',timeout=30); f.host='192.168.0.42'; f.passiveserver=True
        with patch.object(f,'sendcmd',side_effect=['227 Entering Passive Mode (8,8,8,8,195,80)','150 Opening data connection (42 bytes)']),patch.object(core,'socks_connect') as dial:
            conn,n=f.ntransfercmd('RETR /data/LibertyRecomp/native.toml')
            dial.assert_called_once_with('127.0.0.1:32121','192.168.0.42',50000,30); self.assertEqual(n,42)
    def test_public_proxy_rejected(self):
        self.assertRaises(ValueError,core.socks_connect,'8.8.8.8:32121','192.168.0.42',2121)
    def test_public_target_rejected(self):
        self.assertRaises(ValueError,core.socks_connect,'127.0.0.1:32121','8.8.8.8',2121)
