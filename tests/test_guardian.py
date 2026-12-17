import unittest
from app.guardian import app_prompt_transition, live_unlocked_app_ids

class GuardianPromptSessionTests(unittest.TestCase):
    def test_one_prompt_for_all_processes_in_same_app_session(self):
        active=False
        show,active=app_prompt_transition({101,102,103},active)
        self.assertTrue(show); self.assertTrue(active)
        show,active=app_prompt_transition({101,102,103,104},active)
        self.assertFalse(show); self.assertTrue(active)
    def test_startup_keeps_manager_unlock_for_running_apps_only(self):
        config={"apps":[{"id":"a","path":"C:/Apps/A.exe"},{"id":"b","path":"C:/Apps/B.exe"}]}
        processes=[(101,"c:/apps/a.exe")]
        self.assertEqual(live_unlocked_app_ids(config,{"a","b"},processes),{"a"})
    def test_new_launch_after_all_processes_exit_gets_new_prompt(self):
        show,active=app_prompt_transition({101},False)
        self.assertTrue(show)
        show,active=app_prompt_transition(set(),active)
        self.assertFalse(show); self.assertFalse(active)
        show,active=app_prompt_transition({202},active)
        self.assertTrue(show); self.assertTrue(active)

if __name__=="__main__":unittest.main()
