import unittest
from app.startup import build_startup_command

class StartupCommandTests(unittest.TestCase):
    def test_quotes_paths_with_spaces_and_runs_guardian(self):
        command=build_startup_command(r"C:\\Program Files\\Chosem HaTochnayot.exe")
        self.assertIn('"C:\\Program Files\\Chosem HaTochnayot.exe"',command)
        self.assertTrue(command.endswith("--guardian"))

if __name__=="__main__":unittest.main()
