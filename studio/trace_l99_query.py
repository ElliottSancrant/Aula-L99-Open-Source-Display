"""Trace one L99 page query on Ubuntu. Run from the extracted kit as the desktop user."""
import argparse
import os
import subprocess
import sys
from pathlib import Path

# The isolated system interpreter only reads the monitor and emits matching headers.
MONITOR = r'''
import select, struct, sys, time
bus, device = map(int, sys.argv[1:])
header = struct.Struct("=QcBBBH2xqiiII8x")
with open(f"/dev/usbmon{bus}", "rb", buffering=0) as stream:
    print("READY", flush=True)
    deadline = time.monotonic() + 10
    while (left := deadline - time.monotonic()) > 0:
        if not select.select([stream], [], [], left)[0]:
            break
        event = stream.read(header.size)
        if len(event) != header.size:
            sys.exit("Incomplete usbmon event header.")
        tag, kind, transfer, ep, address, event_bus, sec, usec, status, size, captured = header.unpack(event)
        # The read ABI places captured bytes after the 48-byte header. Consume
        # them to reach the next header. Only metadata goes to standard output.
        while captured:
            chunk = stream.read(min(captured, 65536))
            if not chunk:
                sys.exit("Incomplete usbmon event data.")
            captured -= len(chunk)
        if (event_bus, address, transfer) != (bus, device, 3):
            continue
        incoming = bool(ep & 128)
        if incoming and (kind == b"S" or (not size and not status)):
            continue
        pipe = "Bi" if incoming else "Bo"
        print(f"{sec*1000000+usec} {kind.decode('ascii')} {pipe}:{bus}:{device}:{ep & 15} status={status} bytes={size}", flush=True)
'''


def query(port):
    from touch_cards import PAGE, crc16
    port.timeout = 2
    port.open()
    body = b"\x03" + PAGE.to_bytes(2, "big") + b"\x00\x01"
    packet = b"\x5a\xa5\x07" + body + crc16(body).to_bytes(2, "little")
    print(f"Accepted by Linux: {os.write(port.fileno(), packet)}/{len(packet)} bytes", flush=True)
    print(f"Reply: {port.read(64).hex() or 'none'}", flush=True)
    print(f"Outgoing queue estimate: {port.out_waiting}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query-only", action="store_true", help="send one page query without a USB capture")
    args = parser.parse_args()
    if sys.platform != "linux" or os.geteuid() == 0:
        sys.exit("Run this on Ubuntu as your normal desktop user.")
    from usb_touch_check import connect

    port = connect(terminal_ready=True)
    if args.query_only:
        try:
            query(port)
        finally:
            port.close()
        return
    tty = Path(port.port).name
    interface = (Path("/sys/class/tty") / tty / "device").resolve(strict=True)
    device = next((p for p in (interface, *interface.parents) if (p / "idVendor").is_file()), None)
    if device is None or [(device / k).read_text().strip().lower() for k in ("idVendor", "idProduct")] != ["eeef", "268a"]:
        sys.exit("Could not match the serial port to the L99 USB display.")
    bus, addr = (int((device / k).read_text()) for k in ("busnum", "devnum"))
    print(f"L99 on USB {device.name}, bus {bus}, device {addr}.", flush=True)
    for key in ("control", "runtime_status"):
        attr = device / "power" / key
        if attr.is_file():
            print(f"power/{key}: {attr.read_text().strip()}", flush=True)
    node = Path(f"/dev/usbmon{bus}")
    if not node.exists():
        subprocess.run(["sudo", "modprobe", "usbmon"], check=True)
    if not node.is_char_device():
        sys.exit(f"{node} is unavailable. The page query was not sent.")
    cmd = ["/usr/bin/python3", "-I", "-S", "-u", "-c", MONITOR, str(bus), str(addr)]
    if not os.access(node, os.R_OK):
        cmd.insert(0, "sudo")
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True) as monitor:
        if monitor.stdout.readline().strip() != "READY":
            sys.exit(f"Could not start capture on {node}. The page query was not sent.")
        try:
            query(port)
        finally:
            # Keep the tty open until monitoring ends so close cannot cancel the probe.
            try:
                events, _ = monitor.communicate()
                print("USB events (microseconds, S=submit, C=complete, E=error):", flush=True)
                print(events.rstrip() or "(no matching bulk events)", flush=True)
                if monitor.returncode not in (0, 124):
                    print(f"Monitor exited with status {monitor.returncode}.", flush=True)
            finally:
                port.close()


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
