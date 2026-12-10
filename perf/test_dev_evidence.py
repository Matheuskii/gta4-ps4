import tempfile, unittest, pathlib, ftplib
from unittest.mock import patch
from test_dev_manager import FakeFTP
from contextlib import contextmanager
import dev_manager as dm
import dev_evidence as e

class EvidenceTests(unittest.TestCase):
    def test_status(self):
        s=e.status_parse(b'10 20 1 1 2 180 123456 slim-v3.35-dev-automation\n')
        self.assertEqual(s['scene'],'gameplay-candidate')
        self.assertEqual(s['ack'],20)
        self.assertRaises(ValueError,e.status_parse,b'0 20 1 1 2 180 123456 slim-v3.35-dev-automation\n')
    def test_allowlist(self):
        self.assertRaises(ValueError,e.request,None,'shell')
        self.assertRaises(ValueError,e.request,None,'profile',61)
        self.assertRaises(ValueError,e.request,None,'profile',10)
    def test_request(self):
        f=FakeFTP(); base='/data/LibertyRecomp'; f.files[base+'/dev-status.txt']=b'10 20 0 1 2 180 123456 slim-v3.35-dev-automation\n'
        c=dm.Console(dm.DEFAULTS)
        @contextmanager
        def connect(): yield f
        c.connect=connect
        rename=f.rename
        def apply(a,b):
            rename(a,b)
            if b==base+'/dev-command.txt':
                ident=f.files[b].decode().split()[1]
                f.files[base+'/dev-status.txt']=f'10 {ident} 1 1 2 180 123456 slim-v3.35-dev-automation\n'.encode()
        f.rename=apply
        with patch.object(e.time,'sleep',return_value=None):
            got=e.request(c,'start')
            self.assertTrue(got['running'])
            self.assertGreater(got['ack'],20)
            got=e.request(c,'mark')
            self.assertTrue(got['running'])
    def test_routes(self):
        line='ps4 dev route: session=12 number=1 frame=10 monotonic-ns=100 x=1.00 y=-2.00 z=3.00 vehicle=true wanted=0 episode=2'
        rows=e.routes([line])['12:1']; self.assertEqual(rows[0]['xyz'],[1,-2,3])
        self.assertTrue(e.compare_route(rows,rows)['spatially_similar'])
        moved=[dict(rows[0],xyz=[100,100,100])]
        self.assertFalse(e.compare_route(rows,moved)['spatially_similar'])
    def test_correlate_rejects_false_frame(self):
        with tempfile.TemporaryDirectory() as t:
            p=pathlib.Path(t)/'x.log'
            p.write_text('[2026-12-09 23:24:00.000] ps5 hitch: frame 1573 took 150 ms\n[2026-12-09 23:42:22.919] ps4 textures: per frame 1602 cached + 96 looked up\n')
            self.assertEqual(e.correlate(p,1602)[0]['frame'],1573)
    def test_legacy_report(self):
        with tempfile.TemporaryDirectory() as t:
            p=pathlib.Path(t)/'x.log'; p.write_text('ps4 build: slim-v3.15-unified\nps4 benchmark 1: started at frame 10;\nps4 benchmark 1: 10 s, 10.0 FPS average, worst second 8 FPS; hitches 2 over 100 ms, 0 over 300 ms, longest 120 ms; audio 1.0 s of silence\n')
            r=e.report(pathlib.Path(t))
            self.assertEqual(r['logs'][0]['benchmarks'][0]['fps'],10.0)
            self.assertTrue((pathlib.Path(t)/'report.json').is_file())
    def test_discovery_old_log_dirs(self):
        c=dm.Console(dm.DEFAULTS); f=FakeFTP()
        f.dirs.add('/data/LBTY00001'); f.dirs.add('/data/Liberty Recompiled/logs')
        f.files['/data/LBTY00001/teste.log']=b'foo'; f.files['/data/Liberty Recompiled/logs/Liberty Recompiled_001.log']=b'bar'
        paths=c.log_files(f)
        self.assertIn('/data/LBTY00001/teste.log',paths)
        self.assertIn('/data/Liberty Recompiled/logs/Liberty Recompiled_001.log',paths)

if __name__=='__main__': unittest.main()
