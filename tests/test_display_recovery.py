import itertools
import os
import struct
import subprocess
import unittest
from unittest.mock import MagicMock, Mock, call, patch

import serial
import widget_host as host
from studio_runtime import run_companion
from studio_templates import templates
from touch_cards import PAGE, Screen, crc16


def frame(body):
    return b"\x5a\xa5" + bytes([len(body) + 2]) + body + struct.pack("<H", crc16(body))


def page_reply(page):
    return frame(struct.pack(">BHHH", 3, PAGE, 1, page))


def serial_port(data=b"", fragment=64):
    port = MagicMock(port="COM3")
    port.write.side_effect = len
    buffer = bytearray(data)

    def read(size):
        piece = buffer[:min(size, fragment)]
        del buffer[:len(piece)]
        return bytes(piece)

    port.read.side_effect = read
    return port


class DisplayRecoveryTests(unittest.TestCase):
    def setUp(self):
        # Exercise the real packet reader and retry deadlines without wall-clock waits.
        clock = Mock()
        clock.monotonic.side_effect = (n / 100 for n in itertools.count())
        self.enterContext(patch("touch_cards.time", clock))
        self.enterContext(patch("widget_host.time", clock))

    def test_split_frames_and_delayed_reply_before_current_page(self):
        late = frame(struct.pack(">BHHH", 3, 0x600, 1, 42))
        port = serial_port(frame(b"\x10\xff") + late + page_reply(29), fragment=1)
        self.assertEqual(Screen(port).page(), 29)
        port.write.assert_called_once_with(frame(struct.pack(">BHH", 3, PAGE, 1)))

    def test_bad_crc_is_never_used_as_a_page(self):
        reply = bytearray(page_reply(1))
        reply[-1] ^= 1
        with self.assertRaisesRegex(OSError, "checksum"):
            Screen(serial_port(reply)).page()

    def test_short_write_does_not_wait_for_or_replay_a_reply(self):
        port = serial_port()
        port.write.side_effect = lambda data: len(data) - 1
        with self.assertRaises(serial.SerialTimeoutException):
            Screen(port).page()
        port.read.assert_not_called()
        self.assertEqual(port.write.call_count, 1)

    def run_polls(self, count, ports):
        stop = Mock()
        waits, messages, stalls = [], [], []
        stop.is_set.side_effect = lambda: len(waits) >= count
        stop.wait.side_effect = waits.append
        with (patch.object(host, "connect", side_effect=ports) as connect,
              patch.object(host, "request_display_restart") as restart,
              self.assertLogs(level="WARNING") as log):
            run_companion(templates()["starter"], {}, stop, messages.append, on_stall=stalls.append)
        restart.assert_not_called()
        return connect.call_args_list, waits, messages, stalls, log.output

    def test_silent_port_recovers_on_next_session_then_reuses_working_mode(self):
        silent = serial_port()
        awake = serial_port(page_reply(26) * 2)
        calls, waits, messages, stalls, logs = self.run_polls(3, [silent, awake])
        self.assertEqual(silent.write.call_count, 2)
        silent.reset_input_buffer.assert_called_once()
        silent.__exit__.assert_called_once()
        self.assertEqual(calls, [call(terminal_ready=False), call(terminal_ready=True)])
        self.assertEqual(awake.write.call_count, 2)
        self.assertIn("No display reply on COM3", messages[0])
        self.assertIn("Connected", messages[-1])
        self.assertEqual(stalls, ["COM3", None, None])
        self.assertEqual(waits, [2, 2, 2])
        self.assertIn("0x7000", logs[0])

    def test_sustained_silence_backs_off_and_disconnect_withdraws_restart(self):
        ports = [serial_port() for _ in range(3)]
        calls, waits, _, stalls, logs = self.run_polls(4, [*ports, OSError("Disconnected")])
        self.assertEqual([c.kwargs["terminal_ready"] for c in calls], [False, True, False, False])
        self.assertEqual(waits, [2, 4, 8, 16])
        self.assertEqual(stalls, ["COM3", "COM3", "COM3", None])
        self.assertEqual(len(logs), 1)

    def test_write_stall_reopens_in_normal_mode(self):
        stuck = serial_port()
        stuck.write.side_effect = serial.SerialTimeoutException("Write timeout")
        calls, _, messages, stalls, logs = self.run_polls(2, [stuck, serial_port(page_reply(26))])
        self.assertEqual(calls, [call(terminal_ready=False)] * 2)
        self.assertEqual(stuck.write.call_count, 1)
        self.assertIn("write timed out on COM3", messages[0])
        self.assertEqual(stalls, ["COM3", None])
        self.assertIn("0x7000", logs[0])

    def test_no_reply_after_hotplug_still_tries_the_alternate_session(self):
        calls, _, messages, stalls, _ = self.run_polls(
            3, [OSError("Disconnected"), serial_port(), serial_port(page_reply(26))])
        self.assertEqual([c.kwargs["terminal_ready"] for c in calls], [False, False, True])
        self.assertEqual(stalls, [None, "COM3", None])
        self.assertIn("Connected", messages[-1])

    @unittest.skipUnless(os.name == "nt", "Windows device management")
    def test_restart_targets_only_one_normal_unchanged_display(self):
        line = b"Instance ID: USB\\VID_EEEF&PID_268A\\NORMAL\r\n"
        with (patch("widget_host.subprocess.check_output") as query,
              patch("widget_host.os.startfile") as launch, patch.object(host, "connect") as connect):
            for devices in [b"", line * 2, line.replace(b"NORMAL", b"TEST_1.0")]:
                query.return_value = devices
                with self.assertRaises(OSError):
                    host.request_display_restart("COM3")
            query.return_value = line
            connect.return_value.port = "COM4"
            with self.assertRaises(OSError):
                host.request_display_restart("COM3")
            launch.assert_not_called()
            connect.return_value.port = "COM3"
            host.request_display_restart("COM3")
            self.assertEqual(query.call_args.kwargs["creationflags"], subprocess.CREATE_NO_WINDOW)
            self.assertEqual(launch.call_args.args[1:3],
                             ("runas", r"/restart-device USB\VID_EEEF&PID_268A\NORMAL"))
            self.assertEqual(launch.call_args.args[-1], 0)
