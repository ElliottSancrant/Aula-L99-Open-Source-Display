import copy
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from studio_model import (COMMAND, COOKIE, PAGE_NUMBERS, command_id, project_digest,
                          project_signature, required_bindings, validate_project, value_address)
from studio_runtime import StudioSession, _lcd_text, _running, _source_value, check_binding, run_companion


def widget(kind, **data):
    return dict(id=kind, type=kind, label=kind.title(), x=0, y=0, w=140, h=60, **data)


def layout():
    return {"version": 1, "name": "My keyboard", "pages": [
        {"id": "home", "name": "Home", "widgets": [
            widget("button", action={"type": "steam", "target": "620"}),
            widget("value", source={"type": "clock", "target": "date"})]}]}


class Screen:
    def __init__(self, project):
        self.native = PAGE_NUMBERS[0]
        self.sig = project_signature(project)
        self.mail = (0, 0)
        self.ram = {}
        self.operations = []

    def page(self):
        return self.native

    def read(self, address, words):
        self.operations.append(("read", address))
        if address == COMMAND:
            return struct.pack(">4H", *self.mail, *self.sig)
        return self.ram[address][:2*words]

    def send(self, body):
        _, address = struct.unpack_from(">BH", body)
        self.operations.append(("write", address))
        if address == COMMAND:
            self.mail = struct.unpack_from(">2H", body, 3)
        else:
            self.ram[address] = body[3:]


class StudioRuntimeTests(unittest.TestCase):
    def test_offline_tools_page_needs_no_mailbox_reads_or_writes(self):
        project = layout()
        project["pages"].append({"id":"tools", "name":"Tools", "widgets":[
            widget("button", action={"type":"page", "target":"home"})]})
        session, screen = StudioSession(project, {}), Screen(project)
        screen.native = PAGE_NUMBERS[1]
        self.assertEqual(session.poll(screen), ("Connected · Tools", None))
        self.assertEqual(screen.operations, [])

    def test_reconnect_backoff_resets_after_a_successful_poll(self):
        from serial import SerialTimeoutException
        stop = Mock()
        delays = []
        stop.is_set.side_effect = lambda: len(delays) >= 6
        stop.wait.side_effect = delays.append
        messages = []
        timeout = SerialTimeoutException("Write timeout")
        with patch("studio_runtime.StudioSession") as create, patch("widget_host.connect"), patch("widget_host.PacedScreen"):
            create.return_value.poll.side_effect = [timeout, timeout, timeout, timeout, ("Connected", None), timeout]
            run_companion({}, {}, stop, messages.append)
        self.assertEqual(delays, [2, 4, 8, 16, 2, 2])
        self.assertIn("power-cycle", messages[-1])

    def test_focus_feedback_remains_visible_until_leaving_the_page(self):
        stop = Mock()
        messages = []
        stop.is_set.side_effect = lambda: messages[-1:] == ["Connected · built-in page"]
        with patch("studio_runtime.StudioSession") as create, patch("widget_host.connect"), patch("widget_host.PacedScreen"):
            session = create.return_value
            connected = "Connected · Home"
            session.poll.side_effect = [(connected, None), (connected, {"type": "button"}),
                                        (connected, None), ("Connected · built-in page", None)]
            session.dispatch.side_effect = OSError("No open window for Editor.exe.")
            run_companion({}, {}, stop, messages.append)
        self.assertEqual(messages, [connected, connected + " · Last tap · No open window for Editor.exe.",
                                    "Connected · built-in page"])

    def test_wrong_layout_and_idle_clock_never_write(self):
        project = layout()
        runtime, screen = StudioSession(project, {}), Screen(project)
        screen.sig = (0xab, 0xcd)
        screen.mail = (command_id(0, 0), COOKIE)
        self.assertIsNone(runtime.poll(screen)[1])
        self.assertEqual(screen.operations, [("read", COMMAND)])
        screen.native = 26
        screen.operations.clear()
        runtime.poll(screen)
        self.assertEqual(screen.operations, [])

    def test_one_confirmed_tap_then_verified_live_field(self):
        project = layout()
        runtime, screen = StudioSession(project, {}), Screen(project)
        screen.mail = (command_id(0, 0), COOKIE)
        self.assertIsNone(runtime.poll(screen)[1])
        self.assertEqual(screen.operations, [("read", COMMAND), ("write", COMMAND)])
        self.assertEqual(runtime.poll(screen)[1]["action"], {"type": "steam", "target": "620"})
        self.assertIsNone(runtime.poll(screen)[1])
        self.assertEqual(screen.operations[-1], ("write", value_address(0, 1)))
        self.assertIsNone(runtime.poll(screen)[1])
        self.assertEqual(screen.operations[-1], ("read", value_address(0, 1)))
        screen.native = 26
        runtime.poll(screen)
        screen.native = 1
        runtime.poll(screen)
        self.assertEqual(screen.operations[-1], ("write", value_address(0, 1)))

    def test_persistent_cookie_cannot_duplicate_a_launch(self):
        project = layout()
        runtime, screen = StudioSession(project, {}), Screen(project)
        for _ in range(4):
            screen.mail = (command_id(0, 0), COOKIE)
            self.assertIsNone(runtime.poll(screen)[1])
        self.assertIsNotNone(runtime.poll(screen)[1])
        self.assertIsNone(runtime.poll(screen)[1])

    def test_counter_touch_updates_linked_value_and_survives_idle(self):
        project = layout()
        home = project["pages"][0]["widgets"]
        home[0]["action"] = {"type": "counter", "target": "Wins"}
        home[1]["source"] = {"type": "counter", "target": "Wins"}
        runtime, screen = StudioSession(project, {}), Screen(project)
        address = value_address(0, 1)
        runtime.poll(screen)
        self.assertEqual(screen.ram[address].rstrip(b"\0"), b"0")
        screen.mail = (command_id(0, 0), COOKIE)
        self.assertIsNone(runtime.poll(screen)[1])
        self.assertEqual(runtime.dispatch(runtime.poll(screen)[1]), "Wins · 1")
        screen.native = 26
        runtime.poll(screen)
        screen.native = 1
        runtime.poll(screen)
        self.assertEqual(screen.ram[address].rstrip(b"\0"), b"1")
        StudioSession(project, {}).poll(screen)
        self.assertEqual(screen.ram[address].rstrip(b"\0"), b"0")

    def test_media_actions_use_only_named_media_controls(self):
        project = layout()
        button = project["pages"][0]["widgets"][0]
        button["action"] = {"type": "media", "target": "playpause"}
        runtime, screen = StudioSession(project, {}), Screen(project)
        screen.mail = (command_id(0, 0), COOKIE)
        self.assertIsNone(runtime.poll(screen)[1])
        with patch("studio_runtime._send_media_key") as send:
            runtime.dispatch(runtime.poll(screen)[1])
            send.assert_called_once_with("playpause")
        button["action"]["target"] = "Return"
        with self.assertRaises(ValueError):
            validate_project(project)

    def test_app_event_emits_portable_identifiers_once_after_confirmation(self):
        project = layout()
        project["pages"][0]["widgets"][0]["action"] = {"type":"event", "target":"Next scene"}
        feed = []
        runtime, screen = StudioSession(project, {}, feed.append), Screen(project)
        screen.mail = (command_id(0, 0), COOKIE)
        self.assertIsNone(runtime.poll(screen)[1])
        self.assertEqual(feed, [])
        self.assertEqual(runtime.dispatch(runtime.poll(screen)[1]), "App event · Next scene")
        self.assertIsNone(runtime.poll(screen)[1])
        self.assertEqual(feed, [{"event":"Next scene", "page":"home", "widget":"button"}])

    def test_bindings_and_portable_status(self):
        project = layout()
        project["pages"][0]["widgets"][1]["source"] = {"type": "running", "target": "My game"}
        project["pages"][0]["widgets"][0]["action"] = {"type": "app", "target": "My game"}
        self.assertEqual(required_bindings(validate_project(project)), {"My game": "app"})
        self.assertEqual(project_digest(project), project_digest(validate_project(project)))
        selected = check_binding("app", sys.executable)
        self.assertEqual(_running([selected])[selected], "Running")
        runtime = StudioSession(project, {"My game": selected})
        with patch("studio_runtime.subprocess.Popen") as opened:
            runtime.dispatch(project["pages"][0]["widgets"][0])
            opened.assert_called_once_with([selected], cwd=str(Path(selected).parent))
        other = copy.deepcopy(project)
        other["pages"][0]["widgets"][0]["label"] = "Other"
        self.assertNotEqual(project_signature(other), project_signature(project))

    def test_focus_uses_one_confirmed_touch_and_shared_local_app_binding(self):
        project = layout()
        home = project["pages"][0]["widgets"]
        home[0]["action"] = {"type":"focus", "target":"Editor"}
        home[1]["source"] = {"type":"running", "target":"Editor"}
        self.assertEqual(required_bindings(validate_project(project)), {"Editor":"app"})
        path = check_binding("app", sys.executable)
        runtime, screen = StudioSession(project, {"Editor":path}), Screen(project)
        screen.mail = (command_id(0,0), COOKIE)
        with patch("studio_runtime.subprocess.Popen") as launch, patch("studio_runtime.focus_application") as focus:
            self.assertIsNone(runtime.poll(screen)[1])
            self.assertEqual(runtime.dispatch(runtime.poll(screen)[1]), "Focused · Button")
            focus.assert_called_once_with(path)
            self.assertIsNone(runtime.poll(screen)[1])
            focus.side_effect = OSError("No open window")
            with self.assertRaisesRegex(OSError,"No open window"):
                runtime.dispatch(home[0])
            with self.assertRaisesRegex(ValueError,"Choose an application"):
                StudioSession(project, {}).dispatch(home[0])
            launch.assert_not_called()

    def test_live_sources_nested_arrays_missing_and_utf8(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory) / "scores.json"
            data.write_text('{"team":[{"score":17}]}', encoding="utf-8")
            bindings = {"Game": check_binding("json", data)}
            self.assertEqual(_source_value({"type":"json", "target":"Game", "key":"team.0.score"},
                                           bindings, {}), "17")
            self.assertEqual(_source_value({"type":"json", "target":"Game", "key":"team.0.missing"},
                                           bindings, {}), "Field missing")
            data.write_text("before\nlast score 42\n", encoding="utf-8")
            self.assertEqual(_source_value({"type":"text", "target":"Game"}, bindings, {}), "last score 42")
            data.unlink()
            self.assertEqual(_source_value({"type":"text", "target":"Game"}, bindings, {}), "File unavailable")
        data = _lcd_text("测试"*100, 70)
        self.assertEqual(len(data), 40)
        self.assertEqual(data.rstrip(b"\0").decode("gb2312"), "测试测")

    def test_only_supported_actions_reach_the_companion(self):
        for typ, target in (("url", "file:///c:/app.exe"), ("url", "https://user:pass@example.com"),
                            ("app", r"C:\apps\code.exe"), ("focus", r"C:\apps\code.exe"), ("steam", "620 --args"),
                            ("discord", "https://discord.com.evil.invalid/channels/@me"),
                            ("page", "missing"), ("shell", "echo hello")):
            project = layout()
            project["pages"][0]["widgets"][0]["action"] = {"type": typ, "target": target}
            with self.subTest(action=typ, target=target), self.assertRaises(ValueError):
                validate_project(project)


if __name__ == "__main__":
    unittest.main()
