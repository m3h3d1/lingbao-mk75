"""Keep two programs from using the keyboard at the same time."""

import fcntl
import time


def lock(file, patience):
    """Wait up to `patience` seconds for the lock, or as long as it takes when None."""
    if patience is None:
        fcntl.flock(file, fcntl.LOCK_EX)
        return
    end = time.monotonic() + patience
    while True:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.monotonic() >= end:
                raise ValueError("Another program is using the keyboard") from None
            time.sleep(0.1)
