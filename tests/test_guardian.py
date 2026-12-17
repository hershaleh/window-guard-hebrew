import unittest
from app.guardian import app_prompt_transition

class GuardianPromptSessionTests(unittest.TestCase):
    def test_one_prompt_for_all_processes_in_same_app_session(self):
        active=False
        show,active=app_prompt_transition({101,102,103},active)
        self.assertTrue(show); self.assertTrue(active)
        show,active=app_prompt_transition({101,102,103,104},active)
        self.assertFalse(show); self.assertTrue(active)
    def test_new_launch_after_all_processes_exit_gets_new_prompt(self):
        show,active=app_prompt_transition({101},False)
        self.assertTrue(show)
        show,active=app_prompt_transition(set(),active)
        self.assertFalse(show); self.assertFalse(active)
        show,active=app_prompt_transition({202},active)
        self.assertTrue(show); self.assertTrue(active)

if __name__=="__main__":unittest.main()
