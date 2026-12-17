import tempfile
import unittest
from pathlib import Path

from runtime_state import (read_status, read_unlocked, write_status, write_unlocked,
                           read_prompt_requests, write_prompt_request, clear_prompt_requests)


class RuntimeStateTests(unittest.TestCase):
    def test_unlocked_state_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "control.json"
            write_unlocked({"browser", "editor"}, path)
            self.assertEqual(read_unlocked(path), {"browser", "editor"})

    def test_status_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "status.json"
            expected = {"browser": {101, 202}, "editor": {303}}
            write_status(expected, path)
            self.assertEqual(read_status(path), expected)

    def test_invalid_json_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "control.json"
            path.write_text("{broken", encoding="utf-8")
            self.assertEqual(read_unlocked(path), set())

    def test_prompt_requests_accumulate_and_clear(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "prompts.json"
            write_prompt_request("star", path)
            write_prompt_request("browser", path)
            self.assertEqual(read_prompt_requests(path), {"star", "browser"})
            clear_prompt_requests({"star"}, path)
            self.assertEqual(read_prompt_requests(path), {"browser"})

    def test_prompt_requests_clear_all(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "prompts.json"
            write_prompt_request("star", path)
            clear_prompt_requests(path=path)
            self.assertEqual(read_prompt_requests(path), set())
    def test_empty_status_clears_previous_state(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "status.json"
            write_status({"browser": {101}}, path)
            write_status({}, path)
            self.assertEqual(read_status(path), {})


if __name__ == "__main__":
    unittest.main()
