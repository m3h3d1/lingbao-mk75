"""Reach the keyboard through macOS's IOKit, over the cable, the 2.4 GHz receiver or Bluetooth.

The keyboard is opened shared, so macOS keeps receiving its keys.
"""

import collections
import contextlib
import ctypes
import functools
import time
from ctypes import (
    CFUNCTYPE, POINTER, byref, c_bool, c_char_p, c_double, c_int, c_int32, c_int64, c_long, c_uint32, c_uint64,
    c_void_p,
)
from pathlib import Path

from .. import native
from ..device import BLUETOOTH_NAME, CONFIRMED, RECEIVER_NAME, WIRELESS_NAMES
from .lock import lock

CABLE_ID, RECEIVER_ID, BLUETOOTH_ID = (0x258A, 0x010C), (0x3554, 0xFA09), (0x3554, 0xFA07)
SETTINGS_REPORT = 519  # only the settings interface has a feature report this large
RECEIVER_PAGE = 0xFF02  # the receiver's settings interface; the other one carries the keys
UTF8, INT64 = 0x08000100, 4
SHARED = 0
OUTPUT, FEATURE = 1, 2
NOT_PERMITTED = 0xE00002E2
Receiver = CFUNCTYPE(None, c_void_p, c_int32, c_void_p, c_int, c_uint32, c_void_p, c_long)
FUNCTIONS = {
    "CoreFoundation": {
        "CFStringCreateWithCString": (c_void_p, c_void_p, c_char_p, c_uint32),
        "CFStringGetCString": (c_bool, c_void_p, c_char_p, c_long, c_uint32),
        "CFNumberGetValue": (c_bool, c_void_p, c_int, c_void_p),
        "CFSetGetCount": (c_long, c_void_p),
        "CFSetGetValues": (None, c_void_p, POINTER(c_void_p)),
        "CFRelease": (None, c_void_p),
        "CFRunLoopGetCurrent": (c_void_p,),
        "CFRunLoopRunInMode": (c_int32, c_void_p, c_double, c_bool),
    },
    "IOKit": {
        "IOHIDManagerCreate": (c_void_p, c_void_p, c_uint32),
        "IOHIDManagerSetDeviceMatching": (None, c_void_p, c_void_p),
        "IOHIDManagerCopyDevices": (c_void_p, c_void_p),
        "IOHIDDeviceGetProperty": (c_void_p, c_void_p, c_void_p),
        "IOHIDDeviceGetService": (c_uint32, c_void_p),
        "IORegistryEntryGetRegistryEntryID": (c_int32, c_uint32, POINTER(c_uint64)),
        "IOHIDDeviceOpen": (c_int32, c_void_p, c_uint32),
        "IOHIDDeviceClose": (c_int32, c_void_p, c_uint32),
        "IOHIDDeviceSetReport": (c_int32, c_void_p, c_int, c_long, c_char_p, c_long),
        "IOHIDDeviceGetReport": (c_int32, c_void_p, c_int, c_long, c_char_p, POINTER(c_long)),
        "IOHIDDeviceRegisterInputReportCallback": (None, c_void_p, c_char_p, c_long, Receiver, c_void_p),
        "IOHIDDeviceScheduleWithRunLoop": (None, c_void_p, c_void_p, c_void_p),
        "IOHIDDeviceUnscheduleFromRunLoop": (None, c_void_p, c_void_p, c_void_p),
    },
}


@functools.lru_cache
def framework(name):
    return native.framework(name, FUNCTIONS[name])


def _default_mode():
    return c_void_p.in_dll(framework("CoreFoundation"), "kCFRunLoopDefaultMode")


def _property(handle, name):
    core = framework("CoreFoundation")
    key = core.CFStringCreateWithCString(None, name.encode(), UTF8)
    value = framework("IOKit").IOHIDDeviceGetProperty(handle, key)
    core.CFRelease(key)
    return value


def _number(handle, name):
    value, number = _property(handle, name), c_int64()
    if value:
        framework("CoreFoundation").CFNumberGetValue(value, INT64, byref(number))
    return number.value


def _text(handle, name):
    value, text = _property(handle, name), ctypes.create_string_buffer(256)
    if value:
        framework("CoreFoundation").CFStringGetCString(value, text, len(text), UTF8)
    return text.value.decode()


def _name(handle):
    """Name the connection, or give None for anything but the settings part of a keyboard."""
    model = _number(handle, "VendorID"), _number(handle, "ProductID")
    if model == CABLE_ID and _number(handle, "MaxFeatureReportSize") >= SETTINGS_REPORT:
        return _text(handle, "Product") or "MK75 candidate"
    if model == RECEIVER_ID and _number(handle, "PrimaryUsagePage") == RECEIVER_PAGE:
        return RECEIVER_NAME
    return BLUETOOTH_NAME if model == BLUETOOTH_ID else None


@contextlib.contextmanager
def _keyboards():
    """Give {node: (handle, name)}. The handles work only inside this block."""
    core, kit = framework("CoreFoundation"), framework("IOKit")
    manager = kit.IOHIDManagerCreate(None, 0)
    kit.IOHIDManagerSetDeviceMatching(manager, None)
    found = kit.IOHIDManagerCopyDevices(manager)
    try:
        handles = (c_void_p * (core.CFSetGetCount(found) if found else 0))()
        if found:
            core.CFSetGetValues(found, handles)
        yield {
            Path(f"{'bluetooth' if name == BLUETOOTH_NAME else 'usb'}-{_number(handle, 'LocationID'):08x}"): (handle, name)
            for handle in handles
            if (name := _name(handle))
        }
    finally:
        if found:
            core.CFRelease(found)
        core.CFRelease(manager)


def _check(result, action):
    code = result & 0xFFFFFFFF
    if code == NOT_PERMITTED:
        raise OSError("macOS blocked access. Allow your terminal under System Settings, Privacy & Security, "
                      "Input Monitoring, then restart the terminal")
    if code:
        raise OSError(f"{action} failed (0x{code:08x})")


class Device:
    def __init__(self, handle, name=None, lossy=False):
        self.handle, self.name, self.lossy = handle, name, lossy
        self.received = collections.deque()

    @property
    def identity(self):
        kit, number = framework("IOKit"), c_uint64()
        _check(kit.IORegistryEntryGetRegistryEntryID(kit.IOHIDDeviceGetService(self.handle), byref(number)), "Reading")
        return number.value

    def _send(self, kind, report):
        _check(framework("IOKit").IOHIDDeviceSetReport(
            self.handle, kind, report[0], bytes(report), len(report)), "Sending to the keyboard")

    def send_feature(self, report):
        self._send(FEATURE, report)

    def get_feature(self, report_id, size):
        report, length = ctypes.create_string_buffer(size), c_long(size)
        report[0] = report_id
        _check(framework("IOKit").IOHIDDeviceGetReport(
            self.handle, FEATURE, report_id, report, byref(length)), "Reading from the keyboard")
        return bytearray(report.raw[:length.value])

    def write(self, report):
        self._send(OUTPUT, report)

    def read(self, seconds):
        """Return the next incoming report, or None if none arrives in time."""
        end = time.monotonic() + seconds
        while not self.received:
            left = end - time.monotonic()
            framework("CoreFoundation").CFRunLoopRunInMode(_default_mode(), max(left, 0), True)
            if left <= 0:
                break
        return self.received.popleft() if self.received else None

    @contextlib.contextmanager
    def listening(self):
        """Collect incoming reports while read() waits in this thread."""
        kit, buffer = framework("IOKit"), ctypes.create_string_buffer(64)

        @Receiver
        def receive(_context, _result, _sender, _kind, _report_id, report, length):
            self.received.append(ctypes.string_at(report, length))

        place = framework("CoreFoundation").CFRunLoopGetCurrent(), _default_mode()
        kit.IOHIDDeviceRegisterInputReportCallback(self.handle, buffer, len(buffer), receive, None)
        kit.IOHIDDeviceScheduleWithRunLoop(self.handle, *place)
        try:
            yield
        finally:
            kit.IOHIDDeviceUnscheduleFromRunLoop(self.handle, *place)
            kit.IOHIDDeviceRegisterInputReportCallback(self.handle, buffer, len(buffer), Receiver(), None)


def discover_devices():
    with _keyboards() as keyboards:
        return [(node, name) for node, (_handle, name) in sorted(keyboards.items())]


def access(_node):
    return "macOS may ask you to allow Input Monitoring."


@contextlib.contextmanager
def open_device(node, patience=None):
    CONFIRMED.parent.mkdir(parents=True, exist_ok=True)
    with (CONFIRMED.parent / "lock").open("w") as file:
        lock(file, patience)
        with _keyboards() as keyboards:
            if node not in keyboards:
                raise OSError("The keyboard was disconnected")
            handle, name = keyboards[node]
            device = Device(handle, node, lossy=name == BLUETOOTH_NAME)  # macOS drops most Bluetooth replies
            _check(framework("IOKit").IOHIDDeviceOpen(handle, SHARED), "Opening the keyboard")
            try:
                with device.listening() if name in WIRELESS_NAMES else contextlib.nullcontext():
                    yield device
            finally:
                framework("IOKit").IOHIDDeviceClose(handle, SHARED)
