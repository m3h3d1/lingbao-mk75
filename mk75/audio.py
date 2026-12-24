"""Listen to what the speakers play, using the system's PulseAudio library."""

import contextlib
import ctypes
import sys
from ctypes import CFUNCTYPE, POINTER, byref, c_char_p, c_int, c_size_t, c_uint8, c_uint32, c_void_p

READY, FAILED = 4, 5
RECORD, S16LE, UNSET = 2, 3, 0xFFFFFFFF


class SampleSpec(ctypes.Structure):
    _fields_ = [("format", c_int), ("rate", c_uint32), ("channels", c_uint8)]


class BufferSizes(ctypes.Structure):
    _fields_ = [(name, c_uint32) for name in ("maxlength", "tlength", "prebuf", "minreq", "fragsize")]


class ServerInfo(ctypes.Structure):
    _fields_ = [
        ("user", c_char_p), ("host", c_char_p), ("version", c_char_p), ("name", c_char_p),
        ("spec", SampleSpec), ("speakers", c_char_p),
    ]


ServerInfoCallback = CFUNCTYPE(None, c_void_p, POINTER(ServerInfo), c_void_p)


def library(name, functions):
    try:
        loaded = ctypes.CDLL(name)
    except OSError:
        raise ValueError(
            "Music needs the PulseAudio library. Install libpulse0 (pulseaudio-libs on Fedora, libpulse on Arch)"
        ) from None
    for function, (result, *arguments) in functions.items():
        getattr(loaded, function).restype = result
        getattr(loaded, function).argtypes = arguments
    return loaded


def speaker_source():
    """Name the default speakers' own recording source, so the microphone is never used."""
    if sys.platform == "darwin":
        raise ValueError("Music does not work on a Mac yet")
    pulse = library("libpulse.so.0", {
        "pa_mainloop_new": (c_void_p,),
        "pa_mainloop_get_api": (c_void_p, c_void_p),
        "pa_mainloop_iterate": (c_int, c_void_p, c_int, c_void_p),
        "pa_mainloop_free": (None, c_void_p),
        "pa_context_new": (c_void_p, c_void_p, c_char_p),
        "pa_context_connect": (c_int, c_void_p, c_char_p, c_int, c_void_p),
        "pa_context_get_state": (c_int, c_void_p),
        "pa_context_get_server_info": (c_void_p, c_void_p, ServerInfoCallback, c_void_p),
        "pa_operation_unref": (None, c_void_p),
        "pa_context_disconnect": (None, c_void_p),
        "pa_context_unref": (None, c_void_p),
    })
    answers = []
    callback = ServerInfoCallback(lambda _context, info, _data: answers.append(info and info.contents.speakers))
    loop = pulse.pa_mainloop_new()
    context = pulse.pa_context_new(pulse.pa_mainloop_get_api(loop), b"mk75")
    try:
        working = pulse.pa_context_connect(context, None, 0, None) >= 0
        asked = False
        while working and not answers:
            state = pulse.pa_context_get_state(context)
            if state == READY and not asked:
                pulse.pa_operation_unref(pulse.pa_context_get_server_info(context, callback, None))
                asked = True
            working = state < FAILED and pulse.pa_mainloop_iterate(loop, 1, None) >= 0
    finally:
        pulse.pa_context_disconnect(context)
        pulse.pa_context_unref(context)
        pulse.pa_mainloop_free(loop)
    if not answers or not answers[0]:
        raise ValueError("No sound output found. Check that sound works on this computer")
    return answers[0] + b".monitor"


@contextlib.contextmanager
def capture(source, rate, channels, size):
    """Give a function that waits for the next `size` bytes of 16-bit sound."""
    simple = library("libpulse-simple.so.0", {
        "pa_simple_new": (
            c_void_p, c_char_p, c_char_p, c_int, c_char_p, c_char_p,
            POINTER(SampleSpec), c_void_p, POINTER(BufferSizes), c_void_p,
        ),
        "pa_simple_read": (c_int, c_void_p, c_void_p, c_size_t, c_void_p),
        "pa_simple_free": (None, c_void_p),
    })
    stream = simple.pa_simple_new(
        None, b"mk75", RECORD, source, b"music lighting", byref(SampleSpec(S16LE, rate, channels)), None,
        byref(BufferSizes(UNSET, UNSET, UNSET, UNSET, size)), None,
    )
    if not stream:
        raise ValueError("Could not listen to the speakers")
    samples = ctypes.create_string_buffer(size)

    def read():
        if simple.pa_simple_read(stream, samples, size, None) < 0:
            raise ValueError("Audio capture stopped")
        return samples.raw

    try:
        yield read
    finally:
        simple.pa_simple_free(stream)
