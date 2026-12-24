"""Listen through a Core Audio tap, which copies the sound of every program."""

import array
import contextlib
import functools
import plistlib
import platform
import queue
import time
import uuid
from ctypes import (
    CFUNCTYPE, POINTER, Structure, byref, c_bool, c_char_p, c_double, c_int32, c_long, c_uint32, c_void_p, cast,
    create_string_buffer, sizeof, string_at,
)

from ..native import framework, load

UTF8 = 0x08000100
SILENCE_SECONDS = 5
SILENCE_HINT = ("Hint: No sound heard. If something is playing, allow your terminal under System Settings, Privacy & "
                "Security, Screen & System Audio Recording, then restart the terminal")


class Address(Structure):
    _fields_ = [(name, c_uint32) for name in ("selector", "scope", "element")]


class SoundFormat(Structure):
    _fields_ = [("rate", c_double)] + [
        (name, c_uint32) for name in ("id", "flags", "packet", "packet_frames", "frame", "channels", "bits", "reserved")
    ]


class Buffer(Structure):
    _fields_ = [("channels", c_uint32), ("size", c_uint32), ("data", c_void_p)]


class BufferList(Structure):
    _fields_ = [("count", c_uint32), ("first", Buffer)]


Receiver = CFUNCTYPE(c_int32, c_uint32, c_void_p, POINTER(BufferList), c_void_p, c_void_p, c_void_p, c_void_p)


@functools.lru_cache
def libraries():
    core = framework("CoreFoundation", {
        "CFDataCreate": (c_void_p, c_void_p, c_char_p, c_long),
        "CFPropertyListCreateWithData": (c_void_p, c_void_p, c_void_p, c_long, c_void_p, c_void_p),
        "CFStringGetCString": (c_bool, c_void_p, c_char_p, c_long, c_uint32),
        "CFRelease": (None, c_void_p),
    })
    audio = framework("CoreAudio", {
        "AudioHardwareCreateProcessTap": (c_int32, c_void_p, POINTER(c_uint32)),
        "AudioHardwareDestroyProcessTap": (c_int32, c_uint32),
        "AudioHardwareCreateAggregateDevice": (c_int32, c_void_p, POINTER(c_uint32)),
        "AudioHardwareDestroyAggregateDevice": (c_int32, c_uint32),
        "AudioObjectGetPropertyData": (
            c_int32, c_uint32, POINTER(Address), c_uint32, c_void_p, POINTER(c_uint32), c_void_p,
        ),
        "AudioDeviceCreateIOProcID": (c_int32, c_uint32, Receiver, c_void_p, POINTER(c_void_p)),
        "AudioDeviceDestroyIOProcID": (c_int32, c_uint32, c_void_p),
        "AudioDeviceStart": (c_int32, c_uint32, c_void_p),
        "AudioDeviceStop": (c_int32, c_uint32, c_void_p),
    })
    framework("Foundation", {})
    objc = load("/usr/lib/libobjc.A.dylib", {
        "objc_getClass": (c_void_p, c_char_p), "sel_registerName": (c_void_p, c_char_p),
    })
    return core, audio, objc


def _send(target, message, *arguments, types=(), result=c_void_p):
    """Call an Objective-C method."""
    objc = libraries()[2]
    call = CFUNCTYPE(result, c_void_p, c_void_p, *types)(cast(objc.objc_msgSend, c_void_p).value)
    return call(target, objc.sel_registerName(message), *arguments)


def _check(result, action):
    if result:
        raise ValueError(f"Could not listen to the speakers: {action} failed ({result})")


def _create_tap():
    objc = libraries()[2]
    nobody = _send(objc.objc_getClass(b"NSArray"), b"array")
    description = _send(
        _send(objc.objc_getClass(b"CATapDescription"), b"alloc"),
        b"initStereoGlobalTapButExcludeProcesses:", nobody, types=(c_void_p,),
    )
    _send(description, b"setPrivate:", True, types=(c_bool,), result=None)
    tap = c_uint32()
    result = libraries()[1].AudioHardwareCreateProcessTap(description, byref(tap))
    _send(description, b"release", result=None)
    _check(result, "creating the tap")
    return tap


def _ask(tap, name, value):
    address, size = Address(int.from_bytes(name, "big"), int.from_bytes(b"glob", "big"), 0), c_uint32(sizeof(value))
    _check(libraries()[1].AudioObjectGetPropertyData(
        tap, byref(address), 0, None, byref(size), byref(value)), "reading the tap")
    return value


def _create_device(tap):
    """A tap can only be heard through a device, so make a private one around it."""
    core, audio, _ = libraries()
    name, text = _ask(tap, b"tuid", c_void_p()), create_string_buffer(256)
    core.CFStringGetCString(name, text, len(text), UTF8)
    core.CFRelease(name)
    options = plistlib.dumps({
        "uid": str(uuid.uuid4()), "name": "MK75 music", "private": True, "stacked": False, "tapautostart": True,
        "subdevices": [], "taps": [{"uid": text.value.decode(), "drift": True}],
    })
    data = core.CFDataCreate(None, options, len(options))
    options = core.CFPropertyListCreateWithData(None, data, 0, None, None)
    device = c_uint32()
    result = audio.AudioHardwareCreateAggregateDevice(options, byref(device))
    core.CFRelease(options)
    core.CFRelease(data)
    _check(result, "creating the device")
    return device


@contextlib.contextmanager
def _tap():
    """Give a queue of sound blocks as 32-bit floats, and their rate and channels."""
    audio = libraries()[1]
    blocks, proc = queue.SimpleQueue(), c_void_p()

    @Receiver
    def receive(_device, _now, sound, *_times):
        if sound and sound.contents.count:
            blocks.put(string_at(sound.contents.first.data, sound.contents.first.size))
        return 0

    with contextlib.ExitStack() as cleanup:
        tap = _create_tap()
        cleanup.callback(audio.AudioHardwareDestroyProcessTap, tap)
        sound = _ask(tap, b"tfmt", SoundFormat())
        device = _create_device(tap)
        cleanup.callback(audio.AudioHardwareDestroyAggregateDevice, device)
        _check(audio.AudioDeviceCreateIOProcID(device, receive, None, byref(proc)), "preparing")
        cleanup.callback(audio.AudioDeviceDestroyIOProcID, device, proc)
        _check(audio.AudioDeviceStart(device, proc), "starting")
        cleanup.callback(audio.AudioDeviceStop, device, proc)
        yield blocks, sound.rate, sound.channels


def convert(values, channels, step, position, wanted):
    """Pick every `step`th moment from `position` on, as 16-bit sound with `wanted` channels."""
    moments, picked = len(values) // channels, array.array("h")
    while position < moments:
        start = int(position) * channels
        for channel in range(wanted):
            value = values[start + min(channel, channels - 1)]
            picked.append(int(max(-1.0, min(1.0, value)) * 32767))
        position += step
    return picked.tobytes(), position - moments


def speaker_source():
    version = platform.mac_ver()[0]
    if tuple(int(part) for part in version.split(".")[:2]) < (14, 2):
        raise ValueError(f"Music needs macOS 14.2 or later, and this is {version}")


@contextlib.contextmanager
def capture(_source, rate, channels, size):
    with _tap() as (blocks, tap_rate, tap_channels):
        ready, position = bytearray(), 0.0
        silent_since = time.monotonic()

        def read():
            nonlocal position, silent_since
            while len(ready) < size:
                try:
                    values = array.array("f", blocks.get(timeout=1))
                except queue.Empty:
                    ready.extend(bytes(size))
                    values = ()
                if silent_since is not None:
                    if any(values):
                        silent_since = None
                    elif time.monotonic() - silent_since > SILENCE_SECONDS:
                        print(SILENCE_HINT, flush=True)
                        silent_since = None
                samples, position = convert(values, tap_channels, tap_rate / rate, position, channels)
                ready.extend(samples)
            samples = bytes(ready[:size])
            del ready[:size]
            return samples

        yield read
