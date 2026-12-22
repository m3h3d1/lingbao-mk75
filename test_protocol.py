import unittest
from unittest.mock import patch

import protocol


class ProtocolTests(unittest.TestCase):
    def test_speed_preserves_other_settings(self):
        device = object()
        config = bytearray(128)
        config[10] = 15
        config[0x57] = 0x47
        expected = config.copy()
        expected[0x57] = 0x37

        with (
            patch.object(protocol.fcntl, "ioctl") as ioctl,
            patch.object(protocol.time, "sleep"),
            patch.object(protocol, "read_config", return_value=expected),
        ):
            self.assertEqual(protocol.update_lighting(device, config, None, 3), expected)
            target, operation, report = ioctl.call_args.args

        self.assertIs(target, device)
        self.assertEqual(operation, protocol.SET_FEATURE)
        self.assertEqual(report, b"\x06\x04" + protocol.CONFIG_HEADER + expected + bytes(384))
        self.assertEqual(config[0x57], 0x47)

    def test_key_map_skips_empty_slots_and_footer(self):
        report = bytearray(520)
        report[:8] = bytes.fromhex("06 83 00 00 01 00 00 02")
        report[8:12] = b"\x00\x00\x00\x29"
        report[-2:] = b"\x5a\xa5"

        with patch.object(protocol, "query_report", return_value=(report, len(report))):
            self.assertEqual(protocol.read_key_map(object()), {0: b"\x00\x00\x00\x29"})
            report[-1] = 0
            with self.assertRaises(ValueError):
                protocol.read_key_map(object())
