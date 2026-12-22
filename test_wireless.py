import socket
import threading
import unittest
from unittest.mock import patch

import wireless


class Keyboard:
    """A fake keyboard that loses one part of its first reply."""

    def __init__(self, confirm=True):
        self.block = bytes(126) + b"\x5a\xa5"
        self.confirm, self.lose, self.pieces, self.sent = confirm, {3}, {}, []
        self.host, self.device = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        threading.Thread(target=self.serve, daemon=True).start()

    def fileno(self):
        return self.host.fileno()

    def close(self):
        self.host.close()

    def serve(self):
        while data := self.device.recv(64):
            self.sent.append(data)
            command, total, index = data[1:4]
            if command == wireless.READ:
                self.device.send(bytes(8))  # a key press
                for i in range(10):
                    if i not in self.lose:
                        self.device.send(wireless.message(command, 10, i, self.block[i * 14:i * 14 + 14]))
                self.lose = set()
            elif command == wireless.BATTERY:
                self.device.send(wireless.message(command, 1, 0, bytes((64, 1))))
            elif self.confirm:
                self.pieces[index] = data[5:5 + data[4]]
                if len(self.pieces) == total:
                    self.block = b"".join(self.pieces[i] for i in range(total))
                self.device.send(wireless.message(command, total, index))
        self.device.close()


@patch.object(wireless, "REPLY_SECONDS", 0.05)
class WirelessTests(unittest.TestCase):
    def keyboard(self, **options):
        keyboard = Keyboard(**options)
        self.addCleanup(keyboard.close)
        return keyboard

    def test_read_request_matches_the_bytes_seen_working(self):
        self.assertEqual(wireless.message(wireless.READ), bytes((0x13, 0x44, 1)) + bytes(16) + b"\x58")

    def test_read_collects_lost_parts_and_write_is_verified(self):
        keyboard = self.keyboard()
        config = wireless.read_config(keyboard)
        self.assertEqual(config, keyboard.block)
        updated = bytearray(config)
        updated[86] = 1
        self.assertEqual(wireless.write_config(keyboard, updated), updated)
        self.assertEqual(keyboard.block, updated)

    def test_battery(self):
        self.assertEqual(wireless.read_battery(self.keyboard()), {"level": 64, "status": "on battery"})

    def test_unconfirmed_write_stops_at_the_first_piece(self):
        keyboard = self.keyboard(confirm=False)
        with self.assertRaisesRegex(ValueError, "--read-config"):
            wireless.write_config(keyboard, keyboard.block)
        self.assertEqual({data[3] for data in keyboard.sent}, {0})


if __name__ == "__main__":
    unittest.main()
