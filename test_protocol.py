import json
import unittest
from unittest.mock import patch

import protocol


class ProtocolTests(unittest.TestCase):
    def test_config_rejects_short_reply_wrong_address_and_missing_signature(self):
        report = bytearray(520)
        report[:8] = b"\x06\x84" + protocol.CONFIG_HEADER
        report[134:136] = b"\x5a\xa5"
        with patch.object(protocol, "query_report") as query:
            query.return_value = report, 136
            self.assertEqual(protocol.read_config(object()), report[8:136])
            for index, length in ((None, 135), (4, 136), (135, 136)):
                bad = report.copy()
                if index is not None:
                    bad[index] ^= 1
                query.return_value = bad, length
                with self.assertRaises(ValueError):
                    protocol.read_config(object())

    def test_profile_exports_supported_levels_only_and_skips_identical_writes(self):
        with patch.object(protocol.fcntl, "ioctl") as ioctl:
            for effect in range(19):
                config = bytearray(128)
                config[9:11] = bytes((int(effect == 18), effect))
                offset = 0x3A + (effect - 1) * 2
                config[offset:offset + 2] = b"\x04\x07"
                expected = {"version": 1, "effect": effect, "side": dict.fromkeys(protocol.SIDE_FIELDS, 0)}
                if effect != 0:
                    expected["brightness"] = 4
                    if effect != 1:
                        expected["speed"] = 0
                if effect in protocol.COLOR_EFFECTS:
                    expected["color"] = 7
                profile = protocol.lighting_profile(config)
                self.assertEqual(profile, expected)
                result = protocol.update_lighting(
                    object(), config, profile.get("brightness"), profile.get("speed"), effect
                )
                self.assertEqual(result, config)
            ioctl.assert_not_called()

    def test_rejects_invalid_profiles(self):
        valid = {"version": 1, "effect": 2, "brightness": 0, "speed": 4}
        for invalid in (
            None, [], {}, {"version": 1, "effect": 1}, {"version": 1, "effect": 7, "speed": 0},
            dict(valid, version=True), dict(valid, version=2), dict(valid, effect=21),
            dict(valid, effect=[]), dict(valid, effect=1), dict(valid, effect=0),
            dict(valid, brightness=False), dict(valid, speed=3.0), dict(valid, speed=-1),
            dict(valid, brightness=5), dict(valid, extra=1),
        ):
            with self.subTest(profile=invalid), self.assertRaises(ValueError):
                protocol.validate_profile(invalid)

    def test_profile_rejects_unknown_mode_and_invalid_live_levels(self):
        for index, value in ((9, 1), (10, 19), (0x56, 5), (0x57, 0x50)):
            config = bytearray(128)
            config[10] = 15
            config[index] = value
            with self.assertRaises(ValueError):
                protocol.lighting_profile(config)

    def test_profile_switch_updates_only_target_effect_in_one_write(self):
        config = bytearray(range(128))
        config[9:11] = b"\x00\x07"
        config[0x5c:0x5e] = b"\x01\x4b"
        expected = config.copy()
        expected[9:11] = b"\x01\x12"
        expected[0x5c:0x5e] = b"\x04\x0b"
        with (
            patch.object(protocol.fcntl, "ioctl") as ioctl,
            patch.object(protocol.time, "sleep"),
            patch.object(protocol, "read_config", return_value=expected),
        ):
            device = object()
            self.assertEqual(protocol.update_lighting(device, config, 4, 0, 18), expected)
            ioctl.assert_called_once_with(
                device, protocol.SET_FEATURE, b"\x06\x04" + protocol.CONFIG_HEADER + expected + bytes(384)
            )
            self.assertEqual(config[10], 7)

    def test_profile_saves_and_restores_side_lights(self):
        config = bytearray(128)
        config[10] = 7
        config[0x12:0x16] = bytes((3, 2, 4, 1))
        profile = protocol.lighting_profile(config)
        self.assertEqual(profile["side"], {"mode": 3, "color": 2, "brightness": 4, "speed": 1})
        changed = config.copy()
        changed[0x12:0x16] = bytes(4)
        with patch.object(protocol, "_write_config", side_effect=lambda _, updated: updated) as write:
            self.assertEqual(protocol.apply_profile(object(), changed, profile)[0x12:0x16], bytes((3, 2, 4, 1)))
            self.assertEqual(write.call_count, 1)
            old = {"version": 1, "effect": 7}
            self.assertEqual(protocol.apply_profile(object(), changed, old), changed)
            self.assertEqual(write.call_count, 1)
        with self.assertRaisesRegex(ValueError, "side lights"):
            protocol.validate_profile({**profile, "side": {**profile["side"], "color": 7}})
        config[0x13] = 7
        self.assertNotIn("side", protocol.lighting_profile(config))

    def test_remap_changes_one_key_on_the_normal_layer(self):
        layer = bytearray(range(254)) * 2 + b"\0\0\x5a\xa5"
        with (
            patch.object(protocol, "read_key_layer", return_value=layer),
            patch.object(protocol, "write_key_layer") as write,
        ):
            protocol.remap_key(None, 3, layer[12:16])
            write.assert_not_called()
            protocol.remap_key(None, 3, b"\0\0\0\x29")
        write.assert_called_once_with(None, 0, layer[:12] + b"\0\0\0\x29" + layer[16:])

    def test_backup_restores_only_what_changed(self):
        config = bytearray(128)
        config[10], config[-2:] = 12, b"\x5a\xa5"
        table = bytearray(range(128)) * 3
        layers = [bytearray(508) + b"\0\0\x5a\xa5" for _ in range(4)]
        layers[1][0] = 7
        current = {"config": config, "table": table}
        commands = []

        def ioctl(_device, _request, report):
            commands.append((report[1], report[2]))
            self.assertEqual(len(report), 520)
            if report[1] == 0x03:
                layers[report[2]] = report[8:]
            elif report[1] == 0x04:
                current["config"] = report[8:136]
            elif report[1] == 0x06:
                current["table"] = report[8:386] + current["table"][378:]

        with (
            patch.object(protocol, "read_config", side_effect=lambda _: bytearray(current["config"])),
            patch.object(protocol, "_read_color_table", side_effect=lambda _: bytearray(current["table"])),
            patch.object(protocol, "read_key_layer", side_effect=lambda _, layer: layers[layer]),
            patch.object(protocol.fcntl, "ioctl", side_effect=ioctl),
            patch.object(protocol.time, "sleep"),
        ):
            data = json.loads(json.dumps(protocol.backup(None)))
            self.assertEqual(protocol.restore_backup(None, config, data), config)
            self.assertEqual(commands, [])

            changed = bytearray(config)
            changed[10] = 13
            current.update(config=changed, table=bytearray(384))
            layers[1][0] = 8
            restored = protocol.restore_backup(None, changed, data)
            self.assertEqual(commands, [(0x06, 0), (0x04, 0), (0x03, 1)])
            self.assertEqual(restored, config)
            self.assertEqual(current["table"], table[:378] + bytes(6))
            self.assertEqual([layer.hex() for layer in layers], data["key_map"])

            commands.clear()
            wireless = bytearray(config)
            wireless[0x0E] = 2
            for bad in (
                {**data, "backup": 2}, {**data, "extra": 1}, {**data, "settings": wireless.hex()},
                {**data, "settings": data["settings"][:-4] + "0000"}, {**data, "colors": "00"},
                {**data, "key_map": data["key_map"][:3]}, {**data, "key_map": [None] * 4}, [], None,
            ):
                with self.assertRaises(ValueError):
                    protocol.restore_backup(None, config, bad)
            with self.assertRaisesRegex(ValueError, "cable"):
                protocol.restore_backup(None, wireless, data)
            self.assertEqual(commands, [])

    def test_effect_color_sleep_and_debounce_change_only_their_own_bits(self):
        config = bytearray(128)
        config[10], config[0x03], config[0x18], config[0x4F], config[0x51] = 12, 2, 2, 0x47, 0x33
        with patch.object(protocol, "_write_config", side_effect=lambda _, updated: updated) as write:
            for result, offset, value in (
                (lambda: protocol.update_lighting(None, config, None, None, color=0), 0x51, 0x30),
                (lambda: protocol.update_lighting(None, config, None, 1, color=7), 0x51, 0x17),
                (lambda: protocol.update_device(None, config, sleep=0), 0x18, 0),
                (lambda: protocol.update_device(None, config, sleep=1200), 0x18, 40),
                (lambda: protocol.update_device(None, config, debounce=5), 0x03, 4),
            ):
                expected = config.copy()
                expected[offset] = value
                self.assertEqual(result(), expected)
            write.reset_mock()
            self.assertIs(protocol.update_device(None, config, sleep=60, debounce=3), config)
            unknown = config.copy()
            unknown[0x18] = 5
            for call in (
                lambda: protocol.update_lighting(None, config, None, None, 15, color=1),
                lambda: protocol.update_lighting(None, config, None, None, color=8),
                lambda: protocol.update_device(None, config, sleep=45),
                lambda: protocol.update_device(None, config, debounce=0),
                lambda: protocol.update_device(None, unknown, debounce=1),
            ):
                with self.assertRaises(ValueError):
                    call()
            write.assert_not_called()
        self.assertIn("color yellow", protocol.describe_lighting(config))
        self.assertEqual(protocol.describe_device(config), "Wireless sleep: after 60 seconds, debounce level 3")

    def test_side_light_changes_only_the_requested_byte(self):
        config = bytearray(128)
        config[0x12:0x16] = bytes((3, 7, 1, 2))
        for offset, (name, value) in enumerate(
            (("mode", 4), ("color", 6), ("brightness", 0), ("speed", 4)), start=0x12
        ):
            expected = config.copy()
            expected[offset] = value
            with patch.object(protocol, "_write_config", side_effect=lambda _, updated: updated) as write:
                self.assertEqual(protocol.update_side_light(object(), config, **{name: value}), expected)
                write.assert_called_once()

    def test_side_light_refuses_bad_values_and_skips_identical_writes(self):
        config = bytearray(128)
        config[0x12:0x16] = bytes((3, 0, 1, 2))
        unknown = config.copy()
        unknown[0x14] = 9
        with patch.object(protocol, "_write_config") as write:
            self.assertIs(protocol.update_side_light(object(), config, mode=3), config)
            for target, change in ((config, {"color": 7}), (config, {"speed": 5}), (unknown, {"mode": 1})):
                with self.assertRaises(ValueError):
                    protocol.update_side_light(object(), target, **change)
            write.assert_not_called()
        self.assertIn("mode 3 (steady), color red, brightness 1, speed 2", protocol.describe_side_light(config))
        self.assertIn("unverified", protocol.describe_side_light(unknown))

    def test_unverified_config_write_suggests_reading_before_retry(self):
        config = bytearray(128)
        config[10] = 7
        for response in (config, OSError("disconnected")):
            with (
                patch.object(protocol.fcntl, "ioctl") as ioctl,
                patch.object(protocol.time, "sleep"),
                patch.object(protocol, "read_config", side_effect=[response]),
                self.assertRaisesRegex(ValueError, "--read-config"),
            ):
                protocol.update_lighting(object(), config, None, None, 2)
            ioctl.assert_called_once()

    def test_set_color_preserves_other_slots(self):
        config = bytearray(128)
        config[10] = 4
        colors = bytes([7, 8, 9]) * 128
        updated = bytearray(colors)
        updated[1], updated[127], updated[253] = 1, 2, 3
        with (
            patch.object(protocol, "read_config", return_value=config),
            patch.object(protocol, "read_key_map", return_value={1: b"\x00\x00\x00\x35"}),
            patch.object(protocol, "_read_color_table", side_effect=(bytearray(colors), updated)),
            patch.object(protocol.fcntl, "ioctl") as ioctl,
            patch.object(protocol.time, "sleep"),
        ):
            protocol.set_color(object(), 1, (1, 2, 3))
        report = ioctl.call_args.args[2]
        self.assertEqual(report[:8], bytes.fromhex("06 06 00 00 01 00 7a 01"))
        self.assertEqual(report[8:], updated[:378] + bytes(134))

    def test_custom_profile_writes_colors_before_selecting_group_zero(self):
        config = bytearray(128)
        config[9:12] = bytes.fromhex("00 07 20")
        custom = config.copy()
        custom[9:12] = bytes.fromhex("01 15 20")
        original = bytearray(378) + b"abcdef"
        expected = original.copy()
        expected[35] = expected[126] = expected[261] = 96
        profile = {"version": 1, "effect": 21, "colors": {"0": "006000", "9": "000060", "35": "600000"}}
        profile["side"] = dict.fromkeys(protocol.SIDE_FIELDS, 0)
        with (
            patch.object(protocol, "read_key_map", return_value={0: b"", 9: b"", 35: b""}),
            patch.object(protocol, "_read_color_table", side_effect=[original, expected, expected, expected]),
            patch.object(protocol, "read_config", return_value=custom),
            patch.object(protocol.fcntl, "ioctl") as ioctl,
            patch.object(protocol.time, "sleep"),
        ):
            device = object()
            self.assertEqual(protocol.apply_profile(device, config, profile), custom)
            self.assertEqual(protocol.lighting_profile(custom, device), profile)
            self.assertEqual(protocol.apply_profile(device, custom, profile), custom)
        self.assertEqual([call.args[2] for call in ioctl.call_args_list], [
            bytes.fromhex("06 06 00 00 01 00 7a 01") + expected[:378] + bytes(134),
            bytes.fromhex("06 04 00 00 01 00 80 00") + custom + bytes(384),
        ])

    def test_custom_profile_rejects_invalid_slots_colors_and_group_before_writing(self):
        config = bytearray(128)
        config[9:12] = bytes.fromhex("00 07 20")
        with (
            patch.object(protocol, "read_key_map", return_value={0: b"key"}),
            patch.object(protocol.fcntl, "ioctl") as ioctl,
        ):
            for colors in ({}, [], {"0": "fake"}, {"126": "000000"}, {"01": "000000"}, {"1": "000000"}):
                with self.subTest(colors=colors), self.assertRaises(ValueError):
                    protocol.apply_profile(object(), config, {"version": 1, "effect": 21, "colors": colors})
            config[11] = 0x21
            with self.assertRaises(ValueError):
                protocol.update_lighting(object(), config, None, None, 21)
            ioctl.assert_not_called()

    def test_failed_custom_profile_attempts_restoration_and_reports_failure(self):
        config = bytearray(128)
        config[9:12] = bytes.fromhex("00 07 20")
        profile = {"version": 1, "effect": 21, "colors": {"0": "006000"}}
        for restore_error in (None, OSError("disconnected")):
            with (
                patch.object(protocol, "read_key_map", return_value={0: b"key"}),
                patch.object(protocol, "_read_color_table", return_value=bytearray(384)),
                patch.object(protocol, "_write_colors", side_effect=[None, restore_error]) as write,
                patch.object(protocol, "_write_config", side_effect=ValueError("write failed")),
                patch.object(protocol, "read_config", return_value=config),
                self.assertRaisesRegex(ValueError, "Restoration failed" if restore_error else "^write failed$"),
            ):
                protocol.apply_profile(object(), config, profile)
            self.assertEqual(write.call_args.args[1], bytes(384))

    def test_set_color_skips_write_when_color_is_unchanged(self):
        config = bytearray(128)
        config[10] = 4
        colors = bytes([1] * 126 + [2] * 126 + [3] * 126 + [0] * 6)
        with (
            patch.object(protocol, "read_config", return_value=config),
            patch.object(protocol, "read_key_map", return_value={0: b"key"}),
            patch.object(protocol, "_read_color_table", return_value=colors),
            patch.object(protocol.fcntl, "ioctl") as ioctl,
        ):
            protocol.set_color(object(), 0, (1, 2, 3))
        ioctl.assert_not_called()

    def test_set_color_requires_supported_mode_and_populated_slot(self):
        config = bytearray(128)
        with (
            patch.object(protocol, "read_config", return_value=config),
            patch.object(protocol, "read_key_map", return_value={0: b"key"}),
            patch.object(protocol.fcntl, "ioctl") as ioctl,
        ):
            for mode, slot in (("00 07 20", 0), ("01 15 21", 0), ("01 15 20", 1), ("00 04 20", 126)):
                config[9:12] = bytes.fromhex(mode)
                with self.subTest(mode=mode, slot=slot), self.assertRaises(ValueError):
                    protocol.set_color(object(), slot, (1, 2, 3))
            ioctl.assert_not_called()

    def test_set_color_rejects_mismatched_readback(self):
        config = bytearray(128)
        config[10] = 4
        colors = bytes([7, 8, 9]) * 128
        with (
            patch.object(protocol, "read_config", return_value=config),
            patch.object(protocol, "read_key_map", return_value={0: b"key"}),
            patch.object(protocol, "_read_color_table", side_effect=(bytearray(colors), colors)),
            patch.object(protocol.fcntl, "ioctl"),
            patch.object(protocol.time, "sleep"),
            self.assertRaisesRegex(ValueError, "readback differs"),
        ):
            protocol.set_color(object(), 0, (1, 2, 3))

    def test_color_table_decodes_channels_and_rejects_short_reply(self):
        report = bytearray(520)
        report[:8] = bytes.fromhex("06 86 00 00 01 00 80 01")
        report[8], report[134], report[260] = 1, 2, 3
        with patch.object(protocol, "query_report", return_value=(report, 392)) as query:
            colors = protocol.read_colors(object())
            self.assertEqual(len(colors), 126)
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

    def test_battery_reply_is_checked(self):
        header = bytes.fromhex("0687020001000200")
        for data, expected in ((b"\x64\x11", (100, "fully charged")), (b"\x32\x10", (50, "charging")), (b"\x32\x77", (50, None))):
            with patch.object(protocol, "query_report", return_value=(header + data, 10)):
                self.assertEqual(tuple(protocol.read_battery(None).values()), expected)
        for reply in ((header + b"\xff\x01", 10), (bytes(10), 10), (header, 8)):
            with patch.object(protocol, "query_report", return_value=reply), self.assertRaises(ValueError):
                protocol.read_battery(None)

    def test_profile_color_is_applied_and_checked(self):
        config = bytearray(128)
        config[9:12] = 0, 12, 0x20
        profile = {"version": 1, "effect": 2, "brightness": 1, "speed": 2, "color": 5}
        with patch.object(protocol, "_write_config", side_effect=lambda _device, updated: updated):
            self.assertEqual(protocol.apply_profile(object(), config, profile)[0x3C:0x3E], b"\x01\x25")
        for bad in ({**profile, "color": 8}, {**profile, "effect": 3}):
            with self.assertRaises(ValueError):
                protocol.validate_profile(bad)
