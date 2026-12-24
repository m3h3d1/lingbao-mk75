"""Listen to what this computer plays, never to the microphone.

Every system file offers speaker_source(), which fails when listening is impossible, and
capture(source, rate, channels, size), which gives a function that waits for the next
`size` bytes of 16-bit sound.
"""

import sys

if sys.platform == "darwin":
    from .mac import capture, speaker_source
else:
    from .linux import capture, speaker_source

__all__ = ["capture", "speaker_source"]
