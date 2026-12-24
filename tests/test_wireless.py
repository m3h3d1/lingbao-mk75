import socket
import sys
import threading
import unittest
from unittest.mock import patch

from mk75 import wireless
from mk75.hid import linux


class Keyboard(linux.Device):
    """A fake keyboard that loses one part of its first reply."""

    def __init__(self, confirm=True, spoil=False):
        self.spoil = spoil
        self.block = bytes(126) + b"\x5a\xa5"
        self.colors = bytes(range(126)) * 3
        self.confirm, self.lose, self.pieces, self.sent = confirm, {3}, {}, []
        host, self.device = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        super().__init__(host)
        threading.Thread(target=self.serve, daemon=True).start()

    def close(self):
        self.file.close()

    def serve(self):
        while data := self.device.recv(64):
            self.sent.append(data)
            command, total, index = data[1:4]
            if command in (wireless.READ, wireless.READ_COLORS):
                self.device.send(bytes(8))  # a key press
                block = self.block if command == wireless.READ else self.colors
                count = -(-len(block) // 14)
                for i in range(count):
                    if i not in self.lose:
                        self.device.send(wireless.message(command, count, i, block[i * 14:i * 14 + 14]))
                self.lose = set()
            elif command == wireless.BATTERY:
                self.device.send(wireless.message(command, 1, 0, bytes((64, 1))))
            elif self.confirm:
                self.pieces[index] = data[5:5 + data[4]]
                if len(self.pieces) == total:
                    block = b"".join(self.pieces[i] for i in range(total))
                    self.pieces = {}
                    if command == wireless.WRITE:
                        self.block = block
                    else:
                        self.colors = bytes(378) if self.spoil else block
                        self.spoil = False
                self.device.send(wireless.message(command, total, index))
        self.device.close()


@unittest.skipIf(sys.platform == "darwin", "the wireless connections work on Linux only")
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

    def test_colors_are_written_in_pieces_and_verified(self):
        keyboard = self.keyboard()
        original = wireless.read_colors(keyboard)
        self.assertEqual(original, keyboard.colors)
        wireless.write_colors(keyboard, original)
        self.assertNotIn(wireless.WRITE_COLORS, {data[1] for data in keyboard.sent})
        updated = b"\x55" + original[1:]
        wireless.write_colors(keyboard, updated)
        self.assertEqual(keyboard.colors, updated)

    def test_failed_color_write_puts_the_old_colors_back(self):
        keyboard = self.keyboard(spoil=True)
        original = keyboard.colors
        with self.assertRaisesRegex(ValueError, "verified"):
            wireless.write_colors(keyboard, b"\x55" + original[1:])
        self.assertEqual(keyboard.colors, original)

    def test_lossy_reads_combine_what_arrives(self):
        keyboard = self.keyboard()
        keyboard.lossy, keyboard.block = True, bytes(range(126)) + b"\x5a\xa5"
        config = wireless.read_config(keyboard)
        self.assertEqual(config, keyboard.block)
        self.assertIsNone(wireless.read_config(keyboard, config, stop=lambda: True))
        keyboard.block = b"\x07" + config[1:]
        self.assertEqual(wireless.read_config(keyboard, config), keyboard.block)

    def test_lossy_quick_check_leaves_the_rest_to_the_full_one(self):
        keyboard = self.keyboard()
        keyboard.lossy = True
        config = wireless.read_config(keyboard)
        keyboard.lose = {7}
        updated = b"\x01" + config[1:]
        self.assertEqual(wireless.write_config(keyboard, updated, {0}), updated)
        keyboard.block = updated[:100] + b"\x09" + updated[101:]
        keyboard.lose = {7}
        self.assertEqual(wireless.read_config(keyboard, updated), updated)
        self.assertEqual(wireless.read_config(keyboard, updated, wireless.ALL_PARTS), keyboard.block)

    def test_lossy_read_gives_up_on_a_silent_keyboard(self):
        keyboard = self.keyboard()
        keyboard.lossy, keyboard.serve = True, None
        with patch.object(keyboard, "write"), self.assertRaisesRegex(ValueError, "press a key"):
            wireless.read_config(keyboard)

    def test_battery(self):
        self.assertEqual(wireless.read_battery(self.keyboard()), {"level": 64, "status": "on battery"})

    def test_unconfirmed_write_stops_at_the_first_piece(self):
        keyboard = self.keyboard(confirm=False)
        with self.assertRaisesRegex(ValueError, "--read-config"):
            wireless.write_config(keyboard, keyboard.block)
        self.assertEqual({data[3] for data in keyboard.sent}, {0})


if __name__ == "__main__":
    unittest.main()
