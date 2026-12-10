"""Offline checks for the Codex feed helper. No user history or USB is needed."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import codex_feed
from codex_threads import ThreadRow


class FeedTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.feed = self.folder / "Codex status.json"
        self.log = self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def read(self):
        return json.loads(self.feed.read_text(encoding="utf-8"))

    def test_one_check_writes_only_public_fields(self):
        proxy = Mock()
        with patch.object(codex_feed, "CodexProxy", return_value=proxy), \
             patch.object(codex_feed, "snapshot", return_value=[ThreadRow("private-id", "Design", "Thinking")]), \
             patch.object(codex_feed.time, "time", return_value=2468.25):
            self.assertEqual(codex_feed.run(self.feed, once=True), 0)
        self.assertEqual(self.read(), {"version":1, "online":True, "updatedAt":2468,
                                       "threads":[{"id":"private-id", "name":"Design", "status":"Thinking"}]})
        proxy.close.assert_called_once()
        self.assertNotIn("Design", self.log.getvalue())
        self.assertNotIn("private-id", self.log.getvalue())

    def test_failure_reconnect_and_ctrl_c_keep_last_known_threads(self):
        first, second = Mock(), Mock()
        outcomes = [[ThreadRow("id", "Example", "Working")], OSError("private detail"),
                    [ThreadRow("id", "Example", "Done")]]
        observations = []

        def wait(seconds):
            observations.append((seconds, self.read()))
            if len(observations) == 3:
                raise KeyboardInterrupt

        with patch.object(codex_feed, "CodexProxy", side_effect=[first, second]), \
             patch.object(codex_feed, "snapshot", side_effect=outcomes), \
             patch.object(codex_feed.time, "sleep", side_effect=wait):
            self.assertEqual(codex_feed.run(self.feed), 0)
        self.assertEqual([(s, d["online"]) for s, d in observations], [(3, True), (8, False), (3, True)])
        self.assertEqual(observations[1][1]["threads"], [{"id":"id", "name":"Example", "status":"Working"}])
        self.assertFalse(self.read()["online"])
        self.assertEqual(self.read()["threads"], [{"id":"id", "name":"Example", "status":"Done"}])
        self.assertNotIn("private detail", self.log.getvalue())
        first.close.assert_called_once()
        second.close.assert_called_once()

    def test_offline_once_and_atomic_replace_failure(self):
        with patch.object(codex_feed, "CodexProxy", side_effect=OSError):
            self.assertEqual(codex_feed.run(self.feed, once=True), 1)
        existing = self.feed.read_bytes()
        with patch.object(codex_feed.os, "replace", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                codex_feed.write_feed(self.feed, True, [])
        self.assertEqual(self.feed.read_bytes(), existing)
        self.assertEqual(list(self.folder.iterdir()), [self.feed])


if __name__ == "__main__":
    unittest.main()
