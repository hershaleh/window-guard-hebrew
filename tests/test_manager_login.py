import os, unittest
from app.main import running_protected_app_ids

class ManagerLoginTests(unittest.TestCase):
    def test_only_already_running_protected_apps_are_unlocked(self):
        config={"apps":[{"id":"a","path":r"C:\\Apps\\A.exe"},{"id":"b","path":r"C:\\Apps\\B.exe"}]}
        processes=[(100,os.path.normcase(os.path.abspath(r"C:\\Apps\\A.exe"))),(101,os.path.normcase(os.path.abspath(r"C:\\Other.exe")))]
        self.assertEqual(running_protected_app_ids(config,processes),{"a"})

if __name__=="__main__":unittest.main()
