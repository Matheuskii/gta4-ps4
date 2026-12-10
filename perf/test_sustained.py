import unittest
from sustained import audit

def session(rates, display_rate=30, lost=0, finish=True):
    n=123
    rows=[f"ps4 benchmark 1: started at frame {n}; variant -"]
    total=0
    for i,r in enumerate(rates,1):
        t=i*30
        total+=r*30
        rows.append(f"ps4 benchmark display: number=1 frame={n+total} display-frames={t*display_rate} display-fps={display_rate:.2f} history-lost={lost} method=producer-ring")
        if i==len(rates) and finish:
            rows.append(f"ps4 benchmark 1: {t} s, {total} frames, {total/t:.1f} FPS average, worst second 7 FPS")
        else:
            rows.append(f"ps4 benchmark 1 (so far): {t} s, {total/t:.1f} FPS average, worst second 7 FPS")
    return rows

class SustainedTest(unittest.TestCase):
    def test_no_flip_confusion(self):
        r=audit(session([14]*7))[0]
        self.assertEqual(r["status"],"fail")
        self.assertEqual(r["producer_fps"],14)
        self.assertEqual(r["display_fps"],30)
    def test_mean_is_not_sustained(self):
        self.assertEqual(audit(session([25]*6+[14]))[0]["status"],"fail")
    def test_pass(self):
        self.assertEqual(audit(session([22]*7))[0]["status"],"pass")
    def test_uncertain_rounding(self):
        self.assertEqual(audit(session([20]*7))[0]["status"],"borderline")
    def test_incomplete(self):
        self.assertEqual(audit(session([22]*7,finish=False))[0]["status"],"incomplete")
    def test_history_lost(self):
        self.assertEqual(audit(session([22]*7,lost=1))[0]["status"],"insufficient")
    def test_duration(self):
        self.assertEqual(audit(session([22]*2))[0]["status"],"insufficient")
    def test_final_count(self):
        rows=session([22]*7)
        rows[-1]=rows[-1].replace("4620 frames","4621 frames")
        with self.assertRaises(ValueError): audit(rows)
    def test_missing_checkpoint(self):
        rows=session([22]*7)
        del rows[3:5]
        self.assertEqual(audit(rows)[0]["status"],"insufficient")
