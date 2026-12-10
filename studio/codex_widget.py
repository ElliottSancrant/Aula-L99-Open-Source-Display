"""Windows companion for the L99 Codex dashboard, onboard mixer and Notepad."""
import argparse
import struct
import time
from collections import Counter

import widget_host as host
import thread_layout as layout
from codex_threads import CodexProxy, snapshot
from wsproto.utilities import ProtocolError


def fields(rows, page, online=True):
    pages = max(1, (len(rows)+layout.ROWS-1)//layout.ROWS)
    page = max(0, min(page, pages-1))
    output = {}
    names = Counter(r.name for r in rows)
    for i in range(layout.ROWS):
        n = page*layout.ROWS+i
        title, tid, state = "", "", ""
        if n < len(rows):
            row = rows[n]
            title, tid = row.name, row.id
            if names[title] > 1:
                title += " #" + tid[-4:]
            state = row.state if online else "Offline"
        addr = layout.row_address(i)
        output[addr] = layout.title_lines(title, tid)
        output[addr+2*layout.WORDS] = layout.STATES.index(state).to_bytes(2,"big")
    footer = f"{page+1}/{pages}    {time.strftime('%H:%M')}" if rows else "No threads"
    attention = sum(r.state in ("Awaiting input","Awaiting approval") for r in rows)
    if attention:
        footer = f"{page+1}/{pages}  {attention} need{'s' if attention == 1 else ''} attention"
    if not online:
        footer = "Codex offline"
    output[layout.FOOTER] = footer.encode("ascii")[:23].ljust(24,b"\0")
    return page, output


def update_fields(screen, desired, sent, unchecked, *, verify=True):
    parts = {}
    for address, value in desired.items():
        for offset in range(0, len(value), layout.WORDS*2):
            parts[address+offset//2] = value[offset:offset+layout.WORDS*2]

    # Read at most one still-relevant field from an earlier USB session.
    # Keep all reads ahead of this session's display writes.
    if verify:
        address = next((a for a in unchecked if sent.get(a) == parts.get(a)), None)
        if address is not None:
            expected = parts[address]
            if screen.read(address,len(expected)//2) != expected:
                print(f"Retrying mismatched display field 0x{address:04x}.", flush=True)
                del sent[address]
            del unchecked[address]

    for address, part in parts.items():
        if sent.get(address) == part:
            continue
        screen.send(struct.pack(">BH",0x10,address)+part)
        sent[address] = part
        unchecked[address] = None


class TouchMailbox:
    def __init__(self):
        self.clearing = None

    def sample(self, screen, native_page):
        if native_page not in (host.HOME, layout.PAGE):
            self.clearing = None
            return False, None, False
        cmd, cookie, _, signature = struct.unpack(">HHHH", screen.read(host.COMMAND, 4))
        dashboard = native_page == layout.PAGE and signature == layout.SIGNATURE
        valid = ((dashboard and cmd in (layout.OPEN, layout.NEXT, layout.PREVIOUS))
                 or (native_page == host.HOME and cmd in (layout.LEAVE, host.NOTEPAD)))
        current = cmd if valid and cookie == host.COOKIE else None
        completed = self.clearing if current != self.clearing else None
        self.clearing = None
        if current is not None:
            # End this poll after the clear. Confirm it on the next mailbox
            # sample, before dispatching the action or redrawing the dashboard.
            host.serial_write(screen, host.COMMAND, bytes(4))
            self.clearing = current
        return dashboard, completed, current is not None


def serve():
    proxy = port = None
    rows, sent, unchecked = [], {}, {}
    page, visible, online = 0, False, False
    next_refresh = 0
    last_error = None
    source_error = None
    last_view = None
    last_native_page = None
    mailbox = TouchMailbox()
    try:
        while True:
            if visible and time.monotonic() >= next_refresh:
                try:
                    if proxy is None:
                        proxy = CodexProxy()
                    rows = snapshot(proxy)
                    if not online:
                        print(f"Codex online, {len(rows)} threads.", flush=True)
                    online, source_error = True, None
                except (OSError, ProtocolError, ValueError, KeyError) as exc:
                    if proxy:
                        proxy.close()
                    proxy, online = None, False
                    if str(exc) != source_error:
                        print(f"Codex unavailable: {exc}", flush=True)
                        source_error = str(exc)
                next_refresh = time.monotonic()+(3 if online else 8)
            launch = False
            try:
                if port is None:
                    # The L99 bulk transfers in both factory app captures use
                    # SET_CONTROL_LINE_STATE(0) with DTR and RTS deasserted.
                    port = host.connect(terminal_ready=False)
                with port:
                    screen = host.PacedScreen(port)
                    native_page = screen.page()
                    if native_page != last_native_page:
                        print(f"Native LCD page {native_page}.", flush=True)
                        last_native_page = native_page
                    on_widget, cmd, clearing = mailbox.sample(screen, native_page)
                    entering = on_widget and not visible
                    launch = cmd == host.NOTEPAD
                    if entering or cmd == layout.OPEN:
                        page = 0
                    if on_widget and cmd in (layout.OPEN, layout.PREVIOUS, layout.NEXT):
                        action = {layout.OPEN:"Open", layout.PREVIOUS:"Previous", layout.NEXT:"Next"}[cmd]
                        print(f"LCD touch: {action}.", flush=True)
                        if cmd == layout.NEXT:
                            page += 1
                        elif cmd == layout.PREVIOUS:
                            page -= 1
                    if entering:
                        next_refresh = 0
                        sent.clear()
                        unchecked.clear()
                        last_view = None
                    elif on_widget and not clearing:
                        page, data = fields(rows,page,online)
                        update_fields(screen,data,sent,unchecked,verify=cmd is None)
                        visible_rows = rows[page*layout.ROWS:(page+1)*layout.ROWS]
                        view = (page, online, tuple((r.id,r.name,r.state) for r in visible_rows))
                        progress = (view, not unchecked)
                        if progress != last_view:
                            states = ", ".join(r.state if online else "Offline" for r in visible_rows)
                            delivery = "sent" if unchecked else "verified"
                            print(f"LCD {delivery} page {page+1}, {len(visible_rows)} threads ({states}).", flush=True)
                            last_view = progress
                    if on_widget != visible:
                        print("Codex dashboard " + ("open." if on_widget else "closed."), flush=True)
                        if not on_widget and proxy:
                            proxy.close()
                            proxy = None
                    visible = on_widget
                if last_error is not None:
                    print("Keyboard reconnected.",flush=True)
                last_error = None
            except OSError as exc:
                if port is not None and port.is_open:
                    port.close()
                port, visible = None, False
                mailbox.clearing = last_native_page = None
                sent.clear()
                unchecked.clear()
                detail = " ".join([str(exc), *getattr(exc, "__notes__", ())])
                if detail != last_error:
                    print(f"Waiting for keyboard: {detail}",flush=True)
                    last_error = detail
            if launch:
                try:
                    host.open_notepad()
                except OSError as exc:
                    print(f"Could not open Notepad: {exc}",flush=True)
            time.sleep(2)
    finally:
        if port is not None and port.is_open:
            port.close()
        if proxy:
            proxy.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-source", action="store_true", help="Check the local Codex source without using USB.")
    args = parser.parse_args()
    if args.check_source:
        from contextlib import closing
        with closing(CodexProxy()) as proxy:
            rows = snapshot(proxy)
            print(f"{len(rows)} threads. States {dict(Counter(r.state for r in rows))}.")
    else:
        print("L99 Codex companion started.", flush=True)
        serve()
