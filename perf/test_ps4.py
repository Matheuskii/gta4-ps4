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

    def test_v322_counters(self):
        r=self.analyze([
            (1,'ps4 permanent constants: serial=300 hits=20 admits=3 bytes=256 saved=4096'),
            (2,'ps4 parallel signatures: serial=300 frames=20 draws=4096 us=50000'),
            (3,'ps4 mdi: frame=300 candidates=100 batches=4 saved=8'),
            (4,'ps4 pacing: last-frame=512 n=256 fps=15 p50_us=60000 p95_us=100000 over_50ms=100 over_100ms=5')])
        self.assertEqual(r['permanent_constants'][0]['saved'],4096)
        self.assertEqual(r['parallel_signatures'][0]['draws'],4096)
        self.assertEqual(r['mdi'][0]['saved'],8)

    def test_vertex_binding_runs(self):
        r=self.analyze([(1,'ps4 vertex bindings: frame=300 requested=4000 changed=2000 calls=1100'),
                        (3,'ps4 pacing: last-frame=512 n=256 fps=15 p50_us=60000 p95_us=100000 over_50ms=100 over_100ms=5')])
        self.assertEqual(r['vertex_bindings'][0]['calls'],1100)
        self.assertEqual(r['vertex_bindings'][0]['changed'],2000)

    def test_throughput_counters(self):
        r=self.analyze([(1,'ps4 worker streams: serial=300 hits=900 misses=100'),
                        (2,'ps4 frame prewarm: frame=300 attempts=2000 enqueued=17'),
                        (3,'ps4 pacing: last-frame=512 n=256 fps=15 p50_us=60000 p95_us=100000 over_50ms=100 over_100ms=5')])
        self.assertEqual(r['worker_streams'][0]['hits'],900)
        self.assertEqual(r['frame_prewarm'][0]['enqueued'],17)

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
                    'busy-us=140000 fence-counter-us=60000 image-counter-us=8000 skipped=2 recipe-visits=16 recipe-scan-us=870 pipeline-wait-us=4100')
        h = ("ps5 hitch: frame 800 took 200 ms (the game waited 12 ms of it for the renderer, "
             "120 ms on its own other threads); recorder's last frame 140.0 ms of work; "
             "longest guest kernel wait 115.0 ms caller=82A1A488 first=Semaphore/F8000030 objects=1 "
             "guest-cpu-us=-1 recorder-frame=797 prev3-us=40000,45000,64000")
        r = self.analyze([(1,recorder(797,42000)),(2,h),(3,recorder(800,30000)),
                          (4,'ps4 capture detail: last-present=799 format=18 wall-us=170000 convert-cpu-us=-1 '
                             'hash-font-us=460 publish-us=18100 cleanup-us=6000'),
                          (4,'ps4 capture detail: last-present=700 format=29 wall-us=180000'),
                          (5,'ps4 semaphore release: last-present=799 handle=F8000030 producer-site=82841234')])
        self.assertEqual(r['recorder_stalls']['797']['skipped'],2)
        buf = StringIO()
        with redirect_stdout(buf):
            ps4.diagnose(SimpleNamespace(input=self.path, first=0, last=None, top=1))
        report = buf.getvalue()
        for item in ('Último concluído #797','Gravação do próprio quadro #800','CPU 42.00 ms',
                     '40.00 ms / 45.00 ms / 64.00 ms','CPU da thread de renderização do jogo: n/d',
                     'formato 18','82841234','1 ocorrências publicadas',
                     'publicação 18.10 ms · limpeza 6.00 ms',
                     'Receitas examinadas 16 · varredura 0.87 ms · espera pela compilação 4.10 ms'):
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

    def test_va_and_display_telemetry(self):
        r=self.analyze([
            (1,'ps4 va config: preventive=true host-present-cap=30'),
            (1,'ps4 memory: frame=300'),
            (1,'ps4 va: frame=300 capacity=1500 occupied=1200 free=300 largest=200 pressure=false preventive-evictions=0 images=800 retired=2 pool=4 reclaimer=1'),
            (2,'ps4 va transition: frame=310 pressure=true free=100 largest=20'),
            (3,'ps4 va failure: frame=320 free=100 largest=0 occupied=1400 capacity=1500'),
            (5,'ps4 memory: frame=600'),
            (5,'ps4 va: frame=600 capacity=1500 occupied=1400 free=100 largest=20 pressure=true preventive-evictions=42 images=900 retired=2 pool=0 reclaimer=3'),
            (5,'ps4 benchmark display: number=1 frame=600 display-frames=900 display-fps=30.00 history-lost=0 method=producer-ring'),
        ])
        self.assertEqual(r['va']['min_free_bytes'],100)
        self.assertEqual(r['va']['min_largest_bytes'],20)
        self.assertEqual(r['va']['pressure_samples'],1)
        self.assertEqual(len(r['va']['failures']),1)
        self.assertEqual(r['benchmark_display'][0]['display_fps'],30)
        self.assertEqual(r['startup']['host-present-cap'],'30')
    def test_resident_and_publication_failures(self):
        r = self.analyze([
            (1,'ps4 reference: ring-aware=true arena-recycle=true'),
            (1,'ps4 memory: frame=300'),
            (1,'ps4 resident: frame=300 persistent-mib=100 constant-mib=20 ring-draws=90 ring-fallbacks=10 paging=true'),
            (2,'ps4 publish: frame 310 failed at constant-arena-capacity (#1; dmem-free-extent=100MB)'),
            (2,'ps4 upload allocation: step=allocate-memory result=-2 bytes=4096 type=0 count=1'),
            (5,'ps4 memory: frame=600'),
            (5,'ps4 resident: frame=600 persistent-mib=120 constant-mib=5 ring-draws=80 ring-fallbacks=20 paging=true'),
        ])
        self.assertEqual(r['startup']['ring-aware'],'true')
        self.assertEqual(r['resident']['max_persistent-mib'],120)
        self.assertEqual(r['resident']['ring_hit_fraction'],0.8)
        self.assertEqual(r['publish_failures']['stages'],{'constant-arena-capacity':1})
        self.assertEqual(r['whole_log_upload_errors'][0]['result'],'-2')

    def test_visual_audit_and_slow_phases(self):
        r = self.analyze([
            (1,'ps4 profile: fps-limit=30 streaming-modern=false texture-audit=true'),
            (1,'ps4 memory: frame=300'),
            (1,'ps4 texture audit: frame=300 bytes=65536 changes=2 invalidated=1'),
            (2,'ps4 recorder slow phases: frame=301 busy-us=600000 draws=1300 outside=1000 prepare=500000 loop=2000 retired=60000 pacer-us=0'),
            (5,'ps4 memory: frame=600'),
            (5,'ps4 texture audit: frame=600 bytes=131072 changes=3 invalidated=2'),
        ])
        self.assertEqual(r['startup']['fps-limit'],'30')
        self.assertEqual(r['recorder_slow_phases']['301']['prepare'],500000)
        self.assertEqual(r['texture_audit']['last']['changes'],3)
        self.assertEqual(r['texture_audit']['samples'],2)

    def test_stability_metrics_and_buffered_probes(self):
        r = self.analyze([
            (1,'ps4 pacing: last-frame=256 n=256 fps=20 p50_us=50050 p95_us=60000 p99_us=90000 max_us=550000 over_50ms=240 over_100ms=3'),
            (1,'ps4 memory: frame=300 alloc-retries=2 alloc-failures=1 dmem-free-extent=420MB flexible-free=70MB dmem-heap=90MB(+25MB cached, 3 refused)'),
            (2,'ps4 audio window: present=250 gaps=1 silent-blocks=5 longest-gap-blocks=3 submitted=1800 mixer-max-us=6000 window-wall-us=12000000'),
            (3,'ps5 hitch: frame 255 took 550 ms'),
            (4,'ps4 probe heartbeat: t0_us=100 duration_us=550000 tid=2 usage=thread'),
            (4,'ps4 object signal: signal-ns=123 wait-us=200000 handle=F8000123 waiter=F8000001 signaler=F8000002 op=set'),
            (5,'ps4 probe dropped: 2'),
        ])
        self.assertEqual(r['frame_windows']['pacing']['max_ms'],550)
        self.assertEqual(r['frame_windows']['pacing']['median_of_p99_ms'],90)
        self.assertAlmostEqual(r['audio']['submitted_per_real_10s'],1500)
        self.assertEqual(r['published_hitches_ge500ms'],1)
        self.assertEqual(r['whole_log_probes']['events'][0]['kind'],'heartbeat')
        self.assertEqual(r['whole_log_probes']['probe_drops'],2)
        self.assertEqual(r['whole_log_probes']['object_signals'][0]['signaler'],'F8000002')
        self.assertEqual(r['memory']['min_dmem-free-extent_mb'],420)
        self.assertEqual(r['memory']['max_heap-refused'],3)

    def test_partial_bucket_and_parent(self):
        rows=['ps5 prof: tid 1 render: 20 samples, 9 in game code part 1: 10000000:4 10000040:5',
              'ps5 prof: tid 1 render: 20 samples, 9 in game code, by block/parent part 1: 10000000/10000040:4',
              'ps5 prof: tid 1 render: 20 samples, 3 in libraries, by caller part 1: 10000000:3']
        groups=symbols.rank(rows,([100,180],{100:(180,'func'),180:(260,'other')},100))
        self.assertEqual(groups[('1','render','in game code')],{'func':4,'[bloco sem atribuição única]':5})
        self.assertEqual(groups[('1','render','in libraries, by caller')],{'func':3})

if __name__=='__main__':
    unittest.main()
