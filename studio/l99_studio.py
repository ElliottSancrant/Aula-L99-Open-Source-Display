"""L99 Studio desktop launcher and loopback-only editor service."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import mimetypes
import os
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import time
from urllib.parse import parse_qs, urlsplit
import webbrowser
import uuid

from build_layout import STOCK_HASH
from studio_codex import BINDING as CODEX_BINDING, is_codex_source
from studio_compiler import compile_project, read_factory_image
from studio_desktop import HERE, IMAGE, choose_file, editor_folder, editor_running, launch_editor, stage_editor
from studio_model import NATIVE, project_digest, required_bindings, validate_project
from studio_runtime import check_binding, run_companion
from studio_templates import templates


MAX_REQUEST = 24 * 1024 * 1024
WEB = HERE / "studio_web"
BUILD_FORMAT = 6
# Bump with incompatible changes to the editor/desktop contract.
DESKTOP_API_VERSION = 1


def atomic_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stage = Path(stream.name)
        try:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            stage.unlink(missing_ok=True)
            raise
    try:
        stage.replace(path)
    finally:
        stage.unlink(missing_ok=True)


def put_json(path, value):
    atomic_write(path, json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8"))


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def devices():
    from serial.tools.list_ports import comports
    from widget_host import is_bootloader
    ports = [p for p in comports() if (p.vid,p.pid) == (0xeeef,0x268a)]
    if len(ports) == 1:
        port = ports[0]
        label = "L99 bootloader" if is_bootloader(port) else "AULA L99"
        return {"connected":True, "label":f"{label} · {port.device}", "port":port.device}
    return {"connected":False,"label":"Multiple L99 displays" if ports else "No keyboard connected"}


class Studio:
    def __init__(self, home):
        self.home = home
        home.mkdir(parents=True, exist_ok=True)
        self.stock = home / "factory" / IMAGE
        self.settings_path = home / "settings.json"
        self.settings = read_json(self.settings_path, {})
        self.project = validate_project(read_json(home/"project.json", templates()["starter"]))
        self.digest = project_digest(self.project)
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.worker = None
        self.active_digest = ""
        self.active_name = ""
        self.message = "Stopped"
        self.stalled_port = None
        self.device = {"connected":False, "label":"Offline"}
        self.device_refresh = 0

    def state(self, *, refresh_device=True):
        if refresh_device and time.monotonic() >= self.device_refresh:
            try:
                self.device = devices()
            except OSError:
                self.device = {"connected":False, "label":"Display unavailable"}
            self.device_refresh = time.monotonic()+3
        built = self.settings.get("build", {})
        available = self.build_ready(built)
        local = self.settings.get("bindings", {}).get(self.digest, {})
        return {"desktopApiVersion":DESKTOP_API_VERSION, "buildFormat":BUILD_FORMAT,
                "project":self.project, "projectDigest":self.digest, "device":self.device,
                "firmware":{"ready":self.stock.is_file(), "name":self.settings.get("source", "")},
                "build":{**built, "ready":available},
                "companion":{"running":bool(self.worker and self.worker.is_alive()),
                             "restartPort":self.restart_port(),
                             "message":self.message, "projectDigest":self.active_digest, "projectName":self.active_name},
                "bindings":{k:Path(v).name for k,v in local.items()}, "stockApps":sorted(NATIVE)}

    @property
    def image(self):
        return self.home / "builds" / self.digest / IMAGE

    def build_ready(self, build):
        return (build.get("format") == BUILD_FORMAT and build.get("projectDigest") == self.digest
                and self.image.is_file())

    def save(self, raw, base_digest=None):
        p = validate_project(raw)
        digest = project_digest(p)
        if base_digest is not None and base_digest != self.digest:
            raise ValueError("Another Studio tab saved a different design. Export this draft before reloading.")
        if base_digest == self.digest and digest != self.digest:
            # Keep local file choices for the same consumers in a trusted edit.
            # Open and Focus on the same button use the same executable.
            def consumers(project):
                result = {}
                for page in project["pages"]:
                    for widget in page["widgets"]:
                        use = widget.get("source") or widget.get("action") or {}
                        kind = use.get("type")
                        if kind == "focus":
                            kind = "app"
                        if kind in ("app","running","json","text"):
                            result.setdefault(use["target"],set()).add((
                                page["id"],widget["id"],kind,use.get("key","")))
                return result
            previous, current = consumers(self.project), consumers(p)
            paths = self.settings.get("bindings", {})
            retained = {k:v for k,v in paths.get(self.digest,{}).items()
                        if k in current and current[k] == previous.get(k)}
            # Renaming a connection in the inspector preserves the file chosen
            # for exactly those widgets. A new or reassigned widget still binds explicitly.
            for name in current.keys() - previous.keys():
                for old in previous.keys() - current.keys():
                    if current[name] == previous[old] and old in paths.get(self.digest, {}):
                        retained[name] = paths[self.digest][old]
            old_fields = previous.get(CODEX_BINDING, set())
            new_fields = current.get(CODEX_BINDING, set())
            bound_feed = paths.get(self.digest, {}).get(CODEX_BINDING)
            if (bound_feed and old_fields and old_fields <= new_fields
                    and all(is_codex_source({"type": kind, "target": CODEX_BINDING, "key": key})
                            for _, _, kind, key in new_fields)):
                retained[CODEX_BINDING] = bound_feed
            if retained:
                destination = self.settings.setdefault("bindings",{}).setdefault(digest,{})
                for key,path in retained.items():
                    destination.setdefault(key,path)
                put_json(self.settings_path,self.settings)
        put_json(self.home/"project.json", p)
        self.project, self.digest = p, digest

    def pick_stock(self):
        path = choose_file("Open factory L99 screen resources", "AULA May 2026 ZIP or factory BIN", "*.zip;*.bin")
        if not path:
            raise ValueError("Factory file selection cancelled.")
        blob = read_factory_image(Path(path))
        atomic_write(self.stock, blob)
        self.settings["source"] = Path(path).name
        self.settings["archive"] = str(Path(path).resolve()) if Path(path).suffix.lower()==".zip" else ""
        put_json(self.settings_path, self.settings)

    def restart_port(self):
        if os.name == "nt" and self.worker and self.worker.is_alive() and self.active_digest == self.digest:
            return self.stalled_port
        return None

    def stop_worker(self):
        self.stop.set()
        if self.worker and self.worker.is_alive():
            self.worker.join(8)
            if self.worker.is_alive():
                raise ValueError("The display is finishing a USB operation. Try again in a few seconds.")
        self.worker = None
        last_stall, self.stalled_port = self.stalled_port, None
        self.active_digest, self.active_name, self.message = "", "", "Stopped"
        return last_stall

    def start_worker(self):
        if self.worker and self.worker.is_alive() and self.active_digest == self.digest:
            return
        self.stop_worker()
        bound = self.settings.get("bindings", {}).get(self.digest, {}).copy()
        self.stop = threading.Event()
        self.active_digest, self.message = self.digest, "Connecting to the display…"
        self.active_name = self.project["name"]
        project, event = self.project, self.stop

        def report(message):
            self.message = str(message)

        def stalled(port):
            self.stalled_port = port

        def publish(event):
            directory = self.home/"integrations"
            directory.mkdir(exist_ok=True)
            path = directory/"studio-events.jsonl"
            if path.is_file() and path.stat().st_size >= 4*1024*1024:
                path.replace(directory/"studio-events.previous.jsonl")
            row = {**event, "id":str(uuid.uuid4()), "timestamp":datetime.now(timezone.utc).isoformat(),
                   "project":project["name"], "projectDigest":self.active_digest}
            with path.open("a", encoding="utf-8", newline="\n") as stream:
                stream.write(json.dumps(row, ensure_ascii=False, separators=(",",":"))+"\n")

        def work():
            try:
                run_companion(project, bound, event, report, emit=publish, on_stall=stalled)
            except Exception as exc:
                logging.exception("Companion stopped")
                report(str(exc))
        self.worker = threading.Thread(target=work, name="L99 companion", daemon=True)
        self.worker.start()

    def command(self, action, data):
        if action == "validate":
            return {"project":validate_project(data.get("project"))}
        if ((action in ("updater","restore","restart-display") or (action=="companion" and data.get("enabled") is True))
                and editor_running(self.settings.get("updaterPid"), self.home/"deployments")):
            raise ValueError("The AULA updater is open. Finish verification and close it before continuing.")
        if action in {"save","build","bind"} or (action=="companion" and data.get("enabled") is True):
            self.save(data.get("project"), data.get("baseProjectDigest"))
        if action == "firmware":
            self.pick_stock()
        elif action == "build":
            if not self.stock.is_file():
                self.pick_stock()
            result = compile_project(self.project, self.stock, self.image.parent)
            self.settings["build"] = {**result,"projectDigest":self.digest,"format":BUILD_FORMAT}
            put_json(self.settings_path, self.settings)
        elif action == "bind":
            kind, key = data.get("kind"), data.get("target")
            if not isinstance(key,str) or required_bindings(self.project).get(key) != kind or kind not in ("app","text","json"):
                raise ValueError("Select a widget connection in this project.")
            filters = {"app":("Windows application","*.exe"), "json":("JSON data","*.json"),
                       "text":("Text or log file","*.txt;*.log;*.csv;*.text;*.*")}
            choice = choose_file(f"Connect {key}", *filters[kind])
            if not choice:
                raise ValueError("File selection cancelled.")
            path = check_binding(kind, choice)
            self.settings.setdefault("bindings", {}).setdefault(self.digest, {})[key] = str(path)
            put_json(self.settings_path, self.settings)
            if self.worker and self.worker.is_alive() and self.active_digest == self.digest:
                self.stop_worker()
                self.start_worker()
        elif action == "companion":
            if type(data.get("enabled")) is not bool:
                raise ValueError("Choose Start or Stop companion.")
            if data["enabled"]:
                self.start_worker()
            else:
                self.stop_worker()
        elif action == "restart-display":
            from widget_host import request_display_restart
            port = self.restart_port()
            if not port or data.get("port") != port or data.get("confirmed") is not True:
                raise ValueError("Confirm the current stalled display in Keyboard setup.")
            last_stall = self.stop_worker()
            try:
                if last_stall != port:
                    raise ValueError("The display status changed. Check the companion before retrying.")
                request_display_restart(expected_port=port)
            finally:
                # Declining Windows approval must also leave automatic retries active.
                self.start_worker()
        elif action == "events":
            if os.name != "nt":
                raise ValueError("The events folder is under the Studio data directory.")
            folder = self.home/"integrations"
            folder.mkdir(exist_ok=True)
            (folder/"studio-events.jsonl").touch(exist_ok=True)
            os.startfile(folder)
        elif action in ("updater","restore","folder"):
            if os.name != "nt":
                raise ValueError("Use the Windows edition for this operation.")
            built = self.settings.get("build", {})
            if action != "restore" and (project_digest(data.get("project")) != self.digest
                    or not self.build_ready(built)):
                raise ValueError("Build your current project first.")
            if action == "folder":
                os.startfile(self.image.parent)
            else:
                if action == "restore" and not self.stock.exists():
                    self.pick_stock()
                vendor = editor_folder(self.settings.get("editor"),self.settings.get("archive"),
                                       self.home/"vendor"/"resource-editor-1.31")
                path, sha = (self.stock, STOCK_HASH) if action == "restore" else (self.image, built["sha256"])
                folder = stage_editor(vendor, path, sha, self.home / "deployments")
                self.stop_worker()
                self.settings["editor"] = str(vendor)
                self.settings["updaterPid"] = launch_editor(folder)
                put_json(self.settings_path, self.settings)
        elif action not in ("save","firmware","quit"):
            raise ValueError("Unknown Studio action.")
        if action == "quit":
            self.stop_worker()
        return self.state(refresh_device=action != "quit")


class Handler(BaseHTTPRequestHandler):
    server_version = "L99Studio"

    def log_message(self, *args):
        pass  # Launch URLs carry a local session secret.

    def send_data(self, data, mime, status=200, headers=()):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; "
             "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; "
             "connect-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
        for name,value in headers:
            self.send_header(name,value)
        self.end_headers()
        self.wfile.write(data)

    def reply(self, data, status=200):
        self.send_data(json.dumps(data,ensure_ascii=False).encode(), "application/json; charset=utf-8", status)

    def authorized(self):
        key = f"l99_{self.server.server_port}="
        cookies = self.headers.get("Cookie", "").split(";")
        return any(x.strip().startswith(key) and secrets.compare_digest(x.strip()[len(key):], self.server.token)
                   for x in cookies)

    def correct_host(self):
        return self.headers.get("Host") == self.server.address

    def do_GET(self):
        if not self.correct_host():
            return self.reply({"error":"Invalid local host."}, 403)
        url = urlsplit(self.path)
        params = parse_qs(url.query)
        if url.path == "/" and "launch" in params and secrets.compare_digest(params["launch"][0],self.server.token):
            cookie = f"l99_{self.server.server_port}={self.server.token}; Path=/; HttpOnly; SameSite=Strict"
            return self.send_data(b"", "text/plain", 303, [("Location","/"), ("Set-Cookie",cookie)])
        if not self.authorized():
            return self.reply({"error":"Open L99 Studio from its desktop launcher."},403)
        if url.path in ("/api/state", "/api/status"):
            with self.server.studio.lock:
                info = self.server.studio.state()
                if url.path.endswith("/status"):
                    info.pop("project")
                return self.reply(info)
        if url.path == "/api/templates":
            return self.reply(templates())
        if url.path == "/api/codex-preview":
            from studio_codex import is_codex_source, read_feed
            studio = self.server.studio
            with studio.lock:
                digest = studio.digest
                uses_feed = any(is_codex_source(w.get("source", {}))
                                for page in studio.project["pages"] for w in page["widgets"])
                path = studio.settings.get("bindings", {}).get(digest, {}).get("Codex status") if uses_feed else None
            return self.reply({"projectDigest": digest, "feed": read_feed(path)})
        name = "index.html" if url.path == "/" else url.path.lstrip("/")
        path = (WEB / name).resolve()
        if name == "downloads/L99-Codex-Feed-Windows.zip" and not path.exists():
            # Installed releases ship this file. Source checkouts use the same offline packager.
            try:
                from tools.build_codex_feed import build_feed_zip
                return self.send_data(build_feed_zip(), "application/zip")
            except (ImportError, OSError, ValueError) as error:
                return self.reply({"error": f"Could not prepare the Codex feed helper: {error}"}, 503)
        if not path.is_relative_to(WEB.resolve()) or not path.is_file():
            return self.reply({"error":"File not found."},404)
        self.send_data(path.read_bytes(), mimetypes.guess_type(path.name)[0] or "application/octet-stream")

    def do_POST(self):
        if (not self.correct_host() or not self.authorized() or self.headers.get("X-L99-Studio") != "1"
                or self.headers.get("Origin") != f"http://{self.server.address}"):
            return self.reply({"error":"Use the local Studio window."},403)
        if not self.path.startswith("/api/") or self.headers.get_content_type() != "application/json":
            return self.reply({"error":"Expected a JSON Studio request."},400)
        try:
            length = int(self.headers.get("Content-Length",-1))
            if not 0 <= length <= MAX_REQUEST:
                return self.reply({"error":"Project exceeds the 24 MiB desktop limit."},413)
            body = json.loads(self.rfile.read(length))
            if not isinstance(body,dict):
                raise ValueError("Expected a project request.")
            action = self.path[5:]
            with self.server.studio.lock:
                result = self.server.studio.command(action, body)
            self.reply(result)
            if action == "quit":
                threading.Thread(target=self.server.shutdown,daemon=True).start()
        except (ValueError, OSError, KeyError, TypeError) as exc:
            self.reply({"error":str(exc)},400)
        except Exception:
            logging.exception("Studio command failed")
            self.reply({"error":"Studio could not complete this operation. See studio.log in the app data folder."},500)


def single_instance(home):
    lock = (home/"running.lock").open("a+b")
    lock.seek(0)
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:
        lock.close()
        return None
    return lock


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-browser",action="store_true")
    parser.add_argument("--data-dir",type=Path,default=Path(os.environ.get("LOCALAPPDATA",Path.home()))/"L99 Studio")
    args = parser.parse_args()
    home = args.data_dir.resolve()
    home.mkdir(parents=True,exist_ok=True)
    launch_file = home/"session.json"
    lock = single_instance(home)
    if lock is None:
        for _ in range(30):
            if launch_file.exists():
                break
            time.sleep(0.1)
        entry = read_json(launch_file,{})
        if not args.no_browser and entry.get("url","").startswith("http://127.0.0.1:"):
            if os.name == "nt" and (entry.get("desktopApiVersion") != DESKTOP_API_VERSION
                    or entry.get("buildFormat") != BUILD_FORMAT):
                import ctypes
                reopen = ctypes.windll.user32.MessageBoxW(None,
                    "Another version of L99 Studio is running. In its project menu, export any "
                    "unsaved design and choose Quit Studio. Then open this copy again.\n\n"
                    "Open a tab for the running version?",
                    "Restart L99 Studio to update", 0x24)
                if reopen != 6:  # IDYES
                    return
            webbrowser.open(entry["url"])
        return
    logging.basicConfig(filename=str(home/"studio.log"),level=logging.WARNING,
                        format="%(asctime)s %(levelname)s %(message)s")
    with lock, ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
        server.studio = Studio(home)
        server.token = secrets.token_urlsafe(32)
        server.address = f"127.0.0.1:{server.server_port}"
        url = f"http://{server.address}/?launch={server.token}"
        put_json(launch_file,{"url":url,"pid":os.getpid(),"desktopApiVersion":DESKTOP_API_VERSION,
                              "buildFormat":BUILD_FORMAT})
        try:
            if not args.no_browser:
                webbrowser.open(url)
            server.serve_forever(0.25)
        finally:
            server.studio.stop.set()
            launch_file.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        logging.exception("Startup failed")
        if os.name == "nt" and sys.stdout is None:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None,str(exc),"L99 Studio could not start",0x10)
        else:
            raise
