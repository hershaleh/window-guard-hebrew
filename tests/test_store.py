import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from app import store

class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); root=Path(self.tmp.name)
        self.patches=[patch.object(store,"APP_DIR",root),patch.object(store,"CONFIG",root/"config.json"),patch.object(store,"STATE",root/"runtime.json")]
        for p in self.patches:p.start()
    def tearDown(self):
        for p in reversed(self.patches):p.stop()
        self.tmp.cleanup()
    def test_default_and_config_round_trip(self):
        value=store.load_config(); self.assertEqual(value["apps"],[])
        value["apps"]=[{"id":"abc","name":"Demo","path":"C:/Demo.exe"}]; store.save_config(value)
        self.assertEqual(store.load_config()["apps"],value["apps"])
    def test_runtime_round_trip(self):
        store.save_runtime({"unlocked":["app-1"]}); self.assertEqual(store.load_runtime()["unlocked"],["app-1"])
    def test_corrupt_config_fails_closed(self):
        store.CONFIG.write_text("{broken",encoding="utf-8")
        with self.assertRaises(RuntimeError):store.load_config()
    def test_atomic_write_has_no_temp_files(self):
        store.save_config({"apps":[]}); self.assertEqual([p.name for p in store.APP_DIR.iterdir()],["config.json"])

if __name__=="__main__":unittest.main()
