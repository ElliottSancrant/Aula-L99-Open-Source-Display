import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from studio_codex import BINDING, CodexPager, is_codex_source, read_feed
from studio_model import COOKIE, command_id, value_address
from studio_runtime import StudioSession, _lcd_text
from tests.test_studio_runtime import Screen


def feed(count=7, **changes):
    statuses = ["Working", "Awaiting approval", "Done", "Thinking", "Awaiting input", "Stalled", "Done"]
    rows = [{"name": f"Thread {i + 1}", "status": statuses[i % len(statuses)]} for i in range(count)]
    return {"version": 1, "updatedAt": time.time(), "online": True, "threads": rows, **changes}


def dashboard():
    widgets = []
    for key in ("summary", "threads.0.name", "threads.0.status"):
        widgets.append({"id": f"v{len(widgets)}", "type": "value", "label": key,
                        "x": 0, "y": len(widgets) * 50, "w": 320, "h": 48,
                        "source": {"type": "json", "target": BINDING, "key": key}})
    for direction in ("next", "previous"):
        widgets.append({"id": direction, "type": "button", "label": direction,
                        "x": 0, "y": len(widgets) * 50, "w": 80, "h": 45,
                        "action": {"type": "event", "target": "codex.threads." + direction}})
    return {"version": 1, "name": "Threads", "pages": [{"id": "home", "name": "Home", "widgets": widgets}]}


class CodexFeedTests(unittest.TestCase):
    def test_only_declared_metadata_reaches_preview(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "feed.json"
            rows = [{"name": "工作", "status": "Thinking", "path": "local", "prompt": "private"},
                    {"name": ["private"], "status": "Done"}, None, {"name": "Unpaired", "status": "\ud800"}]
            file.write_text(json.dumps(feed(threads=rows) | {"transcript": "private"}), encoding="utf-8-sig")
            clean = read_feed(file)
            self.assertEqual(set(clean), {"version", "online", "updatedAt", "threads"})
            self.assertEqual(clean["threads"], [
                {"name": "工作", "status": "Thinking"}, {"name": "", "status": "Done"},
                {"name": "", "status": ""}, {"name": "Unpaired", "status": ""}])
            json.dumps(clean, ensure_ascii=False).encode("utf-8")

    def test_malformed_oversized_and_unavailable_files(self):
        self.assertIsNone(read_feed(None))
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "feed.json"
            self.assertEqual(read_feed(file), {})
            for invalid in [True, [], {"version": 1}, feed(version=True), feed(online=1),
                            feed(threads="[]"), feed(updatedAt=True), feed(updatedAt=float("inf")),
                            feed(updatedAt=10**400)]:
                with self.subTest(data=invalid):
                    file.write_text(json.dumps(invalid), encoding="utf-8")
                    self.assertEqual(read_feed(file), {})
            for invalid in (b"{", b"\xff", b" " * (512 * 1024 + 1)):
                file.write_bytes(invalid)
                self.assertEqual(read_feed(file), {})

    def test_pages_and_total_attention_follow_current_snapshot(self):
        pager = CodexPager()
        data = feed()
        self.assertEqual(pager.fields(data)["summary"], "1/3 · 2 need attention")
        pager.navigate("codex.threads.next")
        self.assertEqual(pager.fields(data)["threads.0.name"], "Thread 4")
        pager.navigate("codex.threads.next")
        pager.navigate("codex.threads.next")
        self.assertEqual(pager.fields(data), {"summary": "3/3 · 2 need attention",
            "threads.0.name": "Thread 7", "threads.0.status": "Done"})
        self.assertEqual(pager.fields(feed(2))["summary"], "1/1 · 1 needs attention")
        self.assertEqual(pager.fields(feed(1))["summary"], "1/1 · 0 need attention")
        pager.navigate("codex.threads.previous")
        self.assertEqual(pager.page, 0)

    def test_age_boundary_error_priority_and_empty_rows(self):
        pager = CodexPager()
        self.assertEqual(pager.fields(feed(updatedAt=100), 145)["threads.0.name"], "Thread 1")
        for data, summary in [(None, "Choose Codex feed"), ({}, "Invalid feed"),
                              (feed(updatedAt=100), "Feed stopped"),
                              (feed(online=False, updatedAt=1), "Codex offline"),
                              (feed(0, updatedAt=145), "No threads")]:
            self.assertEqual(pager.fields(data, 145.1), {"summary": summary})
        self.assertEqual(_lcd_text("1·2", 60)[:4], b"1\xa1\xa42")

    def test_session_reads_once_per_visible_poll_and_pages_only_after_confirmed_touches(self):
        project, events = dashboard(), []
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "feed.json"
            path.write_text(json.dumps(feed()), encoding="utf-8")
            session = StudioSession(project, {BINDING: path}, events.append)
            screen = Screen(project)
            with patch("studio_runtime.read_feed", wraps=read_feed) as load:
                screen.native = 26
                session.poll(screen)
                self.assertEqual(load.call_count, 0)
                screen.native = 1
                signature = screen.sig
                screen.sig = (0, 0)
                session.poll(screen)
                self.assertEqual(load.call_count, 0)
                screen.sig = signature
                for i in range(3):
                    before = len(screen.operations)
                    session.poll(screen)
                    self.assertEqual(load.call_count, i+1)
                    self.assertEqual(sum(op == "write" for op, _ in screen.operations[before:]), 1)
                addr = value_address(0, 1)
                self.assertEqual(screen.ram[addr].rstrip(b"\0"), b"Thread 1")
                for _ in range(3):
                    screen.mail = (command_id(0, 3), COOKIE)
                    self.assertIsNone(session.poll(screen)[1])
                self.assertEqual(session.codex.page, 0)
                self.assertEqual(events, [])
                session.dispatch(session.poll(screen)[1])
                for _ in range(3):
                    session.poll(screen)
                self.assertEqual(load.call_count, 6)
                self.assertEqual(screen.ram[addr].rstrip(b"\0"), b"Thread 4")
                self.assertEqual(events, [{"event": "codex.threads.next", "page": "home", "widget": "next"}])
                screen.mail = (command_id(0, 4), COOKIE)
                session.poll(screen)
                session.dispatch(session.poll(screen)[1])
                for _ in range(3):
                    session.poll(screen)
                self.assertEqual(screen.ram[addr].rstrip(b"\0"), b"Thread 1")
                path.unlink()
                for _ in range(3):
                    session.poll(screen)
                self.assertEqual(screen.ram[value_address(0, 0)].rstrip(b"\0"), b"Invalid feed")
                self.assertEqual(screen.ram[addr], bytes(40))
        screen = Screen(project)
        StudioSession(project, {}).poll(screen)
        self.assertEqual(screen.ram[value_address(0, 0)].rstrip(b"\0"), b"Choose Codex feed")

    def test_row_tap_targets_the_displayed_id_after_the_feed_reorders(self):
        layout = dashboard()
        row = layout["pages"][0]["widgets"][1]
        row["action"] = {"type": "event", "target": "codex.threads.open.0"}
        data = feed()
        for index, thread in enumerate(data["threads"]):
            thread["id"] = f"00000000-0000-0000-0000-{index:012d}"
        picked = data["threads"][0].copy()
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "status.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            session = StudioSession(layout, {BINDING: path})
            screen = Screen(layout)
            session.poll(screen)
            data["threads"].reverse()
            path.write_text(json.dumps(data), encoding="utf-8")
            session.poll(screen)
            session.poll(screen)
            self.assertEqual(screen.ram[value_address(0, 1)].rstrip(b"\0"), b"Thread 1")
            screen.mail = (command_id(0, 1), COOKIE)
            self.assertIsNone(session.poll(screen)[1])
            _, tap = session.poll(screen)
            with patch("studio_runtime.focus_codex_tab") as focus:
                self.assertIn("Thread 1", session.dispatch(tap))
                focus.assert_called_once_with(picked["id"], picked["name"],
                                               [thread["name"] for thread in data["threads"]])
            data["threads"].pop()
            path.write_text(json.dumps(data), encoding="utf-8")
            with patch("studio_runtime.focus_codex_tab") as focus:
                with self.assertRaisesRegex(ValueError, "left the list"):
                    session.dispatch(tap)
                focus.assert_not_called()

    def test_other_json_keys_and_event_targets_keep_their_meaning(self):
        self.assertFalse(is_codex_source({"type": "json", "target": BINDING, "key": "threads.3.name"}))
        self.assertFalse(is_codex_source({"type": "json", "target": "Scores", "key": "summary"}))
        project, events = dashboard(), []
        widgets = project["pages"][0]["widgets"]
        for w in widgets[:3]:
            w["source"]["key"] = "plain"
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "other.json"
            file.write_text('{"plain":"Regular JSON"}', encoding="utf-8")
            session = StudioSession(project, {BINDING: file}, events.append)
            screen = Screen(project)
            with patch("studio_runtime.read_feed") as load:
                session.poll(screen)
                load.assert_not_called()
            self.assertEqual(screen.ram[value_address(0, 0)].rstrip(b"\0"), b"Regular JSON")
            screen.mail = (command_id(0, 3), COOKIE)
            session.poll(screen)
            session.dispatch(session.poll(screen)[1])
            self.assertEqual(session.codex.page, 0)
            self.assertEqual(events[0]["event"], "codex.threads.next")


if __name__ == "__main__":
    unittest.main()
