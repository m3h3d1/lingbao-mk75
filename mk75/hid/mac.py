"""Reach the keyboard through macOS's IOKit. Only the cable is supported.

The keyboard is opened shared, so macOS keeps receiving its keys.
"""

import contextlib
import ctypes
import functools
from ctypes import POINTER, byref, c_bool, c_char_p, c_int, c_int32, c_int64, c_long, c_uint32, c_void_p
from pathlib import Path

from ..device import CONFIRMED
from .lock import lock

CABLE_ID = 0x258A, 0x010C
SETTINGS_REPORT = 519  # only the settings interface has a feature report this large
UTF8, INT64 = 0x08000100, 4
SHARED, FEATURE = 0, 2
NOT_PERMITTED = 0xE00002E2
FRAMEWORKS = "/System/Library/Frameworks/{0}.framework/{0}"
FUNCTIONS = {
    "CoreFoundation": {
        "CFStringCreateWithCString": (c_void_p, c_void_p, c_char_p, c_uint32),
        "CFStringGetCString": (c_bool, c_void_p, c_char_p, c_long, c_uint32),
        "CFNumberGetValue": (c_bool, c_void_p, c_int, c_void_p),
        "CFSetGetCount": (c_long, c_void_p),
        "CFSetGetValues": (None, c_void_p, POINTER(c_void_p)),
        "CFRelease": (None, c_void_p),
    },
    "IOKit": {
        "IOHIDManagerCreate": (c_void_p, c_void_p, c_uint32),
        "IOHIDManagerSetDeviceMatching": (None, c_void_p, c_void_p),
        "IOHIDManagerCopyDevices": (c_void_p, c_void_p),
        "IOHIDDeviceGetProperty": (c_void_p, c_void_p, c_void_p),
        "IOHIDDeviceOpen": (c_int32, c_void_p, c_uint32),
        "IOHIDDeviceClose": (c_int32, c_void_p, c_uint32),
        "IOHIDDeviceSetReport": (c_int32, c_void_p, c_int, c_long, c_char_p, c_long),
        "IOHIDDeviceGetReport": (c_int32, c_void_p, c_int, c_long, c_char_p, POINTER(c_long)),
    },
}


@functools.lru_cache
def framework(name):
    library = ctypes.CDLL(FRAMEWORKS.format(name))
    for function, (result, *arguments) in FUNCTIONS[name].items():
        getattr(library, function).restype = result
        getattr(library, function).argtypes = arguments
    return library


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


@contextlib.contextmanager
def _keyboards():
    """Give {node: handle}. The handles work only inside this block."""
    core, kit = framework("CoreFoundation"), framework("IOKit")
    manager = kit.IOHIDManagerCreate(None, 0)
    kit.IOHIDManagerSetDeviceMatching(manager, None)
    found = kit.IOHIDManagerCopyDevices(manager)
    try:
        handles = (c_void_p * (core.CFSetGetCount(found) if found else 0))()
        if found:
            core.CFSetGetValues(found, handles)
        yield {
            Path(f"usb-{_number(handle, 'LocationID'):08x}"): handle for handle in handles
            if (_number(handle, "VendorID"), _number(handle, "ProductID")) == CABLE_ID
            and _number(handle, "MaxFeatureReportSize") >= SETTINGS_REPORT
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
    def __init__(self, handle, name=None):
        self.handle, self.name = handle, name

    def send_feature(self, report):
        _check(framework("IOKit").IOHIDDeviceSetReport(
            self.handle, FEATURE, report[0], bytes(report), len(report)), "Sending to the keyboard")

    def get_feature(self, report_id, size):
        report, length = ctypes.create_string_buffer(size), c_long(size)
        report[0] = report_id
        _check(framework("IOKit").IOHIDDeviceGetReport(
            self.handle, FEATURE, report_id, report, byref(length)), "Reading from the keyboard")
        return bytearray(report.raw[:length.value])


def discover_devices():
    with _keyboards() as keyboards:
        return [(node, _text(keyboards[node], "Product") or "MK75 candidate") for node in sorted(keyboards)]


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
            handle = keyboards[node]
            _check(framework("IOKit").IOHIDDeviceOpen(handle, SHARED), "Opening the keyboard")
            try:
                yield Device(handle, node)
            finally:
                framework("IOKit").IOHIDDeviceClose(handle, SHARED)
