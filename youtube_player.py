"""Render the official YouTube iframe in a private browser owned by this widget."""
import io
import os
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image
from playwright.sync_api import TimeoutError as BrowserTimeout, sync_playwright

from widget_protocol import VIDEOS

HTML = b"""<!doctype html><meta charset=utf-8>
<meta name=referrer content=strict-origin-when-cross-origin>
<title>L99 YouTube player</title>
<style>*{box-sizing:border-box}body{margin:0;background:#000}iframe{display:block;border:0}</style>
<div id="yt"></div>
<script>
let player, failure = 0, ready = false;
function onYouTubeIframeAPIReady() {
  const query = new URLSearchParams(location.search);
  player = new YT.Player('yt', {width:320, height:208,
    videoId:query.get('v'),
    playerVars:{playsinline:1,origin:location.origin,start:Number(query.get('t')) || 0},
    events:{onReady:()=>{ready=true;},onError:e=>{failure=e.data;}}});
}
</script><script src="https://www.youtube.com/iframe_api"></script>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.split("?")[0] != "/player":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(HTML)))
        self.end_headers()
        self.wfile.write(HTML)

    def log_message(self, *_):
        pass


class PlaybackError(RuntimeError):
    def __init__(self, code):
        self.code = code
        super().__init__(f"YouTube returned player error {code}.")


class Player:
    def __init__(self):
        self.server = self.engine = self.browser = self.page = None
        self.index = None
        self.position = 0
        self.last_retry = None
        self.retries = 0

    def open(self, index, start=0):
        self.index, self.position = index, start
        self.last_retry, self.retries = None, 0
        try:
            self._load(start)
        except (BrowserTimeout, PlaybackError) as exc:
            if isinstance(exc, PlaybackError) and exc.code != 5:
                raise
            print(f"Retrying YouTube startup: {exc}", flush=True)
            self._load(start)

    def _load(self, start):
        self.close()
        try:
            self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            threading.Thread(target=self.server.serve_forever, daemon=True).start()
            self.engine = sync_playwright().start()
            if os.name == "nt":
                paths = [Path(os.environ["ProgramFiles(x86)"]) / "Microsoft/Edge/Application/msedge.exe",
                         Path(os.environ["ProgramFiles"]) / "Google/Chrome/Application/chrome.exe"]
            else:
                paths = [Path(self.engine.chromium.executable_path)]
                paths.extend(Path(p) for name in ("google-chrome", "chromium", "chromium-browser")
                             if (p := shutil.which(name)))
            browser = next((p for p in paths if p.is_file()), None)
            if browser is None:
                raise OSError("Install a Chromium browser for the YouTube player.")
            self.browser = self.engine.chromium.launch(executable_path=str(browser), headless=True,
                                                       args=["--disable-accelerated-video-decode"],
                                                       chromium_sandbox=True, ignore_default_args=["--mute-audio"])
            self.page = self.browser.new_page(viewport={"width": 320, "height": 208})
            self.page.goto(f"http://127.0.0.1:{self.server.server_port}/player?v={VIDEOS[self.index][1]}&t={int(start)}",
                           wait_until="domcontentloaded", timeout=18000)
            self.page.wait_for_function("ready || failure", timeout=18000)
            self.check()
            # A real touch on the LCD selects the video. Forward it to the player's Play button.
            if self.page.evaluate("player.getPlayerState()") != 1:
                self.page.mouse.click(160, 104)
                self.page.evaluate("player.playVideo()")
            started = "failure || (player.getPlayerState()===1 && player.getCurrentTime()>0)"
            try:
                self.page.wait_for_function(started, timeout=8000)
            except BrowserTimeout:
                state = self.page.evaluate("player.getPlayerState()")
                print(f"The embed is ready, with player state {state}. Requesting playback.", flush=True)
                self.page.evaluate("player.playVideo()")
                self.page.wait_for_function(started, timeout=15000)
            self.check()
        except BaseException:
            self.close()
            raise

    def check(self):
        error = self.page.evaluate("failure")
        if error:
            raise PlaybackError(error)

    def time(self):
        self.position = self.page.evaluate("player.getCurrentTime()")
        return self.position

    def frame(self):
        try:
            self.check()
        except PlaybackError as exc:
            if exc.code != 5:
                raise
            if self.last_retry is None or self.position > self.last_retry + 30:
                self.retries = 0
            if self.retries >= 2:
                raise
            self.retries += 1
            self.last_retry = self.position
            print(f"Reopening the YouTube player at {self.position:.1f}s after error 5.", flush=True)
            self._load(self.position)
        return Image.open(io.BytesIO(self.page.screenshot(type="png", timeout=5000))).convert("L")

    def toggle(self):
        return self.set_playing(not self.page.evaluate("player.getPlayerState()===1"))

    def set_playing(self, playing):
        if not playing and self.page.evaluate("player.getPlayerState()") == 0:
            return "Paused"
        self.page.evaluate("player.playVideo()" if playing else "player.pauseVideo()")
        self.page.wait_for_function("failure || player.getPlayerState() === " + ("1" if playing else "2"),
                                    timeout=6000)
        self.check()
        return "Playing" if playing else "Paused"

    def close(self):
        try:
            if self.browser:
                self.browser.close()
        finally:
            try:
                if self.engine:
                    self.engine.stop()
            finally:
                if self.server:
                    self.server.shutdown()
                    self.server.server_close()
                self.server = self.engine = self.browser = self.page = None
