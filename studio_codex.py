"""Read the local Codex status feed and select the thread rows shown on an L99 page."""
import json
from pathlib import Path
import re
import sys
import time


BINDING = "Codex status"
ROWS = 3
_FIELDS = frozenset({"summary"} | {f"threads.{i}.{key}" for i in range(ROWS) for key in ("name", "status")})
_MAX_FEED_BYTES = 512 * 1024
_ATTENTION = {"Awaiting input", "Awaiting approval"}
_NAVIGATION = {"codex.threads.next": 1, "codex.threads.previous": -1}
_THREAD_ID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")


def thread_slot(target):
    match = re.fullmatch(r"codex\.threads\.open\.([0-2])", target)
    return int(match[1]) if match else None


def valid_thread_id(thread_id):
    return isinstance(thread_id, str) and _THREAD_ID.fullmatch(thread_id) is not None


def is_current(feed, now=None):
    return bool(feed and feed["online"]
                and (time.time() if now is None else now)-feed["updatedAt"] <= 45)


def is_codex_source(source):
    return (source.get("type") == "json" and source.get("target") == BINDING
            and source.get("key") in _FIELDS)


def _row_text(value):
    if not isinstance(value, str):
        return ""
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        # JSON strings can contain unpaired surrogates, which cannot be sent to the preview as UTF-8.
        return ""
    return value


def read_feed(path):
    """Return only dashboard metadata. None means unbound and {} means unreadable or invalid."""
    if path is None:
        return None
    try:
        with Path(path).open("rb") as stream:
            content = stream.read(_MAX_FEED_BYTES + 1)
        if len(content) > _MAX_FEED_BYTES:
            return {}
        data = json.loads(content.decode("utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return {}
    if not isinstance(data, dict):
        return {}
    stamp = data.get("updatedAt")
    if (type(data.get("version")) not in (int, float) or data["version"] != 1
            or type(data.get("online")) is not bool or not isinstance(data.get("threads"), list)
            or type(stamp) not in (int, float) or not -sys.float_info.max <= stamp <= sys.float_info.max):
        return {}
    threads = []
    for item in data["threads"]:
        row = item if isinstance(item, dict) else {}
        thread = {key: _row_text(row.get(key)) for key in ("name", "status")}
        if valid_thread_id(row.get("id")):
            thread["id"] = row["id"]
        threads.append(thread)
    return {"version": 1, "online": data["online"], "updatedAt": stamp, "threads": threads}


class CodexPager:
    def __init__(self):
        self.page = 0
        self.pages = None
        self.visible = []
        self._order = []
        self._compact = False

    def navigate(self, event):
        step = _NAVIGATION.get(event)
        if not step:
            return False
        self.page = max(0, self.page + step)
        if self.pages is not None:
            self.page = min(self.page, self.pages - 1)
        self._compact = True
        return True

    def fields(self, feed, now=None, *, selectable=False):
        if feed is None:
            message = "Choose Codex feed"
        elif not feed:
            message = "Invalid feed"
        elif not feed["online"]:
            message = "Codex offline"
        elif (time.time() if now is None else now) - feed["updatedAt"] > 45:
            message = "Feed stopped"
        elif not feed["threads"]:
            message = "No threads"
        else:
            message = None
        if message:
            self.pages = 1
            self.page = 0
            self.visible = []
            self._order = []
            return {"summary": message}

        rows = feed["threads"]
        if selectable and all(row.get("id") for row in rows):
            # Keep a thread in the same row as its status changes. Newly seen
            # threads are appended, and removed ones leave an empty row.
            current = {row["id"]: row for row in rows}
            known = set(self._order)
            self._order.extend(thread_id for thread_id in current if thread_id not in known)
            if self._compact:
                self._order = [thread_id for thread_id in self._order if thread_id in current]
            self._compact = False
            rows = [current.get(thread_id, {"name": "", "status": ""}) for thread_id in self._order]
        self.pages = (len(rows) + ROWS - 1) // ROWS
        self.page = min(self.page, self.pages - 1)
        attention = sum(row["status"] in _ATTENTION for row in rows)
        verb = "needs" if attention == 1 else "need"
        values = {"summary": f"{self.page + 1}/{self.pages} · {attention} {verb} attention"}
        start = self.page * ROWS
        self.visible = rows[start:start + ROWS]
        for slot, row in enumerate(self.visible):
            for key in ("name", "status"):
                values[f"threads.{slot}.{key}"] = row[key]
        return values
