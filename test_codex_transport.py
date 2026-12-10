import struct
import unittest

from codex_widget import TouchMailbox, host, layout, update_fields


class Display:
    def __init__(self):
        self.memory = {}
        self.operations = []

    def send(self, body):
        function, address = struct.unpack_from(">BH", body)
        if function != 0x10:
            raise ValueError("Expected a display field write")
        self.operations.append(("write", address))
        self.memory[address] = body[3:]

    def read(self, address, words):
        self.operations.append(("read", address))
        return self.memory[address][:2*words]


class FieldTransferTest(unittest.TestCase):
    def test_clock_skips_mailbox_and_touch_is_confirmed_on_a_later_sample(self):
        screen = Display()
        mailbox = TouchMailbox()
        screen.memory[host.COMMAND] = struct.pack(">4H", layout.NEXT, host.COOKIE, 0, layout.SIGNATURE)
        self.assertEqual(mailbox.sample(screen, 42), (False, None, False))
        self.assertEqual(screen.operations, [])
        self.assertEqual(mailbox.sample(screen, layout.PAGE), (True, None, True))
        self.assertEqual(screen.operations, [("read", host.COMMAND), ("write", host.COMMAND)])
        screen.memory[host.COMMAND] = struct.pack(">4H", 0, 0, 0, layout.SIGNATURE)
        screen.operations.clear()
        self.assertEqual(mailbox.sample(screen, layout.PAGE), (True, layout.NEXT, False))
        self.assertEqual(screen.operations, [("read", host.COMMAND)])
        self.assertEqual(mailbox.sample(screen, layout.PAGE), (True, None, False))
        self.assertEqual(mailbox.sample(screen, host.HOME), (False, None, False))

    def test_navigation_supersedes_pending_fields_and_later_reads_repair_loss(self):
        screen = Display()
        sent, unchecked = {}, {}
        first = {0x800: b"A"*80, 0x828: b"\x00\x01"}
        second = {0x800: b"B"*40 + b"A"*40, 0x828: b"\x00\x03"}
        update_fields(screen, first, sent, unchecked)
        self.assertEqual(screen.operations, [("write", 0x800), ("write", 0x814), ("write", 0x828)])

        screen.operations.clear()
        update_fields(screen, second, sent, unchecked, verify=False)
        self.assertEqual(screen.operations, [("write", 0x800), ("write", 0x828)])

        # The USB stack accepted the write, but the LCD kept the old field.
        screen.memory[0x800] = b"A"*40
        screen.operations.clear()
        update_fields(screen, second, sent, unchecked)
        self.assertEqual(screen.operations, [("read", 0x800), ("write", 0x800)])
        self.assertTrue(unchecked)

        for _ in range(3):
            screen.operations.clear()
            update_fields(screen, second, sent, unchecked)
            self.assertEqual(len(screen.operations), 1)
            self.assertEqual(screen.operations[0][0], "read")
        self.assertFalse(unchecked)
        self.assertEqual(screen.memory[0x800], b"B"*40)
        screen.operations.clear()
        update_fields(screen, second, sent, unchecked)
        self.assertEqual(screen.operations, [])


if __name__ == "__main__":
    unittest.main()
