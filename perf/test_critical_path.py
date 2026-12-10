import unittest
from critical_path import parse
class TestCriticalPath(unittest.TestCase):
    def test_window_boundaries(self):
        rows=["[2026-12-09 12:00:00.000] ps4 benchmark 1: started at frame 100;",
              "ps4 frame cpu: role=recorder end-frame=120 ordinary-count=50 wall-sum-us=1000 cpu-sum-us=1000 over100-count=0",
              "ps4 frame cpu: role=recorder end-frame=200 ordinary-count=90 wall-sum-us=5400000 cpu-sum-us=4500000 over100-count=10",
              "[2026-12-09 12:00:05.000] ps4 audio window: window-wall-us=10000000 submitted=10 mix-cpu-us=1000 silent-blocks=1 gaps=1 queue-peak=1 mixer-max-us=1000 output-tick-max-us=1000",
              "[2026-12-09 12:00:15.000] ps4 audio window: window-wall-us=10000000 submitted=1500 mix-cpu-us=7500000 silent-blocks=375 gaps=20 queue-peak=5 mixer-max-us=200000 output-tick-max-us=12000",
              "ps4 pacing: last-frame=200 n=100 over_50ms=80 over_100ms=10",
              "ps4 ring memo: serial=120 identity=1 content=2 copies=3 bytes=1024 collisions=0",
              "ps4 ring memo: serial=200 identity=101 content=102 copies=103 bytes=102400 collisions=0",
              "[2026-12-09 12:00:20.000] ps4 benchmark 1: 20 s, 300 frames, 15.0 FPS average, worst second 10 FPS"]
        x=parse(rows)[0]
        self.assertEqual(x["status"],"complete")
        self.assertEqual(x["producer_fps"],15)
        self.assertEqual(x["cpu"]["recorder"]["ordinary_frames"],90)
        self.assertEqual(x["cpu"]["recorder"]["cpu_ms_per_frame"],50)
        self.assertEqual(x["audio"]["windows"],1)
        self.assertEqual(x["audio"]["mix_cpu_ms_per_block"],5)
        self.assertEqual(x["pacing"]["over50_pct"],80)
        self.assertEqual(x["ring"]["copies"],100)
    def test_incomplete_is_not_complete(self):
        x=parse(["ps4 benchmark 1: started at frame 100;","ps4 build: next"])[0]
        self.assertEqual(x["status"],"incomplete")
        self.assertIsNone(x["producer_fps"])
    def test_nonmonotonic_ring_is_not_delta(self):
        x=parse(["ps4 benchmark 1: started at frame 100;","ps4 ring memo: serial=300 identity=1 content=2 copies=3 bytes=1024 collisions=0","ps4 ring memo: serial=200 identity=1 content=2 copies=3 bytes=1024 collisions=0"])[0]
        self.assertIsNone(x["ring"])
