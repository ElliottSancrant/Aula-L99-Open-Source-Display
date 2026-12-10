"""Read thread names and lifecycle metadata from the current user's Codex daemon."""
import contextlib
import json
import os
from pathlib import Path
import queue
import shutil
import sqlite3
import subprocess
import threading
import time
from dataclasses import dataclass

from wsproto import ConnectionType, WSConnection
from wsproto.events import AcceptConnection, CloseConnection, Ping, Request, TextMessage


def codex_binary():
    if path := shutil.which("codex.exe"):
        return path
    if os.name == "nt":
        root = Path(os.environ["APPDATA"]) / "npm/node_modules/@openai/codex"
        found = list(root.glob("node_modules/@openai/codex-*/vendor/*/bin/codex.exe"))
        if len(found) == 1:
            return str(found[0])
    if path := shutil.which("codex"):
        return path
    raise OSError("Codex CLI unavailable")


class CodexProxy:
    """A read-only JSON-RPC client for the already running local app server."""
    def __init__(self):
        self.ws = WSConnection(ConnectionType.CLIENT)
        self.incoming = queue.Queue(maxsize=32)
        self.stopping = threading.Event()
        self.events = iter(())
        self.seq = 0
        self.process = subprocess.Popen([codex_binary(), "app-server", "proxy"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        threading.Thread(target=self._pump, daemon=True).start()
        try:
            self._send(Request(host="localhost", target="/"))
            if not isinstance(self._event(time.monotonic()+5), AcceptConnection):
                raise OSError("Codex proxy declined the connection")
            self.call("initialize", {"clientInfo": {"name": "l99_status", "version": "1.0"}})
            self._send(TextMessage(data='{"method":"initialized"}'))
        except BaseException:
            self.close()
            raise

    def _pump(self):
        try:
            while not self.stopping.is_set():
                data = self.process.stdout.read1(65536)
                while not self.stopping.is_set():
                    try:
                        self.incoming.put(data, timeout=0.25)
                        break
                    except queue.Full:
                        continue
                if not data:
                    return
        except (ValueError, OSError):
            pass

    def _send(self, event):
        self.process.stdin.write(self.ws.send(event))
        self.process.stdin.flush()

    def _event(self, deadline):
        while True:
            event = next(self.events, None)
            if event is not None:
                if isinstance(event, CloseConnection):
                    raise ConnectionError("Codex disconnected")
                if isinstance(event, Ping):
                    self._send(event.response())
                    continue
                return event
            try:
                data = self.incoming.get(timeout=max(0, deadline-time.monotonic()))
            except queue.Empty:
                raise TimeoutError("Codex did not reply") from None
            if not data:
                raise ConnectionError("Codex daemon unavailable")
            self.ws.receive_data(data)
            self.events = iter(self.ws.events())

    def call(self, method, params):
        self.seq += 1
        self._send(TextMessage(data=json.dumps({"id":self.seq, "method":method, "params":params})))
        deadline = time.monotonic()+8
        parts = []
        while time.monotonic() < deadline:
            event = self._event(deadline)
            if not isinstance(event, TextMessage):
                continue
            parts.append(event.data)
            if event.message_finished:
                msg = json.loads("".join(parts))
                parts.clear()
                if msg.get("id") != self.seq or "method" in msg:
                    continue
                if "error" in msg:
                    raise OSError(f"Codex {method} returned error {msg['error'].get('code')}")
                return msg["result"]
        raise TimeoutError("Codex did not reply")

    def close(self):
        self.stopping.set()
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait()
        self.process.stdin.close()
        self.process.stdout.close()


def local_db(name):
    root = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")
    return sqlite3.connect((root/name).resolve().as_uri()+"?mode=ro", uri=True, timeout=0.25)


@dataclass(frozen=True)
class ThreadRow:
    id: str
    name: str
    state: str


def unanswered_question(db, thread_id, turn_id):
    """Match the latest turn's async question slots to Codex's structured replies."""
    questions = db.execute("""
        SELECT item_id, json_array_length(item_json,'$.questions'), rollout_ordinal
        FROM thread_items WHERE thread_id=? AND turn_id=? AND item_type='agentMessage'
        AND json_extract(item_json,'$.delivery')='async'
        AND json_array_length(item_json,'$.questions')>0 ORDER BY rollout_ordinal
    """, (thread_id,turn_id)).fetchall()
    if not questions:
        return False
    pending = {(call,i) for call,count,_ in questions for i in range(count)}
    start, end = "<send_user_message_question_reply>", "</send_user_message_question_reply>"
    # Project just the reply identifiers. Question text and answers stay in SQLite.
    replies = db.execute("""
        WITH messages AS (
            SELECT trim(json_extract(item_json,'$.content[0].text'),char(9,10,13,32)) AS txt
            FROM thread_items WHERE thread_id=:thread AND rollout_ordinal>=:first AND item_type='userMessage'
        ), envelopes AS (
            SELECT substr(txt,length(:start)+1,length(txt)-length(:start)-length(:end)) AS body
            FROM messages WHERE substr(txt,1,length(:start))=:start AND substr(txt,-length(:end))=:end
        ), ids AS (
            SELECT json_extract(j.value,'$.questionItemId') AS id FROM envelopes,
            json_each(CASE WHEN json_valid(body) THEN body ELSE '[]' END) j WHERE j.type='object'
        ), valid AS (SELECT CASE WHEN json_valid(id) THEN id END AS key FROM ids)
        SELECT json_extract(key,'$[1]'), json_extract(key,'$[2]') FROM valid
        WHERE json_extract(key,'$[0]')='request_user_input_async'
    """, {"thread":thread_id,"first":questions[0][2],"start":start,"end":end})
    pending.difference_update(replies)
    return bool(pending)


def classify(runtime, turn, latest, goal, now):
    kind = runtime.get("type")
    flags = runtime.get("activeFlags", [])
    if "waitingOnUserInput" in flags:
        return "Awaiting input"
    if "waitingOnApproval" in flags:
        return "Awaiting approval"
    if kind == "systemError":
        return "Error"
    if goal == "blocked":
        return "Stalled"
    if kind == "active":
        if turn and turn[0] == "inProgress":
            if latest:
                activity, started, ended = latest
                if activity == "reasoning" and started and (ended is None or now-ended/1000 < 3):
                    return "Thinking"
                if ended is None and activity not in ("agentMessage", "reasoning", "userMessage"):
                    return "Working"
                heartbeat = (ended or started or 0) / 1000
            else:
                heartbeat = turn[1] or 0
            if heartbeat and now-heartbeat >= 600:
                return "Possibly stalled"
        return "Working"
    if goal == "paused":
        return "Paused"
    if turn:
        return {"completed":"Done", "interrupted":"Interrupted", "failed":"Error"}.get(turn[0], "Unknown")
    return "Idle" if kind == "idle" else "Unknown"


def snapshot(proxy):
    threads = {}
    cursor = None
    while True:
        result = proxy.call("thread/list", {"limit": 50, "archived": False, "cursor": cursor,
                                           "sortKey":"recency_at", "modelProviders":[]})
        for thread in result["data"]:
            threads[thread["id"]] = thread
        cursor = result.get("nextCursor")
        if not cursor:
            break
    rows = []
    now = time.time()
    # These metadata projections distinguish completed/interrupted turns and item types.
    # The widget never selects item contents, messages, tool arguments or reasoning text.
    with contextlib.ExitStack() as stack:
        def database(name):
            try:
                return stack.enter_context(contextlib.closing(local_db(name)))
            except sqlite3.Error:
                return None
        history = database("thread_history_1.sqlite")
        goals = database("goals_1.sqlite")
        for thread in threads.values():
            tid = thread["id"]
            turn = latest = goal = None
            waiting = False
            if history:
                try:
                    turn = history.execute("SELECT status, started_at, turn_id FROM thread_turns "
                        "WHERE thread_id=? ORDER BY rollout_ordinal DESC LIMIT 1", (tid,)).fetchone()
                    if turn and turn[0] not in ("interrupted", "failed"):
                        waiting = unanswered_question(history,tid,turn[2])
                    if turn and turn[0] == "inProgress" and thread["status"]["type"] == "active":
                        latest = history.execute("SELECT item_type, started_at_ms, completed_at_ms "
                            "FROM thread_items WHERE thread_id=? AND turn_id=? "
                            "ORDER BY rollout_ordinal DESC LIMIT 1", (tid, turn[2])).fetchone()
                except sqlite3.Error:
                    history = None
            if turn is None and history is None:
                recent = proxy.call("thread/turns/list", {"threadId":tid, "limit":1,
                                    "sortDirection":"desc", "itemsView":"notLoaded"})["data"]
                if recent:
                    item = recent[0]
                    turn = (item.get("status"), item.get("startedAt"), item["id"])
            if goals:
                try:
                    goal = goals.execute("SELECT status FROM thread_goals WHERE thread_id=?", (tid,)).fetchone()
                except sqlite3.Error:
                    goals = None
            state = "Awaiting input" if waiting else classify(thread["status"], turn, latest, goal[0] if goal else None, now)
            name = (thread.get("name") or "").strip() or f"Untitled {tid[-6:]}"
            rows.append(ThreadRow(tid, name, state))
    # thread/list is in recency order. Stable partition keeps active work on the first page.
    priority = {"Awaiting input":0, "Awaiting approval":0, "Stalled":1, "Possibly stalled":1,
                "Working":1, "Thinking":1}
    return sorted(rows, key=lambda r: priority.get(r.state,2))
