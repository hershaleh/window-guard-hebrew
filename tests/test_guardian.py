import unittest
from app.guardian import newly_detected_pids

class GuardianPidTests(unittest.TestCase):
    def test_prompts_once_per_process_and_again_for_new_launch(self):
        prompted=set()
        self.assertEqual(newly_detected_pids({101},prompted),[101])
        self.assertEqual(newly_detected_pids({101},prompted),[])
        self.assertEqual(newly_detected_pids({101,102},prompted),[102])
        self.assertEqual(newly_detected_pids({102},prompted),[])
        self.assertEqual(newly_detected_pids(set(),prompted),[])
        self.assertEqual(prompted,set())
        self.assertEqual(newly_detected_pids({103},prompted),[103])

if __name__=="__main__":unittest.main()
