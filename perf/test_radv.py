import unittest
from radv import parse
class RadvTest(unittest.TestCase):
    def test_window_and_events(self):
        r=parse([
            "orbis-drm: BUDGET over 5000 ms and 100 submissions: this process burned 20000 ms of CPU, i.e. 4.00 cores busy on average, of which 500 ms was inside this driver's submit path; and it waited 800 ms for the GPU across 50 presents, which is 16% of the window.",
            "orbis-drm: and recording: 2000 draws and 800 descriptor-set binds a frame, inside 2 command buffers whose Begin-to-End spans total 70000 us a frame - an upper bound on this driver's share, against 10000 us of submit which is a lower one",
            "orbis-drm: submit #101: flattened 3 chunk(s) and 5 chain(s) into 300000 dwords",
            "orbis-drm: submission does not fit the 524288 dword staging buffer",
            "orbis-drm: SUBMISSION #102 POINTS AT A DEAD BUFFER",
            "orbis-drm: sceGnmSubmitCommandBuffers(1) failed: 0x80000000",
        ])
        self.assertEqual(r['windows'][0]['cpu_cores'],4)
        self.assertEqual(r['windows'][0]['present_rate'],10)
        self.assertEqual(r['windows'][0]['recording_span_us'],70000)
        self.assertEqual(r['max_observed_flattened_bytes'],1200000)
        self.assertEqual([x['kind'] for x in r['events']],['staging_overflow','dead_pointer','submit_refused'])
    def test_absence_not_zero(self):
        r=parse(["startup"])
        self.assertIsNone(r['max_observed_flattened_bytes'])
        self.assertEqual(r['windows'],[])

    def test_indexed_va(self):
        r=parse([
          'orbis-drm: VA index ranges=2000 retired=12 allocations=10000 search-steps=65000',
          'orbis-drm: out of device VA for 720896 bytes; reserved=737280 occupied=1200000000 largest=704512 ranges=2100 retired=13',
          'orbis-drm: retire queue grew safely to 8192 ranges',
        ])
        self.assertEqual(r['va_index'][0]['search_steps'],65000)
        self.assertEqual(r['va_failures'][0]['reserved'],737280)
        self.assertEqual(r['va_failures'][0]['retired'],13)
        self.assertEqual([x['kind'] for x in r['events']],['va_exhaustion','retire_queue_growth'])

    def test_dense_live_map(self):
        r=parse(['orbis-drm: live-map active=1024 capacity=8192 checks=4096 scanned=2000000 duplicates=5'])
        self.assertEqual(r['live_map'][0]['active'],1024)
        self.assertEqual(r['live_map'][0]['duplicates'],5)

    def test_live_index(self):
        r=parse(['orbis-drm: live-index indexed=8000 linear=10 overlap=1'])
        self.assertEqual(r['live_index'][0]['indexed'],8000)
        self.assertTrue(r['live_index'][0]['overlap'])
