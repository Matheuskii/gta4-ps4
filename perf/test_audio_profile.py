import unittest
from audio_profile import parse

WINDOW = "ps4 audio-profile-window: stamp-ns=10 present=4 nominal-seconds=10.000 skipped-cells=0 mix-tid=1 callback-tid=2 xma-tid=3"
STAGE = "ps4 audio-stage: stamp-ns=10 present=4 stage=xma-codec role=mix divisor=16 samples=100 valid-cpu=100 wall-us=2000 valid-wall-us=2000 cpu-us=1500 max-wall-us=100 max-cpu-us=90 dropped=0"

class TestAudioProfile(unittest.TestCase):
    def test_valid(self):
        s = parse([STAGE, WINDOW])["stages"][0]
        self.assertEqual(s["estimated_cpu_us"], 24000)
        self.assertAlmostEqual(s["estimated_core_pct"], .24)
    def test_invalid(self):
        s = parse([STAGE.replace("valid-cpu=100", "valid-cpu=90"), WINDOW])["stages"][0]
        self.assertIsNone(s["estimated_cpu_us"])
        self.assertEqual(s["cpu_us"],1500)
    def test_drops_and_skips(self):
        self.assertIsNone(parse([STAGE.replace("dropped=0","dropped=3"),WINDOW])["stages"][0]["estimated_cpu_us"])
        self.assertIsNone(parse([STAGE,WINDOW.replace("skipped-cells=0","skipped-cells=1")])["stages"][0]["estimated_cpu_us"])
    def test_incomplete(self):
        self.assertEqual(parse([STAGE])["unmatched_stage_rows"],1)
    def test_gap_ages(self):
        g = "ps4 audio-gap: tick-ns=10000000 present=4 last-mix-idle-ns=2000000 last-callback-end-ns=11000000 last-submit-ns=0 last-present-ns=1000000 last-frame-us=20"
        r = parse([g])["gap_records"][0]
        self.assertEqual(r["last-mix-idle-age-ms"],8)
        self.assertIsNone(r["last-callback-end-age-ms"])
        self.assertIsNone(r["last-submit-age-ms"])
