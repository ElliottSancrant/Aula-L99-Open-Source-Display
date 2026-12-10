"""Compare the dashboard's USB field transfers while the factory Calculator is visible."""
import time
import struct

import widget_host as host
import thread_layout as layout
from codex_threads import ThreadRow
from codex_widget import fields, update_fields


def run():
    rows = [ThreadRow(str(i), f"Comparison thread {i+1} running on the host", "Done") for i in range(6)]
    _, initial = fields(rows, 0)
    saved, sent, unchecked = {}, {}, {}
    port = host.connect(True)
    phase = "saving temporary RAM"
    try:
        # The only temporary data writes are the same addresses as the installed dashboard.
        for addr, data in initial.items():
            with port:
                screen = host.PacedScreen(port)
                for offset in range(0, len(data), 2*layout.WORDS):
                    word = addr+offset//2
                    saved[word] = screen.read(word,min(2*layout.WORDS,len(data)-offset)//2)
        phase = "opening factory Calculator"
        with port:
            screen = host.PacedScreen(port)
            original = screen.page()
            screen.navigate(22)
            last_value = screen.read(0x0218,8)
        print("Factory Calculator ready. Testing dashboard RAM transfers offscreen.", flush=True)
        start = time.monotonic()
        changes = polls = page = 0
        while True:
            elapsed = time.monotonic()-start
            with port:
                screen = host.PacedScreen(port)
                phase = "sampling Calculator"
                value = screen.read(0x0218,8)
                changed = value != last_value
                if changed:
                    changes += 1
                    last_value = value
                    page = 1-page
                state = "Working" if int(elapsed//8)%2 == 0 else "Thinking"
                rows[0] = ThreadRow(rows[0].id,rows[0].name,state)
                _, data = fields(rows,page)
                phase = "transferring dashboard fields"
                update_fields(screen,data,sent,unchecked,verify=not changed)
                polls += 1
            if changed or polls == 1 or polls%15 == 0:
                print(f"{elapsed:.0f}s, {polls} polls, {changes} Calculator changes, "
                      f"{len(unchecked)} fields awaiting readback.",flush=True)
            if elapsed >= 360 or (elapsed >= 180 and changes >= 10 and not unchecked):
                break
            time.sleep(2)
        phase = "restoring temporary RAM"
        with port:
            screen = host.PacedScreen(port)
            for address, value in saved.items():
                screen.send(struct.pack(">BH",0x10,address)+value)
                if screen.read(address,len(value)//2) != value:
                    raise OSError(f"Restore failed at {address:#06x}")
            if screen.page()==22:
                screen.navigate(original)
        print(f"Comparison finished, {polls} polls and {changes} observed Calculator changes.",flush=True)
    except OSError as exc:
        print(f"Stopped while {phase}: {type(exc).__name__}: {exc}", flush=True)
        raise


if __name__=="__main__":
    run()
