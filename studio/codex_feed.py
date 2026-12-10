"""Write a local thread-status feed for the L99 Studio Codex widgets."""
import argparse
import contextlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time


HERE = Path(__file__).resolve().parent
# Both dependencies are pure Python. The same offline bundle runs on Linux.
for wheel in ("h11-0.16.0-py3-none-any.whl", "wsproto-1.3.2-py3-none-any.whl"):
    sys.path.insert(0, str(HERE / "packaging" / "third_party" / wheel))

from wsproto.utilities import ProtocolError
from codex_threads import CodexProxy, snapshot


def write_feed(path, online, threads):
    data = {"version": 1, "online": online, "updatedAt": int(time.time()), "threads": threads}
    partial = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                         prefix=".codex-feed-", delete=False) as stream:
            partial = Path(stream.name)
            json.dump(data, stream, separators=(",", ":"))
            stream.write("\n")
        os.replace(partial, path)
    finally:
        if partial is not None:
            partial.unlink(missing_ok=True)


def close_proxy(proxy):
    if proxy is not None:
        with contextlib.suppress(OSError):
            proxy.close()


def run(path, once=False, stop=None):
    proxy = None
    rows = []
    state = None
    try:
        while stop is None or not stop.is_set():
            try:
                if proxy is None:
                    proxy = CodexProxy()
                source = proxy if stop is None else _InterruptibleCalls(proxy, stop)
                rows = [{"id": row.id, "name": row.name, "status": row.state} for row in snapshot(source)]
                online = True
            except (OSError, sqlite3.Error, ProtocolError, ValueError, KeyError, TypeError):
                close_proxy(proxy)
                proxy = None
                online = False
            if stop is not None and stop.is_set():
                break
            try:
                write_feed(path, online, rows)
                message = "Connected to Codex." if online else "Codex is offline. Open Codex CLI and keep it running."
            except OSError:
                message = "Could not write the feed. Extract the helper to a writable folder and close any file editor holding the feed."
                if once:
                    print(message, flush=True)
                    return 2
            if message != state:
                print(message, flush=True)
                state = message
            if once:
                return 0 if online else 1
            seconds = 3 if online else 8
            if stop is None:
                time.sleep(seconds)
            else:
                stop.wait(seconds)
    except KeyboardInterrupt:
        pass
    finally:
        close_proxy(proxy)
    with contextlib.suppress(OSError):
        write_feed(path, False, rows)
    print("Codex feed stopped.", flush=True)
    return 0


class _InterruptibleCalls:
    """A stop request need only wait for the current daemon RPC, even with many threads."""
    def __init__(self, proxy, stop):
        self.proxy = proxy
        self.stop = stop

    def call(self, method, params):
        if self.stop.is_set():
            raise InterruptedError("Feed stopped")
        return self.proxy.call(method, params)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="write one snapshot and exit")
    parser.add_argument("--output", type=Path, default=HERE / "Codex status.json",
                        help="path to the JSON feed (default: next to this script)")
    args = parser.parse_args()
    if not args.once:
        print("L99 Studio Codex feed. Keep this window open. Press Ctrl+C to stop.", flush=True)
    if os.name == "nt":
        from codex_feed_startup import worker
        return worker(args.output, run, once=args.once)
    return run(args.output, args.once)


if __name__ == "__main__":
    sys.exit(main())
