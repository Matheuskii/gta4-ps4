import json
import tempfile
from pathlib import Path
import unittest
from types import SimpleNamespace
from contextlib import redirect_stdout
from io import StringIO

import ps4
import symbols


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'capture.log'

    def analyze(self, rows):
        self.path.write_text(''.join(
            f'[2026-12-05 10:00:{s:02d}.000] [warning] [core] [t1] {row}\n'
            for s,row in [(0,'ps4 build: slim-v3.8'),*rows]))
        return ps4.parse(self.path, 0, None)

    def test_pacing_and_legacy_are_independent(self):
        data=self.analyze([
            (1,'ps4 frame times: samples=256 median=50000us p95=78000us over100ms=7'),
            (1,'ps4 memory: frame=300'), (11,'ps4 memory: frame=600'),
            (8,'ps4 pacing: last-frame=512 n=256 p50_us=45500 p95_us=90000 over_50ms=45 over_100ms=9'),
            (8,'ps4 frame cpu: role=recorder end-frame=512 ordinary-count=250 wall-sum-us=10000000 '
               'cpu-sum-us=5000000 over100-count=6 over100-wall-sum-us=900000 over100-cpu-sum-us=150000'),
            (10,'ps4 semaphore release: handle=F8000030 guest-thread=F8000024 producer-site=82841234 '
                'last-present=511 producer-cpu-since-wait-us=777'),
            (10,'ps4 capture detail: format=18 last-present=511 convert-cpu-us=-1'),
        ])
        self.assertEqual(data['fps'],30)
        self.assertEqual(data['frame_windows']['pacing']['over50'],45)
        self.assertIsNone(data['frame_windows']['legacy']['over50'])
        self.assertEqual(data['frame_cpu']['recorder']['cpu-sum-us'],5000000)
        self.assertEqual(data['producer_events'][0]['producer-cpu-since-wait-us'],'777')
        self.assertEqual(data['slow_captures'][0]['format'],'18')

    def test_missing_and_reset(self):
        r=self.analyze([(1,'ps4 memory: frame=300')])
        self.assertIsNone(r['fps'])
        self.assertIsNone(r['frame_windows']['pacing'])
        with self.assertRaises(ValueError):
            self.analyze([(1,'ps4 memory: frame=300'),(10,'ps4 memory: frame=300')])
        with self.assertRaises(ValueError):
            self.analyze([(1,'ps4 build: slim-v3.8')])

    def test_pacing_rate_without_clock_span(self):
        base = 'ps4 pacing: last-frame={} n=256 fps={} p50_us=40000 p95_us=120000 over_50ms=23 over_100ms=5'
        r = self.analyze([(1,base.format(256,30)), (2,base.format(512,10))])
        self.assertIsNone(r['fps'])
        self.assertAlmostEqual(r['pacing_fps'],15)
        self.assertEqual(r['frame_windows']['pacing']['samples'],512)
        with self.assertRaises(ValueError):
            self.analyze([(1,base.format(256,30)), (2,base.format(256,30))])
        with self.assertRaises(ValueError):
            self.analyze([(1,base.format(256,30).replace('n=256','n=128'))])

    def test_audio_window_range_and_silence(self):
        template = ('ps4 audio window: present={} gaps={} silent-blocks={} longest-gap-blocks={} '
                    'recovery-holds=0 queue-peak=1 submitted=200 mixer-max-us={}')
        self.analyze([(1,template.format(150,30,51,7,90000)), (2,'ps4 memory: frame=300'),
                      (3,template.format(301,0,0,0,32000)), (4,template.format(520,2,15,8,21000))])
        self.assertEqual(ps4.parse(self.path,300,520)['audio'],
                         dict(windows=2,gaps=2,silent_blocks=15,longest_gap_blocks=8,max_mixer_us=32000))
        self.assertNotIn('audio',ps4.parse(self.path,300,300))

    def test_hitch_and_recorder_use_frame_ids(self):
        def recorder(frame, cost):
            return (f'ps4 recorder stall: frame={frame} wall-us=150000 cpu-us={cost} pacer-us=10000 '
                    'busy-us=140000 fence-counter-us=60000 image-counter-us=8000 skipped=2')
        h = ("ps5 hitch: frame 800 took 200 ms (the game waited 12 ms of it for the renderer, "
             "120 ms on its own other threads); recorder's last frame 140.0 ms of work; "
             "longest guest kernel wait 115.0 ms caller=82A1A488 first=Semaphore/F8000030 objects=1 "
             "guest-cpu-us=-1 recorder-frame=797 prev3-us=40000,45000,64000")
        r = self.analyze([(1,recorder(797,42000)),(2,h),(3,recorder(800,30000)),
                          (4,'ps4 capture detail: last-present=799 format=18 wall-us=170000 convert-cpu-us=-1'),
                          (4,'ps4 capture detail: last-present=700 format=29 wall-us=180000'),
                          (5,'ps4 semaphore release: last-present=799 handle=F8000030 producer-site=82841234')])
        self.assertEqual(r['recorder_stalls']['797']['skipped'],2)
        buf = StringIO()
        with redirect_stdout(buf):
            ps4.diagnose(SimpleNamespace(input=self.path, first=0, last=None, top=1))
        report = buf.getvalue()
        for item in ('Último concluído #797','Gravação do próprio quadro #800','CPU 42.00 ms',
                     '40.00 ms / 45.00 ms / 64.00 ms','CPU da thread de renderização do jogo: n/d',
                     'formato 18','82841234','1 ocorrências publicadas'):
            self.assertIn(item,report)
        self.assertNotIn('formato 29',report)

    def test_audio_context_only_between_neighbouring_reports(self):
        audio = ('ps4 audio window: present=8 gaps=3 silent-blocks=14 longest-gap-blocks=7 '
                 'recovery-holds=0 queue-peak=1 submitted=150 mixer-max-us=42000')
        hitch = 'ps5 hitch: frame {} took 170 ms'
        r = self.analyze([(1,hitch.format(700)), (2,audio),(9,hitch.format(800)),(12,audio),
                          (19,hitch.format(900)),(35,audio),(38,hitch.format(1000))])
        first, matched, gap, last = r['sampled_hitches']
        self.assertEqual(matched['audio_context']['silent_blocks'],14)
        self.assertEqual(matched['audio_context']['seconds'],10)
        for event in (first,gap,last):
            self.assertNotIn('audio_context',event)

    def test_truncated_session_with_recorder_only(self):
        r = self.analyze([(1,'ps4 recorder stall: frame=48 wall-us=505000 cpu-us=-1 pacer-us=0 '
                             'busy-us=505000 fence-counter-us=10000 image-counter-us=0 skipped=0')])
        self.assertIsNone(r['fps'])
        self.assertEqual(r['sampled_hitches'],[])
        self.assertEqual(r['recorder_stalls']['48']['cpu_us'],-1)

    def test_reference_sessions(self):
        for build, name, slow, fps in [('slim-v3.6','log015-rua',135,17.94),
                                       ('slim-v3.7','log016-rua',234,18.00)]:
            result = json.loads((ps4.ROOT/'results'/build/(name + '.json')).read_text())
            self.assertEqual(result['frame_windows']['legacy']['samples'],4864)
            self.assertEqual(result['frame_windows']['legacy']['over100'],slow)
            self.assertIsNone(result['frame_windows']['legacy']['over50'])
            span = result['span']
            self.assertAlmostEqual((span['last']-span['first'])/span['seconds'],result['fps'])
            self.assertEqual(round(result['fps'],2),fps)

    def test_no_overwrite(self):
        with redirect_stdout(StringIO()):
            ps4.write_new(self.path,b'one')
            ps4.write_new(self.path,b'one')
            with self.assertRaises(ValueError):
                ps4.write_new(self.path,b'two')
        self.assertEqual(self.path.read_bytes(),b'one')

    def test_profile(self):
        startup={'draw-distance':'0.450000','shadow-min-indices':'300','dynamic-lod':'true'}
        profile={'gta4_draw_distance_scale':0.45,'gta4_native_shadow_min_indices':300,
                 'gta4_dynamic_draw_distance':True}
        self.assertEqual(ps4.startup_mismatches(startup,profile),[])
        profile['gta4_native_shadow_min_indices']=0
        self.assertEqual(len(ps4.startup_mismatches(startup,profile)),1)

    def test_partial_bucket_and_parent(self):
        rows=['ps5 prof: tid 1 render: 20 samples, 9 in game code part 1: 10000000:4 10000040:5',
              'ps5 prof: tid 1 render: 20 samples, 9 in game code, by block/parent part 1: 10000000/10000040:4',
              'ps5 prof: tid 1 render: 20 samples, 3 in libraries, by caller part 1: 10000000:3']
        groups=symbols.rank(rows,([100,180],{100:(180,'func'),180:(260,'other')},100))
        self.assertEqual(groups[('1','render','in game code')],{'func':4,'[bloco sem atribuição única]':5})
        self.assertEqual(groups[('1','render','in libraries, by caller')],{'func':3})

if __name__=='__main__':
    unittest.main()
