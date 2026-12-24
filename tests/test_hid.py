import ctypes
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mk75 import device
from mk75.hid import linux, mac


class LinuxTests(unittest.TestCase):
    def test_discovery_lists_settings_interfaces_only(self):
        with tempfile.TemporaryDirectory() as directory:
            entries = []
            for index, hid_id in enumerate([linux.CABLE_ID, linux.CABLE_ID, linux.BLUETOOTH_ID, linux.RECEIVER_ID, linux.RECEIVER_ID]):
                entry = Path(directory) / f"hidraw{index}"
                (entry / "device").mkdir(parents=True)
                (entry / "device" / "uevent").write_text(f"HID_ID={hid_id}\nHID_NAME=Keyboard\n")
                (entry / "bInterfaceNumber").write_text("00" if index in (0, 4) else "01")
                entries.append(entry)
            with patch.object(Path, "glob", return_value=entries):
                self.assertEqual(linux.discover_devices(), [
                    (Path("/dev/hidraw1"), "Keyboard"), (Path("/dev/hidraw2"), device.BLUETOOTH_NAME),
                    (Path("/dev/hidraw3"), device.RECEIVER_NAME),
                ])

    def test_feature_reports_use_the_requests_seen_working(self):
        def ioctl(_file, request, report):
            calls.append((request, bytes(report)))
            report[1] = 7
            return 3

        calls = []
        with patch.object(linux.fcntl, "ioctl", ioctl):
            keyboard = linux.Device(None)
            keyboard.send_feature(bytes((6, 4)) + bytes(518))
            self.assertEqual(keyboard.get_feature(6, 520), bytes((6, 7, 0)))
        self.assertEqual(calls, [
            (0xC2084806, bytes((6, 4)) + bytes(518)), (0xC2084807, bytes((6,)) + bytes(519)),
        ])


class FakeMac:
    """Stands in for macOS's libraries. Handles are places in `devices`, counted from 1."""

    def __init__(self, *devices):
        self.devices, self.values, self.calls, self.result = devices, [], [], 0
        self.incoming, self.receive = [], None

    def CFStringCreateWithCString(self, _allocator, text, _encoding):
        return text.decode()

    def IOHIDManagerCreate(self, *_args):
        return 99

    def IOHIDManagerSetDeviceMatching(self, *_args):
        pass

    def IOHIDManagerCopyDevices(self, _manager):
        return 98 if self.devices else None

    def CFSetGetCount(self, _found):
        return len(self.devices)

    def CFSetGetValues(self, _found, handles):
        handles[:] = range(1, len(self.devices) + 1)

    def CFRelease(self, value):
        self.calls.append(("release", value))

    def IOHIDDeviceGetProperty(self, handle, name):
        value = self.devices[handle - 1].get(name)
        self.values.append(value)
        return len(self.values) if value is not None else None

    def CFNumberGetValue(self, value, _kind, number):
        number._obj.value = self.values[value - 1]

    def CFStringGetCString(self, value, text, _size, _encoding):
        text.value = self.values[value - 1].encode()

    def CFRunLoopGetCurrent(self):
        return 97

    def CFRunLoopRunInMode(self, *_args):
        if self.incoming:
            report = self.incoming.pop(0)
            self.receive(None, 0, None, 0, report[0], ctypes.cast(ctypes.c_char_p(report), ctypes.c_void_p), len(report))

    def IOHIDDeviceRegisterInputReportCallback(self, _handle, _buffer, _size, receive, _context):
        self.receive = receive

    def IOHIDDeviceScheduleWithRunLoop(self, handle, *_place):
        self.calls.append(("listen", handle))

    def IOHIDDeviceUnscheduleFromRunLoop(self, handle, *_place):
        self.calls.append(("stop listening", handle))

    def IOHIDDeviceOpen(self, handle, option):
        self.calls.append(("open", handle, option))
        return self.result

    def IOHIDDeviceClose(self, handle, _option):
        self.calls.append(("close", handle))

    def IOHIDDeviceSetReport(self, handle, kind, report_id, report, length):
        self.calls.append(("set", handle, kind, report_id, report, length))
        return self.result

    def IOHIDDeviceGetReport(self, _handle, kind, report_id, report, length):
        self.calls.append(("get", kind, report_id, len(report)))
        report[:3] = bytes((report_id, 8, 9))
        length._obj.value = 3
        return self.result


def interface(size, **changes):
    return {"VendorID": 0x258A, "ProductID": 0x010C, "LocationID": 0x14200000, "MaxFeatureReportSize": size,
            "Product": "Keyboard", **changes}


class MacTests(unittest.TestCase):
    node = Path("usb-14200000")

    def use(self, *devices):
        system = FakeMac(*devices)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for change in (
            patch.object(mac, "framework", return_value=system), patch.object(mac, "_default_mode"),
            patch.object(mac, "CONFIRMED", Path(folder.name) / "new/keyboards"),
        ):
            change.start()
            self.addCleanup(change.stop)
        return system

    def test_discovery_lists_the_settings_interface_only(self):
        self.use(interface(1), interface(520), interface(520, ProductID=1), {})
        self.assertEqual(mac.discover_devices(), [(self.node, "Keyboard")])
        self.use()
        self.assertEqual(mac.discover_devices(), [])

    def test_keyboard_is_opened_shared_and_closed(self):
        system = self.use(interface(1), interface(520))
        report = bytes((6, 4)) + bytes(518)
        with mac.open_device(self.node) as keyboard:
            keyboard.send_feature(bytearray(report))
            self.assertEqual(keyboard.get_feature(6, 520), bytes((6, 8, 9)))
        used = [call for call in system.calls if call[0] != "release"]
        self.assertEqual(used, [("open", 2, 0), ("set", 2, 2, 6, report, 520), ("get", 2, 6, 520), ("close", 2)])
        self.assertEqual(system.calls[-2:], [("release", 98), ("release", 99)])

    def test_receiver_sends_and_collects_reports(self):
        receiver = {"VendorID": 0x3554, "ProductID": 0xFA09, "LocationID": 0x14200000}
        system = self.use({**receiver, "PrimaryUsagePage": 1}, {**receiver, "PrimaryUsagePage": 0xFF02})
        self.assertEqual(mac.discover_devices(), [(self.node, device.RECEIVER_NAME)])
        with mac.open_device(self.node) as keyboard:
            self.assertIsNone(keyboard.read(0))
            system.incoming = [b"\x13one", b"\x13two"]
            keyboard.write(b"\x13ask")
            self.assertEqual([keyboard.read(1), keyboard.read(1), keyboard.read(0)], [b"\x13one", b"\x13two", None])
        used = [call for call in system.calls if call[0] != "release"]
        self.assertEqual(used, [("open", 2, 0), ("listen", 2), ("set", 2, 1, 0x13, b"\x13ask", 4), ("stop listening", 2), ("close", 2)])

    def test_bluetooth_is_found_and_marked_lossy(self):
        self.use({"VendorID": 0x3554, "ProductID": 0xFA07, "LocationID": 0x14200000})
        node = Path("bluetooth-14200000")
        self.assertEqual(mac.discover_devices(), [(node, device.BLUETOOTH_NAME)])
        with mac.open_device(node) as keyboard:
            self.assertTrue(keyboard.lossy)

    def test_problems_are_explained(self):
        system = self.use(interface(520))
        system.result = ctypes.c_int32(mac.NOT_PERMITTED).value
        with self.assertRaisesRegex(OSError, "Input Monitoring"), mac.open_device(self.node):
            pass
        system.result = -1
        with self.assertRaisesRegex(OSError, "0xffffffff"), mac.open_device(self.node):
            pass
        with self.assertRaisesRegex(OSError, "disconnected"), mac.open_device(Path("usb-1")):
            pass

    @unittest.skipUnless(sys.platform == "darwin", "needs a Mac")
    def test_real_mac_libraries_can_be_asked(self):
        self.assertIsInstance(mac.discover_devices(), list)


if __name__ == "__main__":
    unittest.main()
