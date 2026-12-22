import unittest
from unittest.mock import patch

import protocol


class ProtocolTests(unittest.TestCase):
    def test_set_color_preserves_other_slots(self):
        config = bytearray(128)
        config[10] = 4
        colors = ((7, 8, 9),) * 128
        updated = colors[:1] + ((1, 2, 3),) + colors[2:]
        with (
            patch.object(protocol, "read_config", return_value=config),
            patch.object(protocol, "read_key_map", return_value={1: b"\x00\x00\x00\x35"}),
            patch.object(protocol, "read_colors", side_effect=(colors, updated)),
            patch.object(protocol.fcntl, "ioctl") as ioctl,
            patch.object(protocol.time, "sleep"),
        ):
            protocol.set_color(object(), 1, (1, 2, 3))
        report = ioctl.call_args.args[2]
        self.assertEqual(report[:8], bytes.fromhex("06 06 00 00 01 00 80 01"))
        self.assertEqual(report[8:392], bytes(value for channel in zip(*updated) for value in channel))

    def test_set_color_skips_write_when_color_is_unchanged(self):
        config = bytearray(128)
        config[10] = 4
        colors = ((1, 2, 3),) * 128
        with (
            patch.object(protocol, "read_config", return_value=config),
            patch.object(protocol, "read_key_map", return_value={0: b"key"}),
            patch.object(protocol, "read_colors", return_value=colors),
            patch.object(protocol.fcntl, "ioctl") as ioctl,
        ):
            protocol.set_color(object(), 0, (1, 2, 3))
        ioctl.assert_not_called()

    def test_set_color_rejects_mismatched_readback(self):
        config = bytearray(128)
        config[10] = 4
        colors = ((7, 8, 9),) * 128
        with (
            patch.object(protocol, "read_config", return_value=config),
            patch.object(protocol, "read_key_map", return_value={0: b"key"}),
            patch.object(protocol, "read_colors", side_effect=(colors, colors)),
            patch.object(protocol.fcntl, "ioctl"),
            patch.object(protocol.time, "sleep"),
            self.assertRaisesRegex(ValueError, "readback differs"),
        ):
            protocol.set_color(object(), 0, (1, 2, 3))

    def test_color_table_decodes_channels_and_rejects_short_reply(self):
        report = bytearray(520)
        report[:8] = bytes.fromhex("06 86 00 00 01 00 80 01")
        report[8], report[136], report[264] = 1, 2, 3
        with patch.object(protocol, "query_report", return_value=(report, 392)) as query:
            colors = protocol.read_colors(object())
            self.assertEqual(len(colors), 128)
            self.assertEqual(colors[0], (1, 2, 3))
            query.return_value = report, 391
            with self.assertRaises(ValueError):
                protocol.read_colors(object())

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
