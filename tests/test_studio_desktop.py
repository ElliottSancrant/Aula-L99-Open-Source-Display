"""Exercise the local desktop API with isolated storage and no desktop/device actions."""
import copy
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import tempfile
import threading
import unittest
from unittest.mock import patch

from l99_studio import BUILD_FORMAT, DESKTOP_API_VERSION, Handler, Studio, main
from studio_desktop import IMAGE, file_hash, resource_tool_from_zip, stage_editor, vendor_manifest
from studio_model import project_digest


class DesktopApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(self.server.server_close)
        self.server.studio = Studio(self.home)
        self.server.token = secrets.token_urlsafe(32)
        self.server.address = f"127.0.0.1:{self.server.server_port}"
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval":.02}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.studio.stop_worker)
        self.offline = patch("l99_studio.devices", return_value={"connected":False, "label":"Offline"})
        self.offline.start()
        self.addCleanup(self.offline.stop)
        self.startfile = patch("l99_studio.os.startfile", create=True)
        self.startfile_mock = self.startfile.start()
        self.addCleanup(self.startfile.stop)
        editor = patch("l99_studio.launch_editor", create=True, return_value=4294967294)
        self.launch = editor.start()
        self.addCleanup(editor.stop)
        self.cookie = ""

    def request(self, method, path, data=None, **overrides):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=30)
        try:
            headers = {"Origin": f"http://{self.server.address}", "X-L99-Studio":"1",
                       "Content-Type":"application/json", "Cookie":self.cookie, **overrides}
            body = json.dumps(data, ensure_ascii=False).encode() if data is not None else None
            conn.request(method, path, body=body, headers=headers)
            response = conn.getresponse()
            raw = response.read()
            return response.status, dict(response.getheaders()), json.loads(raw) if raw else None
        finally:
            conn.close()

    def login(self):
        code, headers, _ = self.request("GET", "/?launch="+self.server.token)
        self.assertEqual(code, 303)
        self.cookie = headers["Set-Cookie"].split(";", 1)[0]

    def post(self, name, data, code=200):
        status, _, body = self.request("POST", "/api/"+name, data)
        self.assertEqual(status, code, body)
        return body

    def test_old_cached_image_requires_rebuilding_for_the_same_project(self):
        self.login()
        studio = self.server.studio
        studio.image.parent.mkdir(parents=True)
        studio.image.write_bytes(b"old compiled image")
        studio.settings["build"] = {"projectDigest": studio.digest}
        self.assertFalse(self.request("GET", "/api/state")[2]["build"]["ready"])
        if os.name == "nt":
            self.assertIn("Build", self.post("updater", {"project":studio.project}, 400)["error"])
            self.launch.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows desktop launcher")
    def test_opening_a_new_copy_with_an_older_running_session(self):
        self.assertEqual(self.server.studio.state()["desktopApiVersion"], DESKTOP_API_VERSION)
        session = self.home / "session.json"
        url = f"http://{self.server.address}/?launch={self.server.token}"
        with (patch("sys.argv", ["l99_studio", "--data-dir", str(self.home)]),
              patch("l99_studio.single_instance", return_value=None),
              patch("ctypes.windll.user32.MessageBoxW") as notice,
              patch("l99_studio.webbrowser.open") as browser):
            session.write_text(json.dumps({"url":url}))
            notice.return_value = 7  # User already has their editor tab.
            main()
            notice.assert_called_once()
            browser.assert_not_called()
            notice.return_value = 6
            main()
            browser.assert_called_once_with(url)
            session.write_text(json.dumps({"url":url, "desktopApiVersion":DESKTOP_API_VERSION, "buildFormat":2}))
            notice.return_value = 7
            notice.reset_mock()
            main()
            notice.assert_called_once()
            session.write_text(json.dumps({"url":url, "desktopApiVersion":DESKTOP_API_VERSION,
                                           "buildFormat":BUILD_FORMAT}))
            notice.reset_mock()
            browser.reset_mock()
            main()
            notice.assert_not_called()
            browser.assert_called_once_with(url)

    def test_choose_executable_for_focus_opens_the_application_picker(self):
        import sys
        self.login()
        p = self.post("validate", {"project": self.server.studio.project})["project"]
        tile = next(w for w in p["pages"][0]["widgets"] if w["type"] == "button")
        tile["action"] = {"type":"focus", "target":"My editor"}
        with patch("l99_studio.choose_file", return_value=sys.executable) as picker:
            result = self.post("bind", {"project":p, "kind":"app", "target":"My editor"})
        picker.assert_called_once_with("Connect My editor", "Windows application", "*.exe")
        self.assertEqual(result["bindings"]["My editor"], Path(sys.executable).name)

    def test_state_save_reload_and_validation_at_the_http_boundary(self):
        self.assertEqual(self.request("GET", "/api/state")[0], 403)
        self.login()
        starter = self.request("GET", "/api/templates")[2]["starter"]
        project = copy.deepcopy(starter)
        project["name"] = "My portable project"
        saved = self.post("save", {"project":project})
        self.assertEqual(saved["project"]["name"], project["name"])
        broken = copy.deepcopy(project)
        broken["pages"][0]["widgets"][0]["w"] = 321
        self.assertIn("error", self.post("save", {"project":broken}, 400))
        status, _, _ = self.request("POST", "/api/save", {"project":starter}, Origin="https://example.org")
        self.assertEqual(status, 403)
        self.assertEqual(Studio(self.home).project, saved["project"])
        self.launch.assert_not_called()

    def test_codex_preview_is_scoped_to_saved_project_and_selected_metadata(self):
        self.assertEqual(self.request("GET", "/api/codex-preview")[0], 403)
        self.login()
        projects = self.request("GET", "/api/templates")[2]
        self.assertIsNone(self.request("GET", "/api/codex-preview")[2]["feed"])
        feed = self.home / "test-status.json"
        feed.write_text(json.dumps({"version": 1, "online": True, "updatedAt": 100001,
            "threads": [{"name": "Test task", "status": "Working", "localPath": "private"}],
            "extra": "private"}), encoding="utf-8")
        with patch("l99_studio.choose_file", return_value=str(feed)):
            saved = self.post("bind", {"project": projects["codex"], "target": "Codex status", "kind": "json"})
        status = self.request("GET", "/api/codex-preview")[2]
        self.assertEqual(status["projectDigest"], saved["projectDigest"])
        self.assertEqual(status["feed"]["threads"], [{"name": "Test task", "status": "Working"}])
        self.assertNotIn("private", json.dumps(status))
        self.post("save", {"project": projects["blank"]})
        self.assertIsNone(self.request("GET", "/api/codex-preview")[2]["feed"])

    def test_portable_projects_keep_file_connections_local_and_scoped(self):
        self.login()
        p = self.request("GET", "/api/templates")[2]["blank"]
        p["pages"][0]["widgets"].append({"id":"stats", "type":"value", "label":"Match",
                "x":0, "y":0, "w":200, "h":60, "source":{"type":"json","target":"Game","key":"score"}})
        chosen = self.home / "my-scores.json"
        chosen.write_text('{"score":3}', encoding="utf-8")
        with patch("l99_studio.choose_file", return_value=str(chosen)) as choose:
            bound = self.post("bind", {"project":p,"target":"Game","kind":"json", "path":"other.json"})
            choose.assert_called_once()
        self.assertEqual(bound["bindings"], {"Game":chosen.name})
        self.assertNotIn(str(chosen), json.dumps(bound["project"]))
        edit = copy.deepcopy(p)
        edit["pages"][0]["widgets"][0]["x"] = 8
        moved = self.post("save", {"project":edit, "baseProjectDigest":bound["projectDigest"]})
        self.assertEqual(moved["bindings"], {"Game":chosen.name})
        self.post("save", {"project":p, "baseProjectDigest":bound["projectDigest"]}, 400)
        changed = copy.deepcopy(p)
        changed["pages"][0]["widgets"][0]["source"]["key"] = "private"
        self.assertEqual(self.post("save", {"project":changed,"baseProjectDigest":moved["projectDigest"]})["bindings"], {})
        imported = copy.deepcopy(edit)
        imported["name"] = "Imported"
        self.assertEqual(self.post("save", {"project":imported})["bindings"], {})
        self.assertEqual(self.post("save", {"project":p})["bindings"], {"Game":chosen.name})
        renamed = copy.deepcopy(p)
        renamed["pages"][0]["widgets"][0]["source"]["target"] = "Scoreboard"
        carried = self.post("save", {"project":renamed,"baseProjectDigest":bound["projectDigest"]})
        self.assertEqual(carried["bindings"], {"Scoreboard":chosen.name})
        with patch("l99_studio.choose_file") as choose:
            self.post("bind", {"project":p,"target":"Game","kind":"app"}, 400)
            choose.assert_not_called()
        self.launch.assert_not_called()

    def test_adding_threads_page_keeps_existing_codex_feed(self):
        self.login()
        examples = self.request("GET", "/api/templates")[2]
        project = examples["blank"]
        threads = examples["codex"]["pages"][0]
        summary = copy.deepcopy(next(w for w in threads["widgets"] if w["id"] == "summary"))
        project["pages"][0]["widgets"].append(summary)
        feed = self.home / "codex-status.json"
        feed.write_text("{}", encoding="utf-8")
        with patch("l99_studio.choose_file", return_value=str(feed)):
            bound = self.post("bind", {"project": project, "kind": "json", "target": "Codex status"})
        project["pages"].append(threads)
        summary.update(textAlign="center", action={"type": "page", "target": threads["id"]})
        updated = self.post("save", {"project": project, "baseProjectDigest": bound["projectDigest"]})
        self.assertEqual(updated["bindings"], {"Codex status": feed.name})
        project["name"] = "Imported layout"
        self.assertEqual(self.post("save", {"project": project})["bindings"], {})

    def test_shared_executable_survives_trusted_open_focus_edits_on_same_button(self):
        import sys
        self.login()
        project = self.request("GET", "/api/templates")[2]["blank"]
        project["pages"][0]["widgets"] = [
            {"id":"switch", "type":"button", "label":"My editor", "x":16, "y":24, "w":130, "h":56,
             "action":{"type":"app", "target":"Editor"}},
            {"id":"status", "type":"value", "label":"Editor running", "x":16, "y":88, "w":130, "h":56,
             "source":{"type":"running", "target":"Editor"}}]
        with patch("l99_studio.choose_file", return_value=sys.executable):
            bound = self.post("bind", {"project":project, "kind":"app", "target":"Editor"})
        self.assertEqual(bound["bindings"], {"Editor":Path(sys.executable).name})
        self.assertNotIn(sys.executable, json.dumps(bound["project"]))
        button = project["pages"][0]["widgets"][0]
        button["label"] = "Go to editor"
        moved = self.post("save", {"project":project, "baseProjectDigest":bound["projectDigest"]})
        self.assertEqual(moved["bindings"], bound["bindings"])
        expected_path = str(Path(sys.executable).resolve(strict=True))
        for action in ("focus","app"):
            button["action"]["type"] = action
            # Use a new digest in both directions to exercise carry-over each time.
            button["label"] = action.title() + " my editor"
            moved = self.post("save", {"project":project, "baseProjectDigest":moved["projectDigest"]})
            self.assertEqual(moved["bindings"], bound["bindings"])
            restored = Studio(self.home)
            self.assertEqual(restored.settings["bindings"][moved["projectDigest"]]["Editor"], expected_path)
        imported = copy.deepcopy(project)
        imported["name"] = "Imported layout"
        self.assertEqual(self.post("save", {"project":imported})["bindings"], {})
        self.post("save", {"project":project})
        button["id"] = "replacement"
        replaced = self.post("save", {"project":project, "baseProjectDigest":moved["projectDigest"]})
        self.assertEqual(replaced["bindings"], {})

    @unittest.skipUnless(os.name == "nt", "Windows display recovery")
    def test_display_restart_requires_current_stall_and_resumes_on_cancellation(self):
        self.login()
        studio = self.server.studio
        started = threading.Event()
        def simulated_worker(project, bound, stop, report, emit, on_stall):
            on_stall("COM3")
            started.set()
            stop.wait(5)

        payload = {"confirmed": True, "port": "COM3"}
        with (patch("l99_studio.run_companion", simulated_worker),
              patch("widget_host.request_display_restart") as restart):
            self.post("restart-display", payload, 400)
            self.post("companion", {"project":studio.project, "enabled":True})
            self.assertTrue(started.wait(2))
            self.assertEqual(self.request("GET", "/api/status")[2]["companion"]["restartPort"], "COM3")
            self.post("restart-display", {"port":"COM3"}, 400)
            self.post("restart-display", dict(payload, port="COM9"), 400)
            with patch("l99_studio.editor_running", return_value=True):
                self.post("restart-display", payload, 400)
            restart.assert_not_called()
            started.clear()
            restart.side_effect = OSError("Cancelled")
            self.post("restart-display", payload, 400)
            restart.assert_called_once_with(expected_port="COM3")
            self.assertTrue(started.wait(2))
            restart.side_effect = None
            self.assertTrue(self.post("restart-display", payload)["companion"]["running"])
            stopped = self.post("companion", {"enabled":False})
            self.assertIsNone(stopped["companion"]["restartPort"])

    def test_companion_emits_local_events_and_keeps_installed_project_while_editing(self):
        self.login()
        p = self.request("GET", "/api/templates")[2]["blank"]
        entered, ended = threading.Event(), threading.Event()
        def simulated_worker(project, bound, stop, report, emit, on_stall):
            emit({"event":"Toggle score", "page":project["pages"][0]["id"], "widget":"score"})
            report("Connected")
            entered.set()
            stop.wait(5)
            ended.set()
        with patch("l99_studio.run_companion", simulated_worker):
            self.post("companion", {"project":p,"enabled":True})
            self.assertTrue(entered.wait(2))
            feed = self.home / "integrations" / "studio-events.jsonl"
            rows = [json.loads(line) for line in feed.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["event"], "Toggle score")
            self.assertEqual(rows[0]["projectDigest"], project_digest(p))
            changed = copy.deepcopy(p)
            changed["name"] = "Other layout"
            saved = self.post("save", {"project":changed})
            self.assertTrue(saved["companion"]["running"])
            self.assertEqual(saved["companion"]["projectDigest"], project_digest(p))
            self.assertEqual(saved["companion"]["projectName"], p["name"])
            self.assertFalse(ended.is_set())
            stopped = self.post("companion", {"enabled":False})
            self.assertFalse(stopped["companion"]["running"])
            self.assertTrue(ended.is_set())
        self.startfile_mock.assert_not_called()

    @unittest.skipUnless(os.name == "nt" and os.environ.get("L99_STUDIO_TEST_ARCHIVE"),
                         "set L99_STUDIO_TEST_ARCHIVE to the supported AULA ZIP on Windows")
    def test_real_archive_build_prepare_restore_and_stale_image_rejection(self):
        self.login()
        archive = Path(os.environ["L99_STUDIO_TEST_ARCHIVE"])
        with patch("l99_studio.choose_file", return_value=str(archive)):
            state = self.post("firmware", {})
        self.assertTrue(state["firmware"]["ready"])
        project = state["project"]
        build = self.post("build", {"project":project})["build"]
        self.assertTrue(build["ready"])
        self.assertEqual(build["projectDigest"], project_digest(project))
        # An older browser tab must never hand off a different tab's ready image.
        other_tab = copy.deepcopy(project)
        other_tab["name"] = "Different design from another tab"
        self.post("updater", {"project":other_tab}, 400)
        self.launch.assert_not_called()
        # Use only the files isolated in this test's temporary Studio installation.
        with patch("l99_studio.editor_folder",
                   side_effect=lambda saved, chosen, cache: resource_tool_from_zip(Path(chosen), cache)):
            self.post("updater", {"project":project, "projectDigest": build["projectDigest"]})
            self.assertEqual(self.launch.call_count, 1)
            folder = Path(self.launch.call_args.args[0])
            self.assertEqual(file_hash(folder / IMAGE), build["sha256"])
            expected = set(vendor_manifest()) | {IMAGE}
            actual = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
            self.assertEqual(expected, actual)
            with patch("l99_studio.editor_running", return_value=True):
                self.post("updater", {"project":project}, 400)
                self.post("restore", {}, 400)
                self.post("companion", {"project":project,"enabled":True}, 400)
            self.assertEqual(self.launch.call_count, 1)
            self.post("restore", {})
            restored = Path(self.launch.call_args.args[0])
            self.assertEqual(file_hash(restored / IMAGE), file_hash(self.server.studio.stock))
            changed = copy.deepcopy(project)
            changed["name"] = "My new layout"
            self.assertFalse(self.post("save", {"project":changed})["build"]["ready"])
            self.post("updater", {"project":project, "projectDigest": build["projectDigest"]}, 400)
            self.assertEqual(self.launch.call_count, 2)

            # Detect unexpected sidecar files even if a valid deployment was staged previously.
            (folder / "extra.bin").write_bytes(b"example")
            editor = self.home / "vendor" / "resource-editor-1.31"
            fresh = stage_editor(editor, self.home / "builds" / build["projectDigest"] / IMAGE,
                                 build["sha256"], self.home / "deployments")
            self.assertNotEqual(fresh, folder)
            self.assertTrue((folder / "extra.bin").is_file())
            self.assertEqual({p.relative_to(fresh).as_posix() for p in fresh.rglob("*") if p.is_file()}, expected)


if __name__ == "__main__":
    unittest.main()
